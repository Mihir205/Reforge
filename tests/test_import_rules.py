import json

import pytest
from click.testing import CliRunner

from automigrate.cli import main
from automigrate.knowledge.store import database, ingest


@pytest.fixture
def setup(tmp_path):
    before, after = tmp_path / "before", tmp_path / "after"
    before.mkdir()
    after.mkdir()

    def run(*args):
        return CliRunner().invoke(main, ["rules", "--db", str(tmp_path / "rules.db"), *args])

    return tmp_path, before, after, run


def seed(setup, framework="react", source="react-dom/test-utils", symbol="act", target="19.0.0"):
    root, before, after, run = setup
    for i, alias in enumerate(("", " as action")):
        text = f"import {{ {symbol}{alias} }} from '{source}';\n"
        (before / f"test{i}.ts").write_text(text)
        (after / f"test{i}.ts").write_text(text.replace(source, framework))
    with database(root / "docs.db") as docs:
        for kind in ("guide", "codemod"):
            ingest(
                docs,
                f"{kind} fixture {symbol} {source} {framework}",
                kind=kind,
                framework=framework,
                origin=f"test/{kind}",
                migration="move_import",
                source_range="==18.0.0",
                target_range="==19.0.0",
            )
    return [
        "derive",
        "--id",
        "example",
        "--framework",
        framework,
        "--from-version",
        "18.0.0",
        "--to-version",
        target,
        "--before",
        str(before),
        "--after",
        str(after),
        "--docs-db",
        str(root / "docs.db"),
    ]


def test_lifecycle(setup):
    root, before, after, run = setup
    args = seed(setup)
    result = run(*args)
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["status"] == "inactive"
    assert json.loads(run(*args).output)["outcome"] == "duplicate"
    version = ["example", "--version", "1"]
    preview = ["preview", *version, "--project", str(before)]
    assert run(*preview).exit_code
    assert run("approve", *version).exit_code
    checks = run("test", *version)
    assert checks.exit_code == 0, checks.output
    assert json.loads(checks.output)["idempotence"]
    assert run("approve", *version).exit_code == 0
    manifest = before / "node_modules/react/package.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text('{"version":"18.0.0"}')
    result = run(*preview)
    assert result.exit_code == 0, result.output
    assert set(json.loads(result.output)["changes"]) == {"test0.ts", "test1.ts"}
    assert "react-dom/test-utils" in (before / "test0.ts").read_text()
    blocked = run("apply", *version, "--project", str(before))
    assert blocked.exit_code and "preview-only" in blocked.output
    manifest.write_text('{"version":"19.0.0"}')
    assert run(*preview).exit_code
    assert run("disable", *version).exit_code == 0
    manifest.write_text('{"version":"18.0.0"}')
    assert run(*preview).exit_code


def test_version_and_unrelated_edits(setup):
    root, before, after, run = setup
    args = seed(setup, target="20.0.0")
    assert "version-matched" in run(*args).output
    (after / "test0.ts").write_text("import { act } from 'react';\nother();")
    assert "unrelated" in run(*args).output


def test_second_framework(setup):
    *_, run = setup
    args = seed(setup, "vue", "@vue/composition-api", "ref")
    result = run(*args)
    assert result.exit_code == 0, result.output
    data = json.loads(run("inspect", "example").output)
    assert data["symbol"] == "ref" and data["destination"] == "vue"
    assert {e["kind"] for e in data["evidence"]} == {"guide", "codemod", "before", "after"}


def test_group_evidence_and_preview(setup):
    root, before, after, run = setup
    host = "@vue/composition-api"
    args = seed(setup, "vue", host, "ref")
    for i, local in enumerate(("value", "otherValue")):
        source = f"import {{ref as {local}, computed}} from '{host}';"
        (before / f"test{i}.ts").write_text(source)
        (after / f"test{i}.ts").write_text(source.replace(host, "vue"))
    assert "version-matched" in run(*args).output
    with database(root / "docs.db") as docs:
        for kind in ("guide", "codemod"):
            ingest(
                docs,
                f"{kind} fixture ref computed {host} vue",
                kind=kind,
                framework="vue",
                origin=f"test/group-{kind}",
                migration="move_import",
                source_range="==18.0.0",
                target_range="==19.0.0",
            )
    result = run(*args)
    assert result.exit_code == 0, result.output
    assert json.loads(run("inspect", "example").output)["symbols"] == ["computed", "ref"]
    version = ["example", "--version", "1"]
    for command in ("test", "approve"):
        result = run(command, *version)
        assert result.exit_code == 0, result.output
    manifest = before / "node_modules/vue/package.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text('{"version":"18.0.0"}')
    blocked = before / "unknown.ts"
    blocked.write_text(f"import {{ref, unknown}} from '{host}';")
    result = run("preview", *version, "--project", str(before))
    assert result.exit_code == 0, result.output
    preview = json.loads(result.output)
    assert set(preview["changes"]) == {"test0.ts", "test1.ts"}
    assert preview["review"] == ["unknown.ts"]


def test_partial_group_and_guards():
    from automigrate.rules.imports import analyze, infer
    from automigrate.rules.schema import Example

    pairs = [
        Example(
            before=f"import {{ go as {local}, stay }} from 'old';",
            after=f"import {{ stay }} from 'old';\nimport {{ go as {local} }} from 'new';",
        )
        for local in ("one", "two")
    ]
    edit = infer(pairs)
    assert edit["retained"] == ["stay"]
    source = "import {type Data, go as run, stay} from 'old';\r\nrun();"
    expected = (
        "import { type Data, stay } from 'old';\r\nimport { go as run } from 'new';\r\nrun();"
    )
    blocked = [
        "import {go, unknown} from 'old';",
        "import {go, /* note */ stay} from 'old';",
        "import {go, stay as go} from 'old';",
        "import {go, stay} from 'old'; const go=1;",
        "import {go, stay} from 'old'; import {x} from 'new';",
        "import {go, stay} from 'old'; import {x} from 'old';",
        "import type {go, stay} from 'old';",
        "import def, {go, stay} from 'old';",
    ]
    assert analyze(rule=edit, samples=[source, expected, *blocked]) == [
        expected,
        expected,
        *blocked,
    ]
    assert analyze(rule=dict(host="old", symbol="go", destination="new"), samples=[source]) == [
        source
    ]
