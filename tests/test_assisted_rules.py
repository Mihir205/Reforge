import json
from unittest.mock import Mock

import httpx
import pytest
from click.testing import CliRunner

from automigrate.cli import main
from automigrate.knowledge.store import database, ingest
from automigrate.rules import assisted

PROPOSAL = dict(
    operation="rename_call",
    symbol="oldLabel",
    replacement="formatLabel",
    positive=["fresh.title"],
    negative="collision",
    steps=["update_imports", "update_calls"],
)


@pytest.fixture
def example(tmp_path):
    project = tmp_path / "app"
    project.mkdir()
    (project / "one.ts").write_text("import {b} from './two';")
    (project / "two.ts").write_text("export const b = 1;")
    for file, fn in [("before", "oldLabel"), ("after", "formatLabel")]:
        (tmp_path / f"{file}.ts").write_text(
            f"import {{ {fn} }} from 'ui';\n{fn}(name);\n{fn}(person.title);"
        )
    docs = tmp_path / "docs.db"
    with database(docs) as db:
        ingest(
            db,
            "Replace oldLabel with formatLabel",
            framework="ui",
            migration="rename_call",
            origin="local",
            kind="guide",
            source_range="==1.0.0",
            target_range="==2.0.0",
        )

    def run(*args):
        return CliRunner().invoke(main, ["rules", "--db", str(tmp_path / "rules.db"), *args])

    args = [
        "assist",
        "--framework",
        "ui",
        "--id",
        "labels",
        "--from-version",
        "1.0.0",
        "--to-version",
        "2.0.0",
        "--before",
        str(tmp_path / "before.ts"),
        "--after",
        str(tmp_path / "after.ts"),
        "--project",
        str(project),
        "--docs-db",
        str(docs),
        "--query",
        "oldLabel",
    ]
    return run, args


def test_retry_and_persistence(example, monkeypatch):
    run, args = example
    stub = Mock(side_effect=[json.dumps(PROPOSAL | {"replacement": "wrong"}), json.dumps(PROPOSAL)])
    monkeypatch.setattr(assisted, "request", stub)
    result = run(*args)
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["status"] == "inactive"
    prompt = stub.call_args.args[1]
    assert "observed original" in prompt and "IMPORTS" in prompt and "Replace oldLabel" in prompt
    candidate = json.loads(run("inspect", "labels").output)
    assert candidate["provider"] == "ollama" and len(candidate["corrections"]) == 1
    assert candidate["documents"][0]["origin"] == "local"
    assert run("approve", "labels", "--version", "1").exit_code
    assert run("test", "labels", "--version", "1").exit_code == 0


@pytest.mark.parametrize(
    "response",
    [
        "not json",
        json.dumps(PROPOSAL | {"execute": "unexpected"}),
        json.dumps(PROPOSAL | {"positive": ["run()"]}),
        json.dumps(PROPOSAL | {"positive": ["name"]}),
    ],
)
def test_blocked_output(example, monkeypatch, response):
    run, args = example
    stub = Mock(return_value=response)
    monkeypatch.setattr(assisted, "request", stub)
    result = run(*args, "--retries", "2")
    assert result.exit_code == 2 and stub.call_count == 3, result.output
    assert json.loads(result.output)["status"] == "human_review"
    assert json.loads(run("list").output) == []


def test_architecture_review(example, monkeypatch, tmp_path):
    run, args = example
    (tmp_path / "after.ts").write_text("const router = setupRouter();")
    monkeypatch.setattr(
        assisted,
        "request",
        Mock(
            return_value=json.dumps(
                PROPOSAL
                | {"operation": "human_review", "steps": ["review_routing", "check_consumers"]}
            )
        ),
    )
    result = run(*args)
    assert result.exit_code == 2 and "review_routing" in result.output
    assert json.loads(run("list").output) == []


def test_evidence_guard_before_model(example, monkeypatch, tmp_path):
    run, args = example
    stub = Mock(side_effect=AssertionError("No inference without evidence"))
    monkeypatch.setattr(assisted, "request", stub)
    after = tmp_path / "after.ts"
    after.write_text(after.read_text().replace("formatLabel", "unsupported"))
    result = run(*args)
    assert result.exit_code == 2 and "both API names" in result.output
    args[args.index("2.0.0")] = "3.0.0"
    assert "No compatible" in run(*args).output
    stub.assert_not_called()


def test_missing_dependency_requires_review(example, monkeypatch, tmp_path):
    run, args = example
    (tmp_path / "app/one.ts").write_text("import './missing';")
    monkeypatch.setattr(assisted, "request", Mock(return_value=json.dumps(PROPOSAL)))
    assert run(*args).exit_code == 2
    assert json.loads(run("list").output) == []


def test_cloud_opt_in_and_local_default(monkeypatch):
    stub = Mock()
    monkeypatch.setattr(httpx.Client, "post", stub)
    for url, allow in [
        ("https://example.org/chat", False),
        ("http://example.org/chat", True),
        (None, True),
    ]:
        with pytest.raises(ValueError):
            assisted.request("test", "context", url, allow)
    stub.assert_not_called()
    monkeypatch.setenv("REFORGE_CLOUD_KEY", "sample")
    stub.return_value.raise_for_status.return_value.json.return_value = {"response": "local"}
    assert assisted.request("test", "context", None, False) == "local"
    assert stub.call_args.args[0].startswith("http://127.0.0.1:")
    assert stub.call_args.kwargs["headers"] == {}
    stub.return_value.raise_for_status.return_value.json.return_value = {
        "choices": [{"message": {"content": "remote"}}]
    }
    assert assisted.request("test", "context", "https://example.org/chat", True) == "remote"
    assert stub.call_args.kwargs["headers"]["Authorization"] == "Bearer sample"
