"""Read pinned archives as data. Never install or run upstream applications."""

import argparse
import json
import re
from collections import Counter
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from automigrate.adapters.angular.parser import _request
from automigrate.rules.import_plan import MOVES, inspect_files

from .angular_sites import wildcard
from .real_world import HERE
from .upstream_coverage import sources

FIELDS = ("scanned", "matched", "changed", "review", "repeat_edits", "exact_checks", "exact_passed")
SUFFIXES = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts")


def inspect(framework, files):
    if framework != "angular":
        return inspect_files(framework, files)
    rule = wildcard()
    rows = _request(
        dict(
            conditional=dict(host=rule.host, alias="alias" in rule.captures),
            previews=[dict(source=s, inline=n.endswith(".ts")) for n, s in files.items()],
        )
    )
    return {
        n: dict(output=row["output"], reason=", ".join(sorted(set(row["skipped"]))))
        for n, row in zip(files, rows, strict=True)
    }


def expected(framework, name, source):
    if framework != "angular":
        from .import_forms import expected_source

        return expected_source(framework, source)
    if not name.endswith(".html") or source.count("*ngIf") != 1:
        return None
    match = re.search(r'<([a-z][\w-]*) \*ngIf="([\w$.!]+)">([^<>]*)</\1>', source)
    if not match:
        return None
    tag, expr, body = match.groups()
    return (
        source[: match.start()]
        + f"@if ({expr}) {{ <{tag}>{body}</{tag}> }}"
        + source[match.end() :]
    )


def scan(pin, cache=None, *, observe=None, on_review=None):
    start = perf_counter()
    framework = pin["framework"]
    angular = framework == "angular"
    project = pin["repo"], pin.get("commit") or pin["tag"], pin["sha256"]
    counts = dict.fromkeys(FIELDS, 0)
    reasons = Counter()
    changed = []
    digest = sha256()
    failures = []
    batch = {}

    def flush():
        edits = {}
        for name, row in inspect(framework, batch).items():
            original = batch[name]
            output = row.get("output", original)
            if observe:
                observe(name, original, output)
            if output == original:
                counts["review"] += 1
                reason = row.get("reason") or "no verified edit"
                reasons[reason] += 1
                if on_review:
                    on_review(name, reason)
            else:
                edits[name] = output
                digest.update(json.dumps([name, output]).encode())
                changed.append(name)
                counts["changed"] += 1
                reference = expected(framework, name, original)
                if reference is not None:
                    counts["exact_checks"] += 1
                    if output == reference:
                        counts["exact_passed"] += 1
                    else:
                        failures.append(name)
        if edits:
            for name, row in inspect(framework, edits).items():
                if row.get("output", edits[name]) != edits[name]:
                    counts["repeat_edits"] += 1
                    failures.append(name)
        batch.clear()

    for name, source in sources(
        framework, project, suffixes=(".html", ".ts") if angular else SUFFIXES, cache=cache
    ):
        counts["scanned"] += 1
        if angular:
            hit = re.search(r"\*ngIf\s*=", source)
        else:
            hit = MOVES[framework]["host"] in source
        if hit:
            counts["matched"] += 1
            batch[name] = source
            if len(batch) == 24:
                flush()
    if batch:
        flush()
    return dict(
        **pin,
        **counts,
        seconds=round(perf_counter() - start, 3),
        reasons=dict(reasons),
        changed_files=changed,
        failures=failures,
        outputs_sha256=digest.hexdigest(),
    )


def total(rows):
    result = {k: sum(r[k] for r in rows) for k in FIELDS}
    result.update(projects=len(rows), seconds=round(sum(r["seconds"] for r in rows), 3))
    return result


def verified(row):
    path = HERE / "held-out" / (row["sha256"] + ".json")
    if not path.is_file():
        return False
    evidence = json.loads(path.read_bytes())
    return (
        evidence.get("outputs_sha256") == row["outputs_sha256"]
        and evidence.get("framework") == row["framework"]
        and evidence.get("critical_regressions") == 0
        and evidence.get("verified_files") == row["changed_files"]
        and all(
            evidence.get(k) is True
            for k in (
                "build",
                "test",
                "browser_match",
                "rollback",
                "input_unchanged",
                "replay_browser_match",
            )
        )
    )


def rollback_checks(key):
    paths = list((HERE / "examples").glob("*-report.json")) + [HERE / "project-wide.json"]
    reports = [json.loads(p.read_bytes()) for p in paths]
    attempts = [r for r in reports if r["framework"] == key and r.get("injected_failure")]
    passed = sum(
        all(
            r.get(field)
            for field in (
                "input_unchanged",
                "browser_match",
                "resumed_from",
                "rollback_to",
                "replay_browser_match",
            )
        )
        for r in attempts
    )
    return dict(attempts=len(attempts), passed=passed)


def summarize(rows):
    if len({r["repo"].lower() for r in rows}) != len(rows):
        raise ValueError("Duplicate repository")
    aggregate = total(rows)
    blockers = []
    if len(rows) < 20 or aggregate["scanned"] < 10000:
        blockers.append("Insufficient corpus")
    if any(r["failures"] for r in rows):
        blockers.append("Unexpected or repeated edits")
    frameworks = {}
    controls = json.loads((HERE / "rule-coverage.json").read_bytes())["corrected_v2"]["frameworks"]
    for key in ("angular", "vue", "react", "preact"):
        subset = [r for r in rows if r["framework"] == key]
        held = total([r for r in subset if r["held_out"]])
        checks = rollback_checks(key)
        if checks["passed"] != checks["attempts"]:
            blockers.append(f"{key}: controlled rollback failed")
        if not held["changed"]:
            blockers.append(f"{key}: no held-out changes")
        elif any(not verified(r) for r in subset if r["held_out"] and r["changed"]):
            blockers.append(f"{key}: missing held-out build, browser or rollback evidence")
        if controls[key]["incorrect"] or controls[key]["false_positive"] or controls[key]["missed"]:
            blockers.append(f"{key}: controlled regression")
        frameworks[key] = dict(
            all=total(subset), held_out=held, controlled=controls[key], controlled_rollback=checks
        )
    return dict(
        status="blocked" if blockers else "passed",
        blockers=blockers,
        totals=aggregate,
        frameworks=frameworks,
        projects=rows,
    )


FRAMEWORKS = ("angular", "react", "vue", "preact")
MIN_PROJECTS = 10


def validate_independent(development, pins):
    """Reject reused projects and malformed archive coordinates before downloading."""
    seen = {p["repo"].lower() for p in development}
    seen.update({"john-smilga/react-projects", "vuejs/composition-api"})
    digests = {p["sha256"] for p in development}
    for pin in pins:
        revision = "commit" if "commit" in pin else "tag"
        pattern = "[a-f0-9]{40}" if revision == "commit" else r"[\w.@+-]+"
        if (
            set(pin) != {"framework", "repo", revision, "sha256", "held_out"}
            or pin["framework"] not in FRAMEWORKS
            or pin["held_out"] is not True
            or not all(isinstance(pin[k], str) for k in ("repo", revision, "sha256"))
            or not re.fullmatch(r"[\w.-]+/[\w.-]+", pin["repo"], re.ASCII)
            or not re.fullmatch(pattern, pin[revision], re.ASCII)
            or ".." in pin["repo"] + pin[revision]
            or "." in [*pin["repo"].split("/"), pin[revision]]
            or not re.fullmatch("[a-f0-9]{64}", pin["sha256"])
        ):
            raise ValueError(f"Invalid independent project pin: {pin}")
        name = pin["repo"].lower()
        if name in seen or pin["sha256"] in digests:
            raise ValueError(f"Reused repository or archive: {name}")
        seen.add(name)
        digests.add(pin["sha256"])


def production_pins():
    # Phase 1 used the historical holdout for development. Preserve the original
    # split in validation.json only. Fresh release pins must be independent.
    pins = json.loads((HERE / "validation-pins.json").read_bytes())
    for pin in pins:
        pin["held_out"] = False
    seen = {p["repo"].lower() for p in pins}
    for p in json.loads((HERE / "discovery-pins.json").read_bytes()):
        if p["repo"].lower() not in seen:
            pins.append(
                dict(
                    repo=p["repo"],
                    framework=p["framework"],
                    tag=p["tag"],
                    sha256=p["sha256"],
                    held_out=False,
                )
            )
            seen.add(p["repo"].lower())
    independent = json.loads((HERE / "release-holdout.json").read_bytes())
    validate_independent(pins, independent)
    return pins + independent


def independent_coverage(rows):
    """Count reviewed case IDs only when the matching app evidence passes."""
    eligible = passed = missing = 0
    for row in rows:
        if not row["held_out"]:
            continue
        filename = row["sha256"] + ".json"
        plan = HERE / "eligibility" / filename
        evidence = HERE / "held-out" / filename
        if not plan.is_file() or not evidence.is_file() or not verified(row):
            missing += 1
            continue
        raw = plan.read_bytes()
        cases = json.loads(raw)
        proof = json.loads(evidence.read_bytes())
        ids = proof.get("verified_cases")
        if (
            not isinstance(cases, dict)
            or not cases
            or not all(isinstance(path, str) and path and key for key, path in cases.items())
            or proof.get("eligibility_sha256") != sha256(raw).hexdigest()
            or not isinstance(ids, list)
            or not all(
                isinstance(key, str) and cases.get(key) in row["changed_files"] for key in ids
            )
            or len(ids) != len(set(ids))
        ):
            missing += 1
            continue
        eligible += len(cases)
        passed += len(ids)
    return dict(
        eligible=eligible,
        verified=passed,
        missing_evidence=missing,
        percent=round(100 * passed / eligible, 2) if eligible and not missing else None,
    )


def production_report(rows):
    from automigrate.isolation import TARGETS

    result = summarize(rows)
    pins = production_pins()
    if len(rows) != len(pins) or any(
        not pin.items() <= row.items() for pin, row in zip(pins, rows)
    ):
        result["blockers"].append("Incomplete or mismatched production corpus")
    if len(rows) < 72:
        result["blockers"].append("Fewer than 72 release projects")
    coverage = result["independent_coverage"] = independent_coverage(rows)
    if coverage["percent"] is None:
        result["blockers"].append("Independent case coverage unverified")
    elif 10 * coverage["verified"] < 9 * coverage["eligible"]:
        result["blockers"].append("Independent case coverage below 90%")
    # CI separately requires the live Docker job before scoring a release.
    required = {"angular": (17, 18, 19, 20), "react": (18, 19), "vue": (3,), "preact": (10,)}
    for name in sorted(FRAMEWORKS):
        if not required.get(name) or not set(required[name]).issubset(TARGETS.get(name, ())):
            result["blockers"].append(f"{name}: isolated upgrades unavailable")
    for key, framework in result["frameworks"].items():
        if not framework["controlled_rollback"]["attempts"]:
            result["blockers"].append(f"{key}: missing controlled rollback evidence")
        count = framework["held_out"]["projects"]
        if not count:
            result["blockers"].remove(f"{key}: no held-out changes")
            result["blockers"].append(f"{key}: no independent release projects")
        elif count < MIN_PROJECTS:
            result["blockers"].append(f"{key}: only {count}/{MIN_PROJECTS} independent projects")
    if any(r["exact_checks"] != r["exact_passed"] or r["repeat_edits"] for r in rows):
        result["blockers"].append("Failed output or repeat checks")
    result["status"] = "blocked" if result["blockers"] else "passed"
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--require-release", action="store_true")
    parser.add_argument("--production", action="store_true", help="Include discovery repositories")
    args = parser.parse_args()
    args.production = args.production or args.require_release
    rows = []
    pins = (
        production_pins()
        if args.production
        else json.loads((HERE / "validation-pins.json").read_bytes())
    )
    for pin in pins:
        row = scan(pin, args.cache)
        rows.append(row)
        print(row["repo"], row["scanned"], row["matched"], row["changed"], flush=True)
    result = production_report(rows) if args.production else summarize(rows)
    filename = "readiness.json" if args.production else "validation.json"
    (HERE / filename).write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
    print(result["totals"], result["blockers"])
    if (args.require_release and result["blockers"]) or any(r["failures"] for r in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
