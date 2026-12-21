"""Angular release baseline. Remove strict xfail markers as each defect is fixed."""

from pathlib import Path
from unittest.mock import Mock

import pytest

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


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Secrets scan overwrites verification")
def test_invalid_template_blocks_approval(tmp_path, monkeypatch):
    monkeypatch.setattr(graph, "run_test_suite", Mock(return_value=SuiteResult(
        passed=True, total=1, failed=0, logs="ok"
    )))
    result = run_case(tmp_path, monkeypatch, '<p *ngIf="ok">hello {</p>')
    assert "case.html" in result["escalated_files"]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Early escalation skips retries")
def test_one_retry_runs_twice(tmp_path, monkeypatch):
    runner = Mock(return_value=SuiteResult(passed=False, total=1, failed=1, logs="failed"))
    monkeypatch.setattr(graph, "run_test_suite", runner)
    run_case(tmp_path, monkeypatch, '<p *ngIf="ok">hello</p>', retries=1)
    assert runner.call_count == 2


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Missing test command counts as passing")
def test_unavailable_tests_get_no_passing_credit(tmp_path):
    result = graph.run_test_suite(str(tmp_path), "case.html", framework="angular")
    assert not result.passed
