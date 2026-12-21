"""Exercise real prompt construction, proposal validation and review routing."""

import json
from unittest.mock import Mock

import pytest
from langchain_core.messages import AIMessage

from automigrate.agent import graph
from automigrate.agent.nodes import llm_transform
from automigrate.agent.state import FileTask, TestResult as SuiteResult

SOURCE = '<div *ngIf="user$ | async as user">{{ user.name }}</div>'
PROPOSAL = '@if (user$ | async; as user) { <div>{{ user.name }}</div> }'


def run_queue(tmp_path, monkeypatch, responses, retries=0):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(graph, "AUTO_APPROVE_THRESHOLD", 0)
    model = Mock()
    model.invoke.side_effect = responses
    monkeypatch.setattr(llm_transform, "ChatOllama", Mock(return_value=model))
    source = tmp_path / "user.html"
    source.write_text(SOURCE, encoding="utf-8")
    later = tmp_path / "later.html"
    later.write_text('<p *ngIf="ok">OK</p>', encoding="utf-8")
    tested = []

    def run_tests(root, name, **kwargs):
        tested.append((name, (tmp_path / name).read_text(encoding="utf-8")))
        return SuiteResult(passed=True, total=1, failed=0, logs="passed")

    monkeypatch.setattr(graph, "run_test_suite", run_tests)
    graph.create_agent_graph().invoke({
        "project_path": str(tmp_path), "framework": "angular",
        "migration_type": "control_flow", "run_id": "review", "max_retries": retries,
        "file_queue": [FileTask(file_path="user.html", strategy="ambiguous"),
                       FileTask(file_path="later.html", strategy="deterministic")],
    })
    assert source.read_text(encoding="utf-8") == SOURCE
    assert "@if" in later.read_text(encoding="utf-8")
    report = tmp_path / "reports/review"
    ticket = (report / "review/REVIEW_user.html.md").read_text(encoding="utf-8")
    records = json.loads((report / "report.json").read_text())["files"]
    record = next(item for item in records if item["file"] == "user.html")
    assert record["human_review_required"]
    return model, record, ticket, tested


def test_model_proposal_requires_review_after_validation(tmp_path, monkeypatch):
    model, record, ticket, tested = run_queue(
        tmp_path, monkeypatch, [AIMessage(content="```html\n" + PROPOSAL + "\n```")]
    )
    messages = model.invoke.call_args.args[0]
    assert "@if (" in messages[0].content
    assert any("{{item}}" in message.content for message in messages[1:-1])
    assert SOURCE in messages[-1].content
    assert "ngif_async_pipe" in messages[-1].content
    assert tested[0] == ("user.html", PROPOSAL)
    assert record["failure_category"] == "model_review"
    assert "+" + PROPOSAL in ticket
    assert "awaiting human review" in ticket


@pytest.mark.parametrize("response, reason", [
    (ConnectionError(), "Ollama unavailable"),
    (TimeoutError(), "timed out"),
    (AIMessage(content=" "), "No migration produced"),
    (AIMessage(content="Here is the result"), "Expected an Angular @if"),
    (AIMessage(content="@if (x) { <div>"), "Expected an Angular @if"),
])
def test_model_failure_leaves_queue_usable(tmp_path, monkeypatch, response, reason):
    retries = 3 if isinstance(response, Exception) else 0
    model, record, ticket, tested = run_queue(tmp_path, monkeypatch, [response], retries)
    assert model.invoke.call_count == 1
    assert reason in ticket
    assert record["validation"]["tests"] == "skip"
    assert [name for name, _ in tested] == ["later.html"]


def test_invalid_proposal_retries_with_context(tmp_path, monkeypatch):
    model, record, ticket, tested = run_queue(
        tmp_path, monkeypatch, [AIMessage(content="bad"), AIMessage(content=PROPOSAL)], 1
    )
    assert "Expected an Angular @if" in model.invoke.call_args.args[0][0].content
    assert record["retry_count"] == 1
    assert PROPOSAL in ticket
    assert tested[0] == ("user.html", PROPOSAL)
