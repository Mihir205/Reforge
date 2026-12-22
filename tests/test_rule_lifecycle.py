import json

import pytest
from click.testing import CliRunner

from automigrate.cli import main
from automigrate.rules import execution, validation
from automigrate.rules.learn import DEFAULTS, learn
from automigrate.rules.registry import approve, get_candidate, lifecycle, register, registry
from automigrate.rules.schema import Evidence
from automigrate.agent.state import TestResult as SuiteResult


@pytest.fixture
def rule_cli(tmp_path):
    database = tmp_path / "rules.db"
    with registry(database) as db:
        register(db, learn("wrap", DEFAULTS, [Evidence(origin="fixture", digest="0"*64, line=1)]))

    def run(command, *args, success=True):
        result = CliRunner().invoke(main, ["rules", "--db", str(database), command,
                                           "wrap", "--version", "1", *map(str, args)])
        assert (result.exit_code == 0) == success, (result.output, result.exception)
        return result.output
    return run


def test_approval_gates_and_failed_retest(rule_cli, tmp_path, monkeypatch):
    assert "examples" in rule_cli("validate")
    assert "before approval" in rule_cli("approve", success=False)
    assert "active version" in rule_cli("apply", "--project", tmp_path, success=False)
    monkeypatch.setattr(validation, "compile_fixture", lambda template: None)
    assert json.loads(rule_cli("test"))["idempotent"]
    rule_cli("approve")
    assert json.loads(rule_cli("inspect"))["status"] == "active"
    with registry(tmp_path / "rules.db") as db:
        second, _ = register(db, learn("wrap", DEFAULTS, [
            Evidence(origin="changed", digest="1"*64, line=1)]))
        assert second.version == 2 and lifecycle(db, second)[0] == "inactive"
        with pytest.raises(ValueError, match="before approval"):
            approve(db, second)
        assert lifecycle(db, get_candidate(db, "wrap", 1))[0] == "active"
    rule_cli("disable")
    assert "before approval" in rule_cli("approve", success=False)
    assert "active version" in rule_cli("apply", "--project", tmp_path, success=False)

    def fail(template):
        raise ValueError("compiler failed")

    monkeypatch.setattr(validation, "compile_fixture", fail)
    assert "compiler failed" in rule_cli("test", success=False)
    assert json.loads(rule_cli("inspect"))["status"] == "inactive"


def test_shared_templates_are_excluded(tmp_path, monkeypatch):
    manifest = tmp_path / "node_modules/@angular/core/package.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text('{"version":"20.3.0"}')
    rule = learn("wrap", DEFAULTS, [Evidence(origin="fixture", digest="0"*64, line=1)])
    monkeypatch.setattr(execution, "build_graph", lambda root: {
        "edges": [dict(kind="USES_TEMPLATE", target="shared.html", owner=i) for i in ("A", "B")],
        "migration_units": [["shared.html"]],
    })
    assert execution.plan(tmp_path, rule) == {}


def test_partial_write_and_failed_suite_recovery(rule_cli, tmp_path, monkeypatch):
    monkeypatch.setattr(validation, "compile_fixture", lambda template: None)
    rule_cli("test")
    rule_cli("approve")
    root = tmp_path / "project"
    root.mkdir()
    files = [root / "a.html", root / "b.html"]
    original = b'<p *ngIf="ok">Hello</p>\r\n'
    for path in files:
        path.write_bytes(original)
    edits = {p.name: (original, b"@if (ok) { <p>Hello</p> }") for p in files}
    monkeypatch.setattr(execution, "plan", lambda *args: edits)
    write = execution.replace_bytes

    def partial(path, data):
        if path == files[1]:
            assert files[0].read_bytes() != original
            raise OSError("second write failed")
        write(path, data)

    args = ["--project", root, "--output-dir", tmp_path / "runs"]
    monkeypatch.setattr(execution, "replace_bytes", partial)
    assert "second write failed" in rule_cli("apply", *args, success=False)
    assert all(p.read_bytes() == original for p in files)
    monkeypatch.setattr(execution, "replace_bytes", write)

    def failed(*args, **kwargs):
        assert all(p.read_bytes() != original for p in files)
        return SuiteResult(passed=False, total=1, failed=1, logs="failed")

    monkeypatch.setattr(execution, "run_test_suite", failed)
    assert "test_failure" in rule_cli("apply", *args, success=False)
    assert all(p.read_bytes() == original for p in files)

    def concurrent(*args, **kwargs):
        files[1].write_bytes(b"external edit")
        return failed()

    monkeypatch.setattr(execution, "run_test_suite", concurrent)
    assert "Manual recovery required for b.html" in rule_cli("apply", *args, success=False)
    assert files[0].read_bytes() == original
    assert files[1].read_bytes() == b"external edit"
