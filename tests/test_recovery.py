import json
from unittest.mock import Mock

import pytest

from automigrate.knowledge.store import database, ingest
from automigrate.rules import assisted, imports
from automigrate.rules.recovery import combined
from tests.test_import_rules import seed, setup  # noqa: F401


@pytest.fixture
def groups(setup):  # noqa: F811
    root, before, after, run = setup
    args = seed(setup, "vue", "@vue/composition-api", "ref")
    for n, group in enumerate(("ref, computed", "watch, ref", "computed, watch")):
        text = "import { " + group + " } from '@vue/composition-api';"
        (before / f"test{n}.ts").write_text(text + "\n// private fixture")
        (after / f"test{n}.ts").write_text(
            text.replace("@vue/composition-api", "vue") + "\n// private fixture"
        )
    with database(root / "docs.db") as db:
        for kind in ("guide", "codemod"):
            ingest(
                db,
                kind + " @vue/composition-api vue computed ref watch",
                kind=kind,
                origin="fixture/" + kind,
                framework="vue",
                migration="move_import",
                source_range="==18.0.0",
                target_range="==19.0.0",
            )
    return args, run, before, after


VALID = json.dumps(dict(operation="move_group", symbols=["watch", "computed", "ref"]))
OPTIONS = ["--fallback-model", "test", "--retries", "2"]


def test_duplicate_groups_cannot_supply_missing_evidence():
    def group(names):
        return dict(host="old", destination="new", symbols=names, retained=[])

    pair = group(["a", "b"])
    with pytest.raises(ValueError, match="two distinct groups"):
        combined([pair, pair, group(["a", "c"]), group(["a", "c"])])


def test_retry_and_offline_reuse(groups, monkeypatch):
    args, run, _, _ = groups
    stub = Mock(
        side_effect=['{"script":"do not execute"}', VALID.replace("watch", "invented"), VALID]
    )
    monkeypatch.setattr(assisted, "request", stub)
    assert run(*args).exit_code == 1
    stub.assert_not_called()
    result = run(*args, *OPTIONS)
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["status"] == "inactive"
    assert stub.call_count == 3
    model, prompt, url, allow = stub.call_args.args
    assert model == "test" and url is None and not allow
    assert "private fixture" not in prompt and "script" not in prompt
    assert "no unobserved names" in prompt
    data = json.loads(run("inspect", "example").output)
    assert data["symbols"] == ["computed", "ref", "watch"]
    assert len(data["corrections"]) == 2
    check = run("test", "example", "--version", "1")
    assert check.exit_code == 0, check.output
    assert json.loads(check.output)["idempotence"]
    assert stub.call_count == 3


@pytest.mark.parametrize(
    ("response", "attempts"),
    [
        ("bad JSON", 3),
        ('{"operation":"human_review","symbols":[]}', 1),
        (ValueError("Model unavailable"), 1),
    ],
)
def test_stop_without_saving(groups, monkeypatch, response, attempts):
    args, run, _, _ = groups
    stub = Mock(side_effect=[response] * attempts)
    monkeypatch.setattr(assisted, "request", stub)
    result = run(*args, *OPTIONS)
    assert result.exit_code == 2, result.output
    assert json.loads(result.output)["status"] == "human_review"
    assert stub.call_count == attempts
    assert json.loads(run("list").output) == []


def test_evidence_and_unrelated_edits_block_model(groups, monkeypatch):
    args, run, _, after = groups
    stub = Mock()
    monkeypatch.setattr(assisted, "request", stub)
    missing = args.copy()
    missing[missing.index("19.0.0")] = "20.0.0"
    result = run(*missing, *OPTIONS)
    assert result.exit_code == 2 and "version-matched" in result.output
    (after / "test0.ts").write_text("unrelated();")
    assert run(*args, *OPTIONS).exit_code == 2
    stub.assert_not_called()


def test_supported_rule_bypasses_model(setup, monkeypatch):  # noqa: F811
    stub = Mock()
    monkeypatch.setattr(assisted, "request", stub)
    assert setup[-1](*seed(setup), *OPTIONS).exit_code == 0
    stub.assert_not_called()


def test_replay_failure_blocks_save(groups, monkeypatch):
    args, run, _, _ = groups
    monkeypatch.setattr(assisted, "request", Mock(return_value=VALID))
    monkeypatch.setattr(imports, "transform", Mock(return_value=[]))
    result = run(*args, *OPTIONS)
    assert result.exit_code == 2 and "replay" in result.output
    assert json.loads(run("list").output) == []
