"""Run python -m tests.release.rule_coverage to measure edits without npm installs."""

import json
from pathlib import Path

from .learning_benchmark import evaluate


def classify(before, actual, expected):
    if actual is None:
        return "analysis_error"
    if before == expected:
        return "preserved" if actual == before else "false_positive"
    if actual == before:
        return "missed"
    return "correct" if actual == expected else "incorrect"


def summarize(rows):
    required = sum(r["before"] != r["expected"] for r in rows)
    controls = len(rows) - required
    counts = {
        key: sum(r["result"] == key for r in rows)
        for key in (
            "correct",
            "incorrect",
            "missed",
            "preserved",
            "false_positive",
            "analysis_error",
        )
    }
    covered = counts["correct"] + counts["incorrect"]
    attempted = covered + counts["false_positive"]
    return dict(
        required=required,
        controls=controls,
        covered=covered,
        attempted=attempted,
        coverage=covered / required if required else None,
        accuracy=counts["correct"] / attempted if attempted else None,
        false_positive_rate=counts["false_positive"] / controls if controls else None,
        **counts,
    )


def report(expanded, *, corrected=False):
    rows = []
    frameworks = {}
    for name, inputs, outputs, expected, _ in evaluate(expanded, corrected=corrected):
        labels = (
            ("simple", "alias", "static")
            if name == "angular"
            else (
                ("multiline", "grouped_alias", "namespace")
                if expanded
                else ("single_alias", "grouped", "type_only")
            )
        )
        cases = []
        for label, before, actual, target in zip(labels, inputs, outputs, expected, strict=True):
            result = classify(before, actual, target)
            row = dict(
                id=f"{name}.{label}", before=before, expected=target, actual=actual, result=result
            )
            if name == "react" and label == "grouped" and not corrected:
                row["fixture_warning"] = (
                    "Historical syntax-only case. Neither react-dom/test-utils 18.3.1 nor "
                    "react 19.2.4 exports render. Do not approve this rewrite."
                )
            if result == "missed":
                row["reason"] = {
                    "alias": "The conditional matcher excludes alias declarations.",
                    "grouped": "Group contains a binding outside the evidenced move.",
                    "grouped_alias": "Group or local binding failed an import guard.",
                }.get(label, "Expected edit was skipped. Investigate matcher or guard.")
            cases.append(row)
        frameworks[name] = summarize(cases)
        rows.extend(cases)
    return dict(totals=summarize(rows), frameworks=frameworks, cases=rows)


def snapshot():
    return dict(
        original=report(False), corrected_v2=report(False, corrected=True), expanded=report(True)
    )


if __name__ == "__main__":
    data = snapshot()
    Path(__file__).with_name("rule-coverage.json").write_text(
        json.dumps(data, indent=2) + "\n", encoding="utf-8"
    )
    for name, suite in data.items():
        print(name, suite["totals"])
