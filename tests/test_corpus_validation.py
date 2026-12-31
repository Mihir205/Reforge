import json
from hashlib import sha256

import pytest

from tests.release import validation as v
from tests.release.upstream_coverage import sources


def test_candidate_screening():
    from tests.release.candidate_audit import screen

    audit = json.loads((v.HERE / "candidate-audit.json").read_bytes())
    pins = json.loads((v.HERE / "release-candidates.json").read_bytes())
    assert audit["screened"] == len(pins)
    for pin, row in zip(pins, audit["projects"], strict=True):
        assert pin.items() <= row.items()
        assert len(row["locked_roots"]) <= row["build_test_roots"]
    assert audit["with_locked_root"] == sum(bool(p["locked_roots"]) for p in audit["projects"])
    with pytest.raises(ValueError, match="checksum mismatch"):
        screen(pins[0], b"bad archive")


def test_independent_case_coverage(tmp_path, monkeypatch):
    monkeypatch.setattr(v, "HERE", tmp_path)
    for folder in ("eligibility", "held-out"):
        (tmp_path / folder).mkdir()
    row = dict(
        held_out=True,
        sha256="archive",
        framework="react",
        outputs_sha256="digest",
        changed_files=["app.js"],
    )
    assert v.independent_coverage([row])["percent"] is None
    plan = tmp_path / "eligibility/archive.json"
    plan.write_text(json.dumps({"first": "app.js", "missed": "unhandled.js"}))
    evidence = dict(
        framework="react",
        outputs_sha256="digest",
        verified_files=["app.js"],
        critical_regressions=0,
        build=True,
        test=True,
        browser_match=True,
        rollback=True,
        input_unchanged=True,
        replay_browser_match=True,
        eligibility_sha256=sha256(plan.read_bytes()).hexdigest(),
    )
    path = tmp_path / "held-out/archive.json"
    for ids in (["first", "first"], ["missed"], ["unknown"]):
        path.write_text(json.dumps(dict(evidence, verified_cases=ids)))
        assert v.independent_coverage([row])["percent"] is None
    path.write_text(json.dumps(dict(evidence, verified_cases=["first"])))
    assert v.independent_coverage([row])["percent"] == 50
    plan.write_text('{"first": "app.js"}')
    assert v.independent_coverage([row])["percent"] is None


@pytest.mark.parametrize("passed,blocked", [(89999, True), (90000, False)])
def test_release_threshold_uses_exact_counts(monkeypatch, passed, blocked):
    rows = json.loads((v.HERE / "readiness.json").read_bytes())["projects"]
    monkeypatch.setattr(
        v,
        "independent_coverage",
        lambda _: dict(eligible=100000, verified=passed, percent=90.0),
    )
    report = v.production_report(rows)
    assert ("Independent case coverage below 90%" in report["blockers"]) is blocked


def test_candidate_inventory():
    candidates = json.loads((v.HERE / "release-candidates.json").read_bytes())
    development = [p for p in v.production_pins() if not p["held_out"]]
    pins = [dict(p, held_out=True) for p in candidates]
    v.validate_independent(development, pins)
    for name in v.FRAMEWORKS:
        assert sum(p["framework"] == name for p in pins) >= v.MIN_PROJECTS
    for change in (
        {"repo": development[0]["repo"].upper()},
        {"repo": "john-smilga/react-projects"},
        {"sha256": development[0]["sha256"]},
        {"tag": "../invalid"},
        {"held_out": False},
    ):
        with pytest.raises(ValueError):
            v.validate_independent(development, [pins[0] | change])
    with pytest.raises(ValueError):
        v.validate_independent(development, [pins[0], pins[0]])


def test_single_holdout_cannot_satisfy_framework_quota():
    rows = json.loads((v.HERE / "readiness.json").read_bytes())["projects"][:32]
    rows[0]["held_out"] = True
    assert "angular: only 1/10 independent projects" in v.production_report(rows)["blockers"]


def test_missing_isolated_target_blocks_release(monkeypatch):
    from automigrate.isolation import TARGETS

    monkeypatch.setitem(TARGETS, "angular", (17, 18, 20))
    rows = json.loads((v.HERE / "readiness.json").read_bytes())["projects"]
    assert "angular: isolated upgrades unavailable" in v.production_report(rows)["blockers"]


def test_production_readiness():
    report = json.loads((v.HERE / "readiness.json").read_bytes())
    rows = report["projects"]
    assert len(rows) >= 30
    assert report == v.production_report(rows)
    assert all(r["matched"] == r["changed"] + r["review"] for r in rows)
    assert not any(r["failures"] or r["repeat_edits"] for r in rows)
    assert all(not r["held_out"] for r in rows[:32])
    assert "Fewer than 72 release projects" in v.production_report(rows[:32])["blockers"]
    altered = [dict(rows[0], sha256="stale"), *rows[1:]]
    assert "Incomplete or mismatched production corpus" in v.production_report(altered)["blockers"]
    repeated = [dict(rows[0], repeat_edits=1), *rows[1:]]
    assert "Failed output or repeat checks" in v.production_report(repeated)["blockers"]


def test_release_command_blocks_without_independent_projects(monkeypatch, tmp_path):
    import sys

    rows = json.loads((v.HERE / "readiness.json").read_bytes())["projects"][:32]
    for name in ("rule-coverage.json", "project-wide.json"):
        (tmp_path / name).write_bytes((v.HERE / name).read_bytes())
    monkeypatch.setattr(v, "HERE", tmp_path)
    monkeypatch.setattr(v, "production_pins", lambda: rows)
    monkeypatch.setattr(v, "scan", lambda pin, cache: pin)
    monkeypatch.setattr(sys, "argv", ["validation", "--require-release"])
    with pytest.raises(SystemExit, match="1"):
        v.main()
    report = json.loads((tmp_path / "readiness.json").read_bytes())
    assert report["status"] == "blocked"
    assert "react: no independent release projects" in report["blockers"]


def test_saved_validation():
    report = json.loads((v.HERE / "validation.json").read_bytes())
    pins = json.loads((v.HERE / "validation-pins.json").read_bytes())
    assert len(pins) == len(report["projects"]) >= 20
    assert report["totals"]["scanned"] >= 10000
    for pin, row in zip(pins, report["projects"], strict=True):
        assert pin.items() <= row.items()
        assert row["matched"] == row["changed"] + row["review"]
        assert len(row["changed_files"]) == row["changed"]
        assert sum(row["reasons"].values()) == row["review"]
        assert row["exact_checks"] == row["exact_passed"]
        assert row["repeat_edits"] == 0 and not row["failures"]
    assert report == v.summarize(report["projects"])


def test_gate(monkeypatch):
    rows = json.loads((v.HERE / "validation.json").read_bytes())["projects"]
    with pytest.raises(ValueError, match="Duplicate"):
        v.summarize(rows + rows)
    monkeypatch.setattr(v, "verified", lambda row: False)
    assert v.summarize(rows)["status"] == "blocked"
    assert "Insufficient corpus" in v.summarize(rows[:1])["blockers"]


def test_bad_cache(tmp_path):
    (tmp_path / "example_repo.tgz").write_bytes(b"wrong archive")
    with pytest.raises(ValueError, match="Unexpected archive"):
        list(sources("react", ("example/repo", "tag", "abc"), cache=tmp_path))


def test_stale_evidence(tmp_path, monkeypatch):
    monkeypatch.setattr(v, "HERE", tmp_path)
    folder = tmp_path / "held-out"
    folder.mkdir()
    row = dict(sha256="archive", framework="react", outputs_sha256="digest", changed_files=["a.js"])
    assert not v.verified(row)
    evidence = dict(
        framework="react",
        outputs_sha256="digest",
        critical_regressions=0,
        verified_files=["a.js"],
        build=True,
        test=True,
        browser_match=True,
        rollback=True,
        input_unchanged=True,
        replay_browser_match=True,
    )
    path = folder / "archive.json"
    path.write_text(json.dumps(evidence))
    assert v.verified(row)
    assert not v.verified(dict(row, outputs_sha256="changed"))
    path.write_text(json.dumps(dict(evidence, rollback=False)))
    assert not v.verified(row)


def test_strict_exit(tmp_path, monkeypatch):
    rows = json.loads((v.HERE / "readiness.json").read_bytes())["projects"]
    for name in ("discovery-pins.json", "release-holdout.json"):
        (tmp_path / name).write_bytes((v.HERE / name).read_bytes())
    pins = (v.HERE / "validation-pins.json").read_bytes()
    (tmp_path / "validation-pins.json").write_bytes(pins)
    (tmp_path / "rule-coverage.json").write_bytes((v.HERE / "rule-coverage.json").read_bytes())
    (tmp_path / "project-wide.json").write_bytes((v.HERE / "project-wide.json").read_bytes())
    monkeypatch.setattr(v, "HERE", tmp_path)
    monkeypatch.setattr(
        v, "scan", lambda pin, cache: next(r for r in rows if r["repo"] == pin["repo"])
    )
    monkeypatch.setattr("sys.argv", ["validation", "--require-release"])
    with pytest.raises(SystemExit) as caught:
        v.main()
    assert caught.value.code == 1
    assert json.loads((tmp_path / "readiness.json").read_bytes())["blockers"]


def test_batch():
    inputs = {"a.html": '<p *ngIf="valid">hello</p>', "b.html": '<p *ngIf="data | async">x</p>'}
    rows = v.inspect("angular", inputs)
    assert rows["a.html"]["output"] == v.expected("angular", "a.html", inputs["a.html"])
    assert rows["b.html"]["output"] == inputs["b.html"]
    assert rows["b.html"]["reason"]
