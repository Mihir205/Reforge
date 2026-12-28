"""Reproduce source-level triage independently of the controlled benchmarks."""

import argparse
import json
import subprocess
from collections import Counter
from pathlib import Path

from automigrate.analysis.index import CompilerParser

from .learning_benchmark import CASES
from .upstream_coverage import PROJECTS, evaluate, select_files, sources

HERE = Path(__file__).resolve().parent
REPORT = HERE / "real-world.json"
EXTRA = (
    "testing-library/react-testing-library",
    "v13.4.0",
    "7c734e5d0e35101939d724d101c8651dec8f749842785bd2f826bcd760895ee9",
)


def classify(framework, selected, changed):
    files = {
        path: text
        for path, text in selected.items()
        if not (framework == "angular" and path.startswith("demo/src/public/releases/"))
    }
    data = dict(
        framework=framework,
        files=files,
        host=CASES[framework][0] if framework != "angular" else None,
    )
    response = subprocess.run(
        ["node", HERE / "real_world.mjs", CompilerParser().root.resolve()],
        input=json.dumps(data),
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=True,
        timeout=90,
    )
    facts = json.loads(response.stdout)
    rows = {}
    for path in sorted(selected):
        if path not in files:
            status, reason, sites = "excluded", "archived ng-bootstrap release demo", []
        else:
            fact = facts[path]
            sites = fact["sites"]
            if fact["invalid"]:
                status, reason = "review", "parser diagnostics"
            elif not sites:
                status, reason = "excluded", "no matching syntax node"
            elif path.endswith(".d.ts"):
                status, reason = "review", "declaration file"
            elif path in changed:
                status, reason = "changed", "source edit only"
            else:
                reasons = sorted({reason for site in sites for reason in site["reasons"]})
                if len(sites) > 1:
                    reasons.append("multiple sites")
                status = "unsupported" if reasons else "review"
                reason = ", ".join(reasons) or "inspect matcher guards"
        rows[path] = dict(status=status, reason=reason, sites=sites, edited=path in changed)
    return rows


def measure(framework, project, original=None):
    files = dict(sources(framework, project))
    selected = select_files(framework, files)
    if original is not None and set(selected) != set(original["changed"] + original["unchanged"]):
        raise ValueError("Original file set changed")
    edits = evaluate(framework, files)["changed"]
    rows = classify(framework, selected, set(edits))
    counts = Counter(row["status"] for row in rows.values())
    return dict(
        repository=project[0],
        tag=project[1],
        sha256=project[2],
        scanned=len(files),
        matched=len(rows),
        counts=dict(counts),
        files=rows,
    )


def snapshot():
    prior = json.loads((HERE / "upstream-results.json").read_text(encoding="utf8"))
    baseline = {name: measure(name, project, prior[name]) for name, project in PROJECTS.items()}
    return dict(baseline=baseline, expansion={"react": measure("react", EXTRA)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data = snapshot()
    for group, projects in data.items():
        for name, row in projects.items():
            print(group, name, row["scanned"], row["matched"], row["counts"])
    if args.check:
        if data != json.loads(REPORT.read_text(encoding="utf8")):
            raise SystemExit("Real-world classifications changed. Inspect the differences.")
    else:
        REPORT.write_text(json.dumps(data, indent=2) + "\n", encoding="utf8")
