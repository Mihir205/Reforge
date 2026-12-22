import json
from unittest.mock import Mock

from click.testing import CliRunner
import pytest
from pydantic import ValidationError

from automigrate.cli import main
from automigrate.rules.learn import DEFAULTS, compare
from automigrate.rules.schema import Candidate, Example


def directories(tmp_path, pairs=DEFAULTS):
    before, after = tmp_path / "before", tmp_path / "after"
    before.mkdir(exist_ok=True)
    after.mkdir(exist_ok=True)
    for i, pair in enumerate(pairs):
        (before / f"{i}.html").write_text(pair.before)
        (after / f"{i}.html").write_text(pair.after)
    return ["learn", "--before", str(before), "--after", str(after)]


def invoke(tmp_path, *args, success=True):
    runner = CliRunner()
    result = runner.invoke(main, ["rules", "--db", str(tmp_path / "rules.db"), *args])
    if success:
        assert result.exit_code == 0, (result.output, result.exception)
        return json.loads(result.output)
    assert result.exit_code != 0
    return result.output


def test_inactive_versions_and_conflicts(tmp_path):
    args = directories(tmp_path)
    created = invoke(tmp_path, *args)
    assert created["status"] == "inactive"
    assert invoke(tmp_path, *args)["outcome"] == "duplicate"
    assert "Duplicate" in invoke(tmp_path, *args, "--id", "another", success=False)
    old = invoke(tmp_path, "inspect", created["id"])
    assert old["host"] == "*" and len(old["evidence"]) == 4
    assert old["operations"] == ["remove_ngIf", "wrap_if"]
    other = Example(before='<div *ngIf="ok">Other</div>', after='@if (ok) { <div>Other</div> }')
    directories(tmp_path, [DEFAULTS[0], other])
    assert "Conflicting" in invoke(tmp_path, *args, "--id", "div_only", success=False)
    assert invoke(tmp_path, *args)["version"] == 2
    assert invoke(tmp_path, "inspect", created["id"])["host"] == "div"
    assert invoke(tmp_path, "inspect", created["id"], "--version", "1") == old
    assert old.pop("checks") == {}
    Candidate.model_validate(old)
    for change in ({"status": "active"}, {"operations": ["exec"]}, {"code": "unexpected"},
                   {"preconditions": []}, {"captures": ["element"]}):
        with pytest.raises(ValidationError):
            Candidate.model_validate(old | change)


@pytest.mark.parametrize("after", [
    "@if (wrong) { <div>Welcome</div> }",
    "@if (loggedIn) { <div>Changed</div> }",
    "@if (loggedIn) { <div id='extra'>Welcome</div> }",
    "@if (loggedIn) { <div>Welcome</div> } @else { <i>Else</i> }",
    "@if (loggedIn) { <div>Welcome</div> }<script>bad()</script>",
    "",
])
def test_reject_unrelated_edits(after):
    with pytest.raises(ValueError):
        compare([Example(before=DEFAULTS[0].before, after=after), DEFAULTS[1]], [])


def test_no_generalization_from_copies_or_unsafe_bindings():
    with pytest.raises(ValueError, match="vary"):
        compare([DEFAULTS[0], DEFAULTS[0]], [])
    with pytest.raises(ValueError, match="contradicts"):
        compare(DEFAULTS, [DEFAULTS[0].before])


def test_grounded_generation(tmp_path, monkeypatch):
    project = tmp_path / "app"
    project.mkdir()
    (project / "app.ts").write_text(
        "import {Component} from '@angular/core';"
        "@Component({templateUrl:'./app.html'}) export class App {}")
    (project / "app.html").write_text('<p *ngIf="visible">Visible</p>')
    model = Mock()
    monkeypatch.setattr("langchain_ollama.ChatOllama", Mock(return_value=model))
    response = {"operation": "wrap_if", "directive": "ngIf",
                "positive": {"before": '<b *ngIf="show">Text</b>',
                             "after": "@if (show) { <b>Text</b> }"},
                "negative": "<b>Text</b>"}
    args = ["generate", "--project", str(project), "--docs-db", str(tmp_path / "docs.db")]
    model.invoke.return_value.content = json.dumps(response | {"execute": "unexpected"})
    invoke(tmp_path, *args, success=False)
    assert invoke(tmp_path, "list") == []
    model.invoke.return_value.content = json.dumps(response)
    result = invoke(tmp_path, *args)
    prompt = model.invoke.call_args.args[0]
    assert "USES_TEMPLATE" in prompt and "remove_ngIf" in prompt and "Replaces" in prompt
    candidate = invoke(tmp_path, "inspect", result["id"])
    assert candidate["examples"][-1] == response["positive"]
    assert candidate["graph_digest"]
    assert candidate["evidence"][-1]["origin"].endswith(".md")
    assert candidate["status"] == "inactive"
