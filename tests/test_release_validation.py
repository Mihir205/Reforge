"""Exercise release harness guards without invoking npm or Chrome."""

import json
import subprocess
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    "sample,framework,source,target,legacy",
    [
        ("preact", "preact", "8.5.3", "10.26.4", "preact-compat"),
        ("vue-shared", "vue", "2.6.14", "3.5.22", "@vue/composition-api"),
    ],
)
def test_shared_module_reports(sample, framework, source, target, legacy):
    path = Path(__file__).parent / "release/examples" / f"{sample}-report.json"
    data = json.loads(path.read_bytes())
    assert data["framework"] == framework and data["sample"] == sample
    assert data["source"][framework] == source and legacy in data["source"]
    assert data["target"] == {framework: target}
    first, last = int(source.split(".")[0]), int(target.split(".")[0])
    assert [stage["major"] for stage in data["stages"]] == [first, last]
    assert all(stage["build"] == stage["test"] == "passed" for stage in data["stages"])
    assert data["injected_failure"] == last
    assert data["resumed_from"] == data["rollback_to"] == first
    assert data["input_unchanged"] and data["browser_match"] and data["replay_browser_match"]
    assert {"src/shared.js", "src/main.js"} <= set(data["affected"])
    if framework == "preact":
        assert data["states"] == ["Start", "Updated"]


@pytest.fixture
def harness(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parent / "release"))
    import verify_stages

    root = tmp_path / "sample"
    root.mkdir()
    (root / "app.js").write_text("original")
    output = tmp_path / "output"

    def verify(fail_at=None):
        return verify_stages.verify_stages("example", root, output, ["upgrade"], 1, 2, fail_at)

    return root, output, verify


def test_detects_preview_edit(harness, monkeypatch):
    root, _, verify = harness

    def run(args, **kwargs):
        (root / "app.js").write_text("edited")
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(AssertionError, match="Input project changed"):
        verify()


def test_detects_ignored_failure(harness, monkeypatch):
    _, _, verify = harness
    monkeypatch.setattr(subprocess, "run", lambda args, **kw: subprocess.CompletedProcess(args, 0))
    with pytest.raises(AssertionError, match="failure was ignored"):
        verify(2)


def test_browser_mismatch_blocks_report(harness, monkeypatch):
    root, output, verify = harness

    def run(args, **kwargs):
        if "--dry-run" not in args:
            rows = []
            for major in (1, 2):
                folder = output / str(major)
                folder.mkdir(parents=True)
                (folder / "snapshot.json").write_text(json.dumps({"text": str(major)}))
                rows.append(dict(major=major, path=str(folder), migrations=["change"]))
            (output / "upgrade.json").write_text(json.dumps(rows))
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(AssertionError, match="Browser output changed"):
        verify()
    assert not (root.parent / "sample-report.json").exists()
