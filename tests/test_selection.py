import io
import json
import tarfile
from collections import Counter
from hashlib import sha256

import pytest

from tests.release.baseline_trial import inputs
from tests.release.selection import HERE, assess, inspect
from tests.release.validation import production_pins, validate_independent


def load(name):
    return json.loads((HERE / name).read_bytes())


def test_shortlist_is_separate_from_development():
    development = [p for p in production_pins() if not p["held_out"]]
    pins = load("release-candidates.json") + load("replacement-pins.json")
    validate_independent(development, [dict(p, held_out=True) for p in pins])
    with pytest.raises(ValueError, match="Invalid independent"):
        validate_independent([], [dict(pins[-1], commit="main", held_out=True)])
    for field in ("repo", "sha256"):
        values = [p[field].lower() for p in pins + development]
        assert len(set(values)) == len(values)
    report = load("selection.json")
    assert Counter(r["status"] for r in report["projects"]) == report["counts"]
    for pin, row in zip(pins, report["projects"], strict=True):
        assert pin.items() <= row.items()
        assert (row["status"] == "review") == any(
            not root["reasons"] for root in row["roots"].values()
        )


def test_lock_checks_match_packages():
    pkg = {"dependencies": {"react": "^18", "react-dom": "^18"}}
    packages = {"node_modules/" + k: {"version": "18.3.1"} for k in pkg["dependencies"]}
    files = {"src/index.js"}
    assert not assess("react", pkg, {"packages": packages}, {}, files)["reasons"]
    mismatch = {"dependencies": {"react": "^17", "react-dom": "^18"}}
    assert (
        "manifest and lock disagree for react"
        in assess("react", mismatch, {"packages": packages}, {}, files)["reasons"]
    )
    assert assess("react", pkg, {"packages": packages}, {}, set())["reasons"]
    packages["node_modules/react-dom"]["version"] = "18.2.0"
    assert assess("react", pkg, {"packages": packages}, {}, files)["reasons"]
    assert "no Angular application" in assess("angular", {}, {}, {}, set())["reasons"]


def test_baseline_trials_are_pinned_and_unscored():
    pins = {p["repo"]: p for p in load("replacement-pins.json")}
    trials = load("baseline-trials.json")
    assert len({r["repo"] for r in trials}) == len(trials)
    for row in trials:
        pin = pins[row["repo"]]
        assert row["commit"] == pin["commit"]
        assert row["archive_sha256"] == pin["sha256"]
        assert row["build"] in ("passed", "blocked")
        if "cases" in row:
            assert row["build"] == "passed"
            plan = load("eligibility/" + pin["sha256"] + ".json")
            assert plan.keys() == row["cases"].keys()
            assert all(plan[key].startswith("src/") and row["cases"][key] for key in plan)


def test_archive_guards():
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as tar:
        info = tarfile.TarInfo("root/../package.json")
        tar.addfile(info)
    raw = data.getvalue()
    with pytest.raises(ValueError, match="checksum"):
        inspect({"sha256": "bad"}, raw)
    with pytest.raises(ValueError, match="path"):
        inputs({"framework": "react", "sha256": sha256(raw).hexdigest()}, raw)
