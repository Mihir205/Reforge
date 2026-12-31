import json
from pathlib import Path

import pytest

from automigrate.upgrades import run_stages


class ExampleUpgrade:
    name = "example"
    legacy_settings = False
    excludes = {".cache"}

    def current_major(self, root, target):
        return int((root / "version").read_text())

    def environment(self, major):
        return {"version": str(major)}

    def install(self, folder, major, initial, env):
        assert not (folder / ".cache").exists()
        (folder / "version").write_text(env["version"])
        return {}

    def migrate(self, previous, folder, major, initial, env, extra, transform):
        return {"migrations": [] if initial else ["example-change"]}

    def validate(self, folder, script, env):
        if script == "test" and folder.name == "example-2":
            raise ValueError("deliberate failure")

    def diagnose(self, output, major, stage, error, model):
        self.failure = (major, stage)


def test_non_angular_recovery(tmp_path):
    root, out = tmp_path / "source", tmp_path / "out"
    (root / ".cache").mkdir(parents=True)
    (root / "version").write_text("1")
    adapter = ExampleUpgrade()
    with pytest.raises(ValueError, match="deliberate"):
        run_stages(adapter, root, out, 3)
    assert adapter.failure == (2, "test")
    baseline = json.loads((out / "upgrade.json").read_bytes())
    assert len(baseline) == 1
    adapter.name = "different"
    with pytest.raises(ValueError, match="settings changed"):
        run_stages(adapter, root, out, 3, resume=True)
    adapter.name = "example"
    rows = run_stages(adapter, root, out, 3, resume=True)
    assert rows[:1] == baseline
    assert [row["major"] for row in rows] == [1, 2, 3]
    assert Path(rows[1]["path"]) != out / "example-2"
    assert rows[2]["migrations"] == ["example-change"]
    assert (root / "version").read_text() == "1"
    assert run_stages(adapter, root, out, 3, rollback=1) == baseline


def test_interrupted_build_resumes_from_last_commit(tmp_path):
    root, out = tmp_path / "source", tmp_path / "out"
    root.mkdir()
    (root / "version").write_text("1")
    adapter = ExampleUpgrade()

    def interrupt(folder, script, env):
        if env["version"] == "2" and script == "build":
            raise KeyboardInterrupt()

    adapter.validate = interrupt
    with pytest.raises(KeyboardInterrupt):
        run_stages(adapter, root, out, 2)
    assert json.loads((out / "progress.json").read_bytes()) == {
        "framework": "example",
        "major": 2,
        "stage": "build",
    }
    baseline = json.loads((out / "upgrade.json").read_bytes())
    assert len(baseline) == 1
    adapter.validate = lambda *args: None
    rows = run_stages(adapter, root, out, 2, resume=True)
    assert rows[:1] == baseline and Path(rows[-1]["path"]) != out / "example-2"
    assert not (out / "progress.json").exists()
    (out / "upgrade.json").write_text(json.dumps(rows[::-1]))
    with pytest.raises(ValueError, match="Invalid upgrade history"):
        run_stages(adapter, root, out, 2, resume=True)
    (out / "upgrade.json").write_text("[")
    with pytest.raises(ValueError, match="corrupt checkpoint"):
        run_stages(adapter, root, out, 2, resume=True)
