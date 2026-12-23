import json

import pytest
from click.testing import CliRunner

from automigrate.cli import main
from automigrate.rules import signal
from automigrate.rules.learn import DEFAULTS, learn
from automigrate.rules.registry import check_conflicts, get_candidate, registry, transition


def training(tmp_path):
    before, after = tmp_path / "before", tmp_path / "after"
    before.mkdir()
    after.mkdir()
    for name in ("heading", "text"):
        sample = signal.sample(name, "p", name)
        (before / (name + ".ts")).write_text(sample["script"])
        (before / sample["template"]).write_text(sample["html"])
        (after / (name + ".ts")).write_text(
            sample["script"]
            .replace("Component, Input", "Component, input")
            .replace("@Input() ", "readonly ")
            .replace("'Apricot';", "input('Apricot');")
        )
        (after / sample["template"]).write_text(sample["html"].replace(name, name + "()"))
    return before, after


def test_signal_examples_scope_and_conflicts(tmp_path):
    before, after = training(tmp_path)
    db = tmp_path / "rules.db"
    args = [
        "rules",
        "--db",
        str(db),
        "learn",
        "--migration",
        "signal_inputs",
        "--before",
        str(before),
        "--after",
        str(after),
    ]
    result = CliRunner().invoke(main, args)
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["status"] == "inactive"
    with registry(db) as conn:
        rule = get_candidate(conn, "angular_signal_input")
        assert rule.host == "p" and len(rule.evidence) == 9
        transition(conn, rule, "active", {})
        check_conflicts(conn, learn("conditional", DEFAULTS, rule.evidence))
        with pytest.raises(ValueError, match="Conflicts"):
            check_conflicts(conn, rule.model_copy(update={"id": "overlap", "host": "*"}))
    assert json.loads(CliRunner().invoke(main, args).output)["outcome"] == "duplicate"


@pytest.mark.parametrize("filename", ["heading.ts", "heading.html"])
def test_unrelated_edit_rejected(tmp_path, filename):
    before, after = training(tmp_path)
    path = after / filename
    path.write_text(path.read_text().replace("Apricot", "Changed").replace("heading()", "text()"))
    with pytest.raises(ValueError, match="matching TypeScript"):
        signal.learn("test", before, after)


def test_shared_template_excluded(tmp_path):
    before, after = training(tmp_path)
    rule = signal.learn("test", before, after)
    graph = {
        "edges": [
            dict(kind="USES_TEMPLATE", source=f"src/{name}.ts", target="src/shared.html")
            for name in ("left", "right")
        ]
    }
    assert not signal.matches(tmp_path, graph, rule)


@pytest.mark.parametrize("failure", ["partial", "unrelated", "tests"])
def test_group_failure_leaves_originals(tmp_path, monkeypatch, failure):
    from automigrate.adapters.angular import standalone

    before, after = training(tmp_path)
    rule = signal.learn("test", before, after)
    root = tmp_path / "project"
    src = root / "src"
    src.mkdir(parents=True)
    for name in ("heading.ts", "heading.html"):
        (src / name).write_bytes((before / name).read_bytes())
    originals = standalone.sources(root)
    graph = dict(
        files=list(originals),
        diagnostics=[],
        unresolved=[],
        migration_units=[["src/heading.html"], ["src/heading.ts"]],
        edges=[dict(kind="USES_TEMPLATE", source="src/heading.ts", target="src/heading.html")],
    )
    monkeypatch.setattr(standalone, "check_workspace", lambda root: None)
    monkeypatch.setattr(standalone, "build_graph", lambda stage: graph)

    def migrate(stage, cli):
        (stage / "src/heading.ts").write_bytes((after / "heading.ts").read_bytes())
        if failure != "partial":
            (stage / "src/heading.html").write_bytes((after / "heading.html").read_bytes())
        if failure == "unrelated":
            (stage / "src/extra.ts").write_text("unexpected")

    def verify(stage, args):
        if args[-1] == "test":
            raise ValueError("test failure")

    monkeypatch.setattr(signal, "schematic", migrate)
    monkeypatch.setattr(signal, "command", verify)
    error = "test failure" if failure == "tests" else "approved file pairs"
    with pytest.raises(ValueError, match=error):
        standalone.run(root, tmp_path / "runs", False, rule.migration, rule)
    assert standalone.sources(root) == originals
