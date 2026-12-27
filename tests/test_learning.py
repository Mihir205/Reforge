import json

import httpx
import pytest
from click.testing import CliRunner

from automigrate.rules.cli import rules
from automigrate.rules.learning import refresh
from automigrate.rules.registry import registry


def test_feedback_and_retirement(tmp_path, monkeypatch):
    runner = CliRunner()
    path = tmp_path / "rules.db"

    def run(*args, ok=True):
        result = runner.invoke(rules, ["--db", str(path), *args])
        assert (result.exit_code == 0) == ok, result.output
        return json.loads(result.output) if ok else result.output

    before, after = tmp_path / "before.js", tmp_path / "after.js"
    source = "import {oldApi} from 'preact'; oldApi(1); oldApi(2);"
    before.write_text(source)
    after.write_text(source.replace("oldApi", "firstApi"))
    paths = ["--before", str(before), "--after", str(after)]
    run(
        "infer",
        "--framework",
        "preact",
        "--from-version",
        "8.5.3",
        "--to-version",
        "10.26.4",
        "--id",
        "rename",
        *paths,
    )

    def latest(request):
        return httpx.Response(200, json=dict(name="preact", version="11.0.0"))

    def observe():
        with registry(path) as db, httpx.Client(transport=httpx.MockTransport(latest)) as client:
            return refresh(db, client, ["preact"])["preact"]

    assert observe()["changed"]
    assert not observe()["changed"]
    assert observe()["review"][0]["id"] == "rename"
    version = ["rename", "--version", "1"]
    run("retire", *version, "--reason", "stale")
    assert not observe()["review"]
    for command in ("test", "disable", "approve", "promote"):
        run(command, *version, ok=False)
    after.write_text(source.replace("oldApi", "secondApi"))
    correction = [
        "correct",
        *version,
        *paths,
        "--reviewer",
        "maintainer",
        "--reason",
        "updated API",
    ]
    assert run(*correction) == dict(id="rename", version=2, status="inactive")
    assert "latest" in run(*correction, ok=False)
    assert observe()["review"][0]["version"] == 2
    events = run("history", "rename")
    assert [e["event"] for e in events] == ["retired", "corrected"]
    assert events[1]["details"]["base_digest"] == events[0]["digest"]

    def failed_check(db, rule):
        raise ValueError("private source")

    monkeypatch.setattr("automigrate.rules.validation.exercise", failed_check)
    run("test", "rename", "--version", "2", ok=False)
    failure = run("history", "rename")[-1]
    assert failure["event"] == "test_failed"
    assert failure["details"] == {"error": "ValueError"}


def test_preact_discovery(tmp_path):
    from automigrate.adapters.discovery import discover

    (tmp_path / "package.json").write_text('{"dependencies":{"preact":"8.5.3"}}')
    (project,) = discover(tmp_path)
    assert project["status"] == "detected"
    assert project["matches"][0]["framework"] == "preact"


def test_invalid_release(tmp_path):
    def invalid(request):
        return httpx.Response(200, json=dict(name="other", version="20.0.0"))

    with (
        registry(tmp_path / "db") as db,
        httpx.Client(transport=httpx.MockTransport(invalid)) as client,
    ):
        with pytest.raises(ValueError, match="metadata"):
            refresh(db, client, ["angular"])
