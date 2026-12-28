import json
from pathlib import Path

from tests.release.rule_coverage import classify, snapshot, summarize
from tests.release.upstream_coverage import PROJECTS


def test_release_evidence():
    def load(name):
        return json.loads((Path(__file__).parent / "release" / name).read_text(encoding="utf8"))

    upstream = load("upstream-results.json")
    assert upstream.keys() == PROJECTS.keys()
    for framework, (repo, tag, digest) in PROJECTS.items():
        row = upstream[framework]
        assert (row["repository"], row["tag"], row["sha256"]) == (repo, tag, digest)
        assert row["scanned"] >= row["candidates"] > 0
        assert len(set(row["changed"] + row["unchanged"])) == row["candidates"]
        assert row["second_pass_changes"] == 0
    assert set(upstream["react"]["changed"]) == {"src/dom/pure.ts", "src/server/pure.ts"}
    apps = load("angular-repeat.json")
    assert set(apps) == {"toh-pt2", "forms"}
    for row in apps.values():
        assert row["matching_browser_states"] and row["changed"]
        assert row["second_pass_changes"] == 0
    browser = load("grouped-results.json")
    assert browser["browser_projects_passed"] == browser["browser_projects_total"] == 4
    assert browser["grouped_export_checks_passed"] == 3
    assert browser["totals"]["correct"] == browser["totals"]["required"] == 8


def test_coverage_snapshot():
    data = snapshot()
    assert data == json.loads((Path(__file__).parent / "release/rule-coverage.json").read_text())
    original = data["original"]
    assert original["totals"]["required"] == 8
    assert original["totals"]["controls"] == 4
    for name in ("corrected_v2", "expanded"):
        suite = data[name]
        assert suite["totals"]["required"] == suite["totals"]["correct"] == 8
        assert suite["totals"]["preserved"] == 4
        assert all(row["correct"] == 2 for row in suite["frameworks"].values())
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
