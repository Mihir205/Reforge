import json

import pytest
from click.testing import CliRunner

from automigrate.cli import main
from automigrate.rules import named_discovery as d
from tests.release.named_discovery import EXAMPLES, HERE


def setup_project(root, framework):
    move = d.MOVES[framework]
    for name, version in [(framework, move["source"]), (move["dependency"], move["version"])]:
        folder = root / "node_modules" / name
        folder.mkdir(parents=True)
        (folder / "package.json").write_text(json.dumps(dict(name=name, version=version)))
    (root / "private.js").write_text(EXAMPLES[framework])


@pytest.mark.parametrize("framework", EXAMPLES)
def test_saved_candidates(tmp_path, monkeypatch, framework):
    root = tmp_path / "app"
    setup_project(root, framework)

    def propose(model, prompt, *args, **kwargs):
        assert "private.js" not in prompt and "window.result" not in prompt
        facts = d.scope(framework)
        return json.dumps(
            dict(
                operation="move_named_values",
                symbols=facts["evidence"]["symbols"],
            )
        )

    monkeypatch.setattr(d.assisted, "request", propose)
    path = tmp_path / "candidate.json"
    args = [
        "rules",
        "discover-imports",
        "--pattern",
        "named",
        "--framework",
        framework,
        "--project",
        str(root),
    ]
    cli = CliRunner()
    result = cli.invoke(main, [*args, "--model", "local", "--save", str(path)])
    assert result.exit_code == 0, result.output
    report = json.loads(result.output)
    assert report["confidence"]["score"] == 2
    assert report["candidate"]["status"] == "inactive"
    monkeypatch.setattr(
        d.assisted, "request", lambda *a, **kw: pytest.fail("unexpected model call")
    )
    (root / "other.js").write_text("// another file\n" + EXAMPLES[framework])
    replay = json.loads(cli.invoke(main, [*args, "--candidate", str(path)]).output)
    assert replay["confidence"]["score"] == 3 and len(replay["previews"]) == 2
    assert (root / "private.js").read_text() == EXAMPLES[framework]
    saved = json.loads(path.read_bytes())
    saved["scope"]["target"] = "0.0.1"
    path.write_text(json.dumps(saved))
    assert not d.discover_named(framework, root, candidate=path)["previews"]


def test_reject_ambiguous(tmp_path, monkeypatch):
    setup_project(tmp_path, "vue")
    monkeypatch.setattr(
        d.assisted, "request", lambda *a, **kw: pytest.fail("unexpected model call")
    )
    path = tmp_path / "private.js"
    path.write_text("import {defineComponent, set} from '@vue/composition-api';")
    assert "private.js" in d.discover_named("vue", tmp_path, model="local")["review"]
    path.write_text(EXAMPLES["vue"])
    for override in [
        dict(operation="human_review"),
        dict(symbols=["set"]),
        dict(destination="other"),
        dict(guard="default_react_present"),
    ]:
        proposal = (
            dict(
                operation="move_named_values",
                symbols=["nextTick"],
            )
            | override
        )
        monkeypatch.setattr(d.assisted, "request", lambda *a, **kw: json.dumps(proposal))
        result = d.discover_named("vue", tmp_path, model="local")
        assert not result["previews"] and "private.js" in result["review"]


def test_release_report():
    data = json.loads((HERE / "named-discovery.json").read_bytes())
    pins = json.loads((HERE / "discovery-pins.json").read_bytes())
    assert set(data["controlled"]["passed"]) == {f + ".js" for f in EXAMPLES}
    assert set(data["candidates"]) == set(EXAMPLES)
    assert len({p["repo"] for p in pins}) == len(pins)
    assert any(p["split"] == "unseen" and p["recovered"] for p in data["projects"])
    for pin, row in zip(pins, data["projects"], strict=True):
        assert pin.items() <= row.items()
        assert not set(row["recovered"]).intersection(row["review"])
        if row["recovered"]:
            assert row["confidence"]["requires_review"]
            assert row["confidence"]["matching_files"] == len(row["recovered"])
            assert row["confidence"]["score"] in (2, 3)
        else:
            assert row["confidence"] is None
        assert (
            len(row["recovered"]) + len(row["review"]) + row["unchanged_or_baseline"]
            == row["matched"]
        )
    for framework, item in data["candidates"].items():
        assert item["scope"] == d.scope(framework) and item["status"] == "inactive"
        d.validate(framework, d.Rule.model_validate(item["rule"]))
