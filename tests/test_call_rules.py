import json

import pytest
from click.testing import CliRunner

from automigrate.cli import main
from automigrate.rules.calls import derive, exercise, transform, validate


def sample(name, arg):
    return f"import {{ {name} }} from 'ui';\n{name}({arg});\n"


def test_multi_file_lifecycle(tmp_path):
    before, after, project = [tmp_path / name for name in ("before", "after", "project")]
    for root in (before, after, project):
        root.mkdir()
    for file, arg in (("a.ts", "user.id"), ("b.jsx", "read()")):
        (before / file).write_text(sample("old", arg))
        (after / file).write_text(sample("modern", arg))
        (project / file).write_text(sample("old", "fresh.item"))
    manifest = project / "node_modules/ui/package.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text('{"version":"1.0.0"}')

    def run(*args):
        return CliRunner().invoke(main, ["rules", "--db", str(tmp_path / "rules.db"), *args])

    args = [
        "infer",
        "--before",
        str(before),
        "--after",
        str(after),
        "--framework",
        "ui",
        "--from-version",
        "1.0.0",
        "--to-version",
        "2.0.0",
        "--id",
        "api",
    ]
    result = run(*args)
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["status"] == "inactive"
    assert json.loads(run(*args).output)["outcome"] == "duplicate"
    data = json.loads(run("inspect", "api").output)
    assert data["arguments"][0]["kind"] == "expression"
    assert data["occurrences"] == 2 and len(data["evidence"]) == 4
    assert 0 < data["confidence"] < 1
    version = ["api", "--version", "1"]
    preview = ["preview", *version, "--project", str(project)]
    assert run(*preview).exit_code and run("approve", *version).exit_code
    checks = run("test", *version)
    assert checks.exit_code == 0, checks.output
    assert json.loads(checks.output)["idempotence"]
    assert run("approve", *version).exit_code == 0
    result = json.loads(run(*preview).output)
    assert set(result["changes"]) == {"a.ts", "b.jsx"}
    assert "modern(fresh.item)" in result["changes"]["a.ts"]
    assert "old(fresh.item)" in (project / "a.ts").read_text()
    assert "preview-only" in run("apply", *version, "--project", str(project)).output
    (project / "a.ts").write_text(sample("old", "x") + "const modern = 1;")
    result = json.loads(run(*preview).output)
    assert result["blocked"] and result["review"] and not result["changes"]
    for file in after.iterdir():
        file.write_text(file.read_text().replace("modern", "other"))
    assert "Conflicting" in run(*args[:-1], "another").output
    assert json.loads(run(*args).output)["version"] == 2
    assert run("preview", "api", "--version", "2", "--project", str(project)).exit_code
    for file in before.iterdir():
        file.write_text(file.read_text().replace("old", "modern"))
    assert "Conflicting" in run(*args[:-1], "chain").output


def test_single_pair(tmp_path):
    a, b = tmp_path / "a.ts", tmp_path / "b.ts"
    a.write_text(sample("old", "user") + "old(store.item);")
    b.write_text(a.read_text().replace("old", "modern"))
    rule = derive(a, b, "ui", "1.0.0", "2.0.0", "api")
    assert exercise(rule, validate(rule))["held_out"]
    assert transform(rule, sample("old", "getId(x)"), "typescript") == sample("modern", "getId(x)")
    for text in (
        sample("old", "x") + "function f(old){old(4)}",
        sample("old", "x,y"),
        sample("old", "x") + "export {old};",
        sample("old", "...xs"),
        sample("old", "old(x)"),
    ):
        with pytest.raises(ValueError):
            transform(rule, text, "typescript")
    b.write_text(b.read_text() + "sideEffect();")
    with pytest.raises(ValueError):
        derive(a, b, "ui", "1.0.0", "2.0.0", "api")


def test_insufficient_evidence(tmp_path):
    a, b = tmp_path / "a.js", tmp_path / "b.js"
    a.write_text(sample("old", "x"))
    b.write_text(sample("modern", "x"))
    with pytest.raises(ValueError, match="distinct"):
        derive(a, b, "ui", "1.0.0", "2.0.0", "api")
