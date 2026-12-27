import json

from click.testing import CliRunner

from automigrate.analysis.compare import compare
from automigrate.cli import main


def test_call_pattern_and_location(tmp_path):
    a, b = tmp_path / "before.tsx", tmp_path / "after.tsx"
    a.write_text("old(user.name);\nold(find(3));")
    b.write_text("next(user.name);\nnext(find(3));")
    result = CliRunner().invoke(main, ["compare", str(a), str(b)])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    (pattern,) = data["patterns"]
    assert (pattern["before"], pattern["after"]) == ("old", "next")
    assert [o["arguments"]["before"][0]["text"] for o in pattern["occurrences"]] == [
        "user.name",
        "find(3)",
    ]
    assert data["changes"][0]["edits"][1]["after"]["line"] == 2
    assert compare(a, b) == data


def test_python_and_invalid_input(tmp_path):
    a, b = tmp_path / "a.py", tmp_path / "b.py"
    a.write_text("print(1)\n")
    b.write_text("# comment\nprint( 1 )\n")
    assert compare(a, b)["changes"] == []
    b.write_text("print(1)\nprint(2)\n")
    assert compare(a, b)["changes"][0]["edits"][0]["operation"] == "add"
    assert compare(b, a)["changes"][0]["edits"][0]["operation"] == "delete"
    b.write_text("print(")
    assert compare(a, b)["review"]
    a.write_text("one()\ntwo()\n")
    b.write_text("three()\nfour()\n")
    result = compare(a, b)
    assert result["review"] and not result["patterns"]


def test_directory_impact_and_diagnostics(tmp_path):
    a, b = tmp_path / "before", tmp_path / "after"
    for directory, value in [(a, 1), (b, 2)]:
        directory.mkdir()
        (directory / "lib.ts").write_text(f"export function count(){{return {value}}}")
        (directory / "main.ts").write_text(
            "import {count} from './lib'; count(); import './absent';"
        )
    (a / "removed.py").write_text("value=1")
    (b / "added.py").write_text("value=2")
    result = compare(a, b)
    changes = {item["file"]: item for item in result["changes"]}
    assert changes["lib.ts"]["affected"] == ["lib.ts", "main.ts"]
    assert changes["lib.ts"]["edits"][0]["operation"] == "edit"
    assert changes["added.py"]["edits"][0]["operation"] == "add"
    assert changes["removed.py"]["edits"][0]["operation"] == "delete"
    assert any("absent" in r.get("reference", "") for r in result["review"])
    assert not list(tmp_path.rglob(".reforge"))
    assert result == compare(a, b)


def test_vue_embedded_script(tmp_path):
    a, b = tmp_path / "a.vue", tmp_path / "b.vue"
    source = '<template><div/></template>\n<script setup lang="ts">\nold(user);\n</script>'
    a.write_text(source)
    b.write_text(source.replace("old", "next"))
    (edit,) = compare(a, b)["changes"][0]["edits"]
    assert edit["operation"] == "rename"
    assert edit["before"]["line"] == 3
    assert edit["arguments"]["after"][0]["text"] == "user"


def test_template_change_reaches_angular_owner(tmp_path):
    before, after = tmp_path / "a", tmp_path / "b"
    for root, condition in [(before, "ready"), (after, "loaded")]:
        root.mkdir()
        (root / "card.ts").write_text(
            "import {Component} from '@angular/core';\n"
            "@Component({templateUrl: './card.html'}) export class Card {}"
        )
        (root / "card.html").write_text(f'<p *ngIf="{condition}">Ready</p>')
    (change,) = compare(before, after)["changes"]
    assert change["affected"] == ["card.html", "card.ts"]
