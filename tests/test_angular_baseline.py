"""Angular release baseline."""

import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from click.testing import CliRunner
from automigrate.cli import main

from automigrate.agent import graph
from automigrate.agent.state import FileTask, TestResult as SuiteResult
from automigrate.mcp_server.tools.apply_ast_transform import apply_ast_transform_to_string


def test_block_template_is_unchanged():
    template = Path(__file__).resolve().parents[1] / "fixtures/angular-baseline/after.html"
    source = template.read_text(encoding="utf-8")
    assert apply_ast_transform_to_string(source).transformed_content == source


def run_case(tmp_path, monkeypatch, source, retries=0):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "case.html").write_text(source, encoding="utf-8")
    return graph.create_agent_graph().invoke({
        "project_path": str(tmp_path),
        "framework": "angular",
        "migration_type": "control_flow",
        "run_id": "baseline",
        "dry_run": False,
        "max_retries": retries,
        "file_queue": [FileTask(file_path="case.html", strategy="deterministic")],
    })


def test_invalid_template_blocks_approval(tmp_path, monkeypatch):
    monkeypatch.setattr(graph, "run_test_suite", Mock(return_value=SuiteResult(
        passed=True, total=1, failed=0, logs="ok"
    )))
    result = run_case(tmp_path, monkeypatch, '<p *ngIf="ok">hello {</p>')
    assert "case.html" in result["escalated_files"]


def test_one_retry_runs_twice(tmp_path, monkeypatch):
    runner = Mock(return_value=SuiteResult(passed=False, total=1, failed=1, logs="failed"))
    monkeypatch.setattr(graph, "run_test_suite", runner)
    run_case(tmp_path, monkeypatch, '<p *ngIf="ok">hello</p>', retries=1)
    assert runner.call_count == 2


def test_unavailable_tests_get_no_passing_credit(tmp_path):
    result = graph.run_test_suite(str(tmp_path), "case.html", framework="angular")
    assert not result.passed


def test_run_scoped_rollback_and_report(tmp_path, monkeypatch):
    monkeypatch.setattr(graph, "AUTO_APPROVE_THRESHOLD", 75)
    monkeypatch.setattr(graph, "run_test_suite", Mock(return_value=SuiteResult(
        passed=True, total=1, failed=0, logs="ok"
    )))
    project = tmp_path / "project"
    project.mkdir()
    source = project / "a.html"
    original = b'<p *ngIf="ok">Hi</p>\r\n'
    source.write_bytes(original)
    unrelated = project / "other.bak"
    unrelated.write_bytes(b"unrelated")
    output = tmp_path / "custom"
    runner = CliRunner()
    result = runner.invoke(main, ["migrate", str(project), "--output-dir", str(output)])
    assert result.exit_code == 0, result.exception
    run, = output.iterdir()
    record = json.loads((run / "report.json").read_text())["files"][0]
    assert record["validation"]["type_check"] == "skip"
    assert record["confidence_score"] == 75
    assert "@if" in record["attempts"][0]["diff"]
    migrated = source.read_bytes()
    assert b"@if" in migrated
    command = ["rollback", str(project), "--run-dir", str(run)]
    source.write_bytes(b"edited")
    assert "changed since migration" in runner.invoke(main, command).output
    assert source.read_bytes() == b"edited"
    source.write_bytes(migrated)
    assert runner.invoke(main, command).exit_code == 0
    assert source.read_bytes() == original
    assert unrelated.read_bytes() == b"unrelated"


def test_successful_retry_uses_original_and_records_attempts(tmp_path, monkeypatch):
    monkeypatch.setattr(graph, "AUTO_APPROVE_THRESHOLD", 75)
    runner = Mock(side_effect=[
        SuiteResult(passed=False, total=1, failed=1, logs="failed"),
        SuiteResult(passed=True, total=1, failed=0, logs="passed"),
    ])
    monkeypatch.setattr(graph, "run_test_suite", runner)
    result = run_case(tmp_path, monkeypatch, '<p *ngIf="ok">hello</p>', retries=1)
    assert result["completed_files"] == ["case.html"]
    assert result["retry_counts"]["case.html"] == 1
    first, second = result["attempts"]["case.html"]
    assert first["diff"] == second["diff"]
    assert first["failure_category"] == "test_failure"
    assert second["failure_category"] is None


def test_validator_exception_restores_bytes(tmp_path, monkeypatch):
    original = '<p *ngIf="ok">hello</p>'
    monkeypatch.setattr(graph, "run_static_validation", Mock(side_effect=RuntimeError("offline")))
    with pytest.raises(RuntimeError, match="offline"):
        run_case(tmp_path, monkeypatch, original)
    assert (tmp_path / "case.html").read_bytes() == original.encode()


def test_failed_checks_override_low_threshold(tmp_path, monkeypatch):
    monkeypatch.setattr(graph, "AUTO_APPROVE_THRESHOLD", 0)
    original = '<p *ngIf="ok">hello</p>'
    monkeypatch.setattr(graph, "propose", lambda *_: "@if (ok) { <p>hello</p>")
    result = run_case(tmp_path, monkeypatch, original)
    checks = result["validation_results"]["case.html"]
    assert checks["SecretsScan"].passed
    assert not checks["VerificationAgent"].passed
    assert result["escalated_files"] == ["case.html"]
    assert (tmp_path / "case.html").read_text() == original
    ticket = tmp_path / "reports/baseline/review/REVIEW_case.html.md"
    content = ticket.read_text(encoding="utf-8")
    assert "Unbalanced braces" in content
    assert "+@if" in content
