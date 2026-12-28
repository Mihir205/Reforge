import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from automigrate.agent.files import rollback_run
from automigrate.rules import coordinate
from automigrate.rules.registry import get_candidate, registry
from tests.test_import_rules import seed, setup  # noqa: F401


def test_coordinate_shared_barrel(setup):  # noqa: F811
    root, _, _, run = setup
    args = seed(setup)
    version = ["example", "--version", "1"]
    for command in [args, ["test", *version], ["approve", *version]]:
        result = run(*command)
        assert result.exit_code == 0, result.output
    app = root / "app"
    package = app / "node_modules/react"
    package.mkdir(parents=True)
    (package / "package.json").write_text('{"version":"19.0.0","types":"index.d.ts"}')
    (package / "index.d.ts").write_text("export declare function act(): number;")
    (app / "tsconfig.json").write_text(
        '{"compilerOptions":{"strict":true,"moduleResolution":"node"}}'
    )
    originals = {
        "barrel.ts": b"export { act as run } from 'react-dom/test-utils';\r\n",
        "direct.ts": b"\xef\xbb\xbfimport { act } from 'react-dom/test-utils';\r\nact();",
        "shared.ts": b"export { run } from './barrel';",
        "consumer.ts": b"import { run } from './shared'; const x: number = run();",
        "other.ts": b"import { run } from './barrel'; run();",
    }
    for name, data in originals.items():
        (app / name).write_bytes(data)
    command = ["coordinate", *version, "--project", str(app), "--output-dir", str(root / "reports")]

    def invoke(*args):
        result = run(*command, *args)
        assert result.exit_code == 0, result.output
        return json.loads(result.output)

    preview = invoke()
    assert preview["status"] == "preview"
    assert set(preview["changes"]) == {"barrel.ts", "direct.ts"}
    assert set(preview["changes"]["barrel.ts"]["affected"]) == {
        "barrel.ts",
        "shared.ts",
        "consumer.ts",
        "other.ts",
    }
    assert all((app / n).read_bytes() == s for n, s in originals.items())
    applied = invoke("--apply-plan", preview["plan"])
    assert applied["changed"] == 2
    for name, data in originals.items():
        assert (app / name).read_bytes() == data.replace(b"react-dom/test-utils", b"react")
    assert invoke()["status"] == "no_matches"
    assert rollback_run(app, Path(applied["run_dir"])) == 2
    assert all((app / n).read_bytes() == s for n, s in originals.items())
    with registry(root / "rules.db") as db:
        rule = get_candidate(db, "example")
    (package / "index.d.ts").write_text("export declare function act(): string;")
    with pytest.raises(ValueError, match="consumer.ts"):
        coordinate.compile_moves(app, rule)
    assert all((app / n).read_bytes() == s for n, s in originals.items())


def test_grouped_reexports_and_unsupported_dependencies(tmp_path):
    package = tmp_path / "node_modules/vue"
    package.mkdir(parents=True)
    (package / "package.json").write_text('{"name":"vue","version":"3.5.22"}')
    (package / "index.d.ts").write_text("export declare const ref: number, computed: number;")
    (tmp_path / "tsconfig.json").write_text('{"compilerOptions":{"moduleResolution":"node"}}')
    rule = SimpleNamespace(
        framework="vue",
        host="@vue/composition-api",
        destination="vue",
        symbols=["computed", "ref"],
        symbol="computed",
        target_version="3.5.22",
    )
    barrel = tmp_path / "shared.ts"
    source = "export { ref as value, computed } from '@vue/composition-api';"
    barrel.write_text(source)
    (tmp_path / "view.ts").write_text("import { value } from './shared'; export const x = value;")
    moves = coordinate.compile_moves(tmp_path, rule)
    assert moves["shared.ts"]["after"] == source.replace(rule.host, rule.destination)
    barrel.write_text("export * from '@vue/composition-api';")
    with pytest.raises(ValueError, match="review"):
        coordinate.compile_moves(tmp_path, rule)


def test_automatic_restore(tmp_path, monkeypatch):

    rule = SimpleNamespace(model_dump_json=lambda: "test")
    names = ["one.ts", "two.ts"]
    for n in names:
        (tmp_path / n).write_text("before")

    def compile_stub(root, rule, verify=False):
        if verify:
            assert all((root / n).read_text() == "after" for n in names)
            raise ValueError("failed verification")
        return {n: dict(before="before", after="after", kind="import") for n in names}

    monkeypatch.setattr(coordinate, "compile_moves", compile_stub)
    monkeypatch.setattr(
        coordinate, "build_graph", lambda *a, **kw: dict(files=names, edges=[], migration_units=[])
    )

    def execute(token=None):
        return coordinate.coordinate(tmp_path, rule, tmp_path / "reports", token)

    token = execute()["plan"]
    (tmp_path / "consumer.ts").write_text("updated")
    with pytest.raises(ValueError, match="Stale"):
        execute(token)
    token = execute()["plan"]
    with pytest.raises(ValueError, match="failed verification"):
        execute(token)
    assert all((tmp_path / n).read_text() == "before" for n in names)
