"""Exercise release harness guards without invoking npm or Chrome."""

import json
import subprocess
from pathlib import Path

import pytest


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
