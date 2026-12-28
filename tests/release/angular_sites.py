"""Run the cross-host learned rule on the non-archived Phase 1 template set."""

import json
from hashlib import sha256
from pathlib import Path

from automigrate.adapters.angular.parser import conditional_preview
from automigrate.rules.browser import compare_nested
from automigrate.rules.learn import DEFAULTS, learn
from automigrate.rules.schema import Evidence

from .real_world import REPORT
from .upstream_coverage import sources


def wildcard():
    evidence = [
        Evidence(origin="bundled", line=i, digest=sha256(e.model_dump_json().encode()).hexdigest())
        for i, e in enumerate(DEFAULTS, 1)
    ]
    return learn("multiple_hosts", DEFAULTS, evidence)


def measure(files):
    rule = wildcard()
    baseline = json.loads(REPORT.read_text(encoding="utf8"))["baseline"]["angular"]
    results = {}
    for name, row in baseline["files"].items():
        if row["status"] == "excluded":
            continue
        source = files[name]
        result = conditional_preview(rule, source)
        changed = len(result["applied"])
        if changed and (result["output"] == source or changed > len(row["sites"])):
            raise ValueError(f"Unexpected conditional count in {name}")
        results[name] = dict(sites=len(row["sites"]), changed=changed, skipped=result["skipped"])
    return dict(
        archive=baseline["sha256"],
        files=results,
        changed_files=sum(bool(r["changed"]) for r in results.values()),
        changed_sites=sum(r["changed"] for r in results.values()),
        total_sites=sum(r["sites"] for r in results.values()),
        controlled_fixture=compare_nested(rule),
    )


if __name__ == "__main__":
    report = measure(dict(sources("angular")))
    Path(__file__).with_name("angular-sites.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf8"
    )
    print({k: v for k, v in report.items() if k != "files"})
