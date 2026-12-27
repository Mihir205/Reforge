import json
import os
from hashlib import sha256

import pytest
from click.testing import CliRunner

from automigrate.cli import main
from automigrate.rules import promotion
from automigrate.rules.registry import get_candidate, lifecycle, register, registry
from automigrate.rules.schema import CONTRACT, Candidate, Evidence, Example


@pytest.mark.skipif(os.getenv("REFORGE_BROWSER_TESTS") != "1", reason="Requires Chrome")
def test_compiled_browser_promotion(tmp_path):
    db = tmp_path / "rules.db"
    for directory in ("before", "after"):
        folder = tmp_path / directory
        folder.mkdir()
        for name in ("visible", "ready"):
            template = (
                f'<div *ngIf="{name}">{name}</div>'
                if directory == "before"
                else f"@if ({name}) {{ <div>{name}</div> }}"
            )
            (folder / f"{name}.html").write_text(template)
    runner = CliRunner()
    args = ["rules", "--db", str(db)]
    learned = runner.invoke(
        main,
        [
            *args,
            "learn",
            "--before",
            str(tmp_path / "before"),
            "--after",
            str(tmp_path / "after"),
            "--id",
            "demo",
        ],
    )
    assert learned.exit_code == 0, learned.output
    promoted = runner.invoke(main, [*args, "promote", "demo", "--version", "1"])
    assert promoted.exit_code == 0, promoted.output
    assert json.loads(promoted.output)["checks"]["browser_states"] == 3
    assert runner.invoke(main, [*args, "rollback", "demo", "--version", "1"]).exit_code == 0
    with registry(db) as conn:
        assert lifecycle(conn, get_candidate(conn, "demo"))[0] == "disabled"


@pytest.fixture
def setup(tmp_path, monkeypatch):
    db = tmp_path / "rules.db"

    def create(suffix, **fields):
        examples = [
            Example(
                before=f'<div *ngIf="{v}">{v}{suffix}</div>',
                after=f"@if ({v}) {{ <div>{v}{suffix}</div> }}",
            )
            for v in ("ready", "visible")
        ]
        texts = [text for pair in examples for text in (pair.before, pair.after)]
        evidence = [
            Evidence(origin=str(i), line=1, digest=sha256(text.encode()).hexdigest())
            for i, text in enumerate(texts)
        ]
        rule = Candidate(
            id="demo",
            host="div",
            version=1,
            examples=examples,
            negatives=["<p>Keep</p>"],
            evidence=evidence,
            **CONTRACT,
        )
        with registry(db) as conn:
            return register(conn, rule.model_copy(update=fields))[0]

    def run(cmd, version=1, code=0):
        args = ["rules", "--db", str(db), cmd, "demo"]
        if cmd != "history":
            args.extend(["--version", str(version)])
        result = CliRunner().invoke(main, args)
        assert result.exit_code == code, (result.output, result.exception)
        return json.loads(result.output) if cmd != "disable" and code != 1 else result.output

    monkeypatch.setattr(
        promotion,
        "exercise",
        lambda db, r: dict(
            schema=True,
            examples=2,
            negatives=5,
            compiled=True,
            held_out=1,
            idempotent=True,
            render_states=2,
        ),
    )
    monkeypatch.setattr(
        promotion,
        "compare_browser",
        lambda r: dict(chrome="test", browser_states=3, snapshot="a" * 64),
    )
    return db, create, run


def test_promotion_and_rollback(setup):
    db, create, run = setup
    create("one")
    assert run("promote")["status"] == "active"
    create("two")
    assert run("promote", 2)["previous"]["version"] == 1
    assert run("inspect")["status"] == "disabled"
    assert run("rollback", 2)["restored"]["version"] == 1
    assert run("inspect")["status"] == "active"
    assert run("inspect", 2)["status"] == "disabled"
    assert "currently active" in run("rollback", 2, 1)
    events = run("history")
    assert events[-1]["event"] == "rolled_back"
    assert all(len(e["digest"]) == 64 for e in events)


@pytest.mark.parametrize("fields", [{"host": "*"}, {"model": "model"}, {"evidence": []}])
def test_review_policy(setup, fields, monkeypatch):
    _, create, run = setup
    if "evidence" in fields:
        fields["evidence"] = [Evidence(origin="bad", line=1, digest="0" * 64)]
    create("one", **fields)
    monkeypatch.setattr(promotion, "exercise", lambda *_: pytest.fail("policy bypass"))
    assert run("promote", code=2)["status"] == "human_review"
    assert run("inspect")["status"] == "inactive"
    assert run("history")[-1]["event"] == "review"


def test_browser_failure_keeps_previous(setup, monkeypatch):
    _, create, run = setup
    create("one")
    run("promote")
    create("two")
    monkeypatch.setattr(promotion, "compare_browser", lambda rule: {"browser_states": 2})
    assert run("promote", 2, 2)["status"] == "human_review"
    assert run("inspect", 1)["status"] == "active"
    assert run("inspect", 2)["status"] == "inactive"
    assert run("rollback")["restored"] is None
    assert run("inspect")["status"] == "disabled"


def test_explicit_disable_prevents_restore(setup):
    _, create, run = setup
    create("one")
    run("promote")
    create("two")
    run("promote", 2)
    run("disable", 1)
    assert "changed" in run("rollback", 2, 1)
    assert run("inspect", 2)["status"] == "active"
    assert run("inspect")["status"] == "disabled"
