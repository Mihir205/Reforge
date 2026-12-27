import json
from pathlib import Path

from tests.release.rule_coverage import classify, snapshot, summarize


def test_coverage_snapshot():
    data = snapshot()
    assert data == json.loads((Path(__file__).parent / "release/rule-coverage.json").read_text())
    original = data["original"]
    assert original["totals"]["required"] == 8
    assert original["totals"]["controls"] == 4
    for suite in data.values():
        assert suite["totals"]["false_positive"] == 0
        assert suite["totals"]["analysis_error"] == 0
        assert suite["totals"]["incorrect"] == 0
        for case in suite["cases"]:
            if case["result"] == "missed":
                assert case["reason"]
            if "fixture_warning" in case:
                assert case["actual"] == case["before"]


def test_incorrect_changes_and_analysis_errors_are_not_successes():
    rows = [
        dict(before=a, expected=b, result=classify(a, c, b))
        for a, b, c in [("a", "b", "b"), ("a", "b", "c"), ("a", "a", "c"), ("a", "a", None)]
    ]
    result = summarize(rows)
    assert result["coverage"] == 1
    assert result["accuracy"] == 1 / 3
    assert result["false_positive_rate"] == 0.5
    assert result["analysis_error"] == 1
    assert result["preserved"] == 0
