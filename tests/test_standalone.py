import pytest

from automigrate.adapters.angular import standalone
from automigrate.agent.files import rollback_run


def test_group_restores_removed_module_and_partial_writes(tmp_path, monkeypatch):
    (tmp_path / "src").mkdir()
    before = {"src/module.ts": b"module", "src/app.ts": b"app", "src/main.ts": b"main"}
    for name, data in before.items():
        (tmp_path / name).write_bytes(data)
    edits = {"src/module.ts": None, "src/app.ts": b"standalone", "src/main.ts": b"bootstrap"}
    state = dict(project_path=str(tmp_path), output_dir=str(tmp_path), run_id="failed")
    write = standalone.replace_bytes

    def fail(path, data):
        if path.name == "main.ts":
            raise OSError("interrupted")
        write(path, data)

    monkeypatch.setattr(standalone, "replace_bytes", fail)
    with pytest.raises(OSError, match="interrupted"):
        standalone.publish(tmp_path, state, before, edits)
    assert standalone.sources(tmp_path) == before
    monkeypatch.setattr(standalone, "replace_bytes", write)
    state["run_id"] = "success"
    standalone.publish(tmp_path, state, before, edits)
    assert not (tmp_path / "src/module.ts").exists()
    assert rollback_run(tmp_path, tmp_path / "success") == 3
    assert standalone.sources(tmp_path) == before


def test_unresolved_import_blocks_schematic(tmp_path, monkeypatch):
    monkeypatch.setattr(
        standalone,
        "build_graph",
        lambda stage: {
            "diagnostics": [],
            "unresolved": [{"source": "src/main.ts", "reason": "unresolved module"}],
        },
    )
    monkeypatch.setattr(
        standalone, "command", lambda *args: pytest.fail("Must stop before editing")
    )
    report = {}
    with pytest.raises(ValueError, match="Unresolved"):
        standalone.convert(tmp_path, tmp_path, report, {})
    assert report["unresolved"][0]["source"] == "src/main.ts"
