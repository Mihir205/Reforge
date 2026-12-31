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


def scan(pin, cache=None, *, observe=None):
    start = perf_counter()
    framework = pin["framework"]
    angular = framework == "angular"
    project = pin["repo"], pin["tag"], pin["sha256"]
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
                reasons[row.get("reason") or "no verified edit"] += 1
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--require-release", action="store_true")
    args = parser.parse_args()
    rows = []
    for pin in json.loads((HERE / "validation-pins.json").read_bytes()):
        row = scan(pin, args.cache)
        rows.append(row)
        print(row["repo"], row["scanned"], row["matched"], row["changed"], flush=True)
    result = summarize(rows)
    (HERE / "validation.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
    print(result["totals"], result["blockers"])
    if (args.require_release and result["blockers"]) or any(r["failures"] for r in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
