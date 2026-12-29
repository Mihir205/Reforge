import json

from click.testing import CliRunner

from automigrate.cli import main
from automigrate.rules.import_plan import inspect_files


def test_verified_shapes():
    cases = [
        "import P from 'preact-compat'; P.createElement('p');",
        "import P, {Component as C} from 'preact-compat'; P.createElement(C);",
        "import * as P from 'preact-compat'; P.isValidElement(x);",
        "const {createElement: h} = require('preact-compat'); h('i')",
        "const p = require('preact-compat'); p.isValidElement(item)",
        "const {Component: C} = await import('preact-compat')",
        "const C = (await import('preact-compat')).Component",
        "exports.unmount = require('preact-compat').unmountComponentAtNode",
    ]
    files = {f"file{i}.js": s for i, s in enumerate(cases)}
    results = inspect_files("preact", files)
    for name, source in files.items():
        assert results[name].get("output") == source.replace("preact-compat", "preact/compat"), (
            results[name]
        )


def test_guards():
    samples = [
        "function f(require){const {Component}=require('preact-compat')}",
        "import {Component} from 'preact-compat'; const Component=1;",
        "const {Component,...rest}=require('preact-compat')",
        "const {Component=other}=require('preact-compat')",
        "const x=require('preact-compat'); use(x)",
        "const x=require('preact-compat'); x[key]()",
        "import * as p from 'preact-compat'; p.createElement=other;",
        "require('preact-compat').DOM",
        "delete require('preact-compat').Component",
        "require('preact-compat').Component = other",
        "import('preact-compat').then(use)",
        "import {Component} from 'preact-compat';import 'preact/compat';",
        "import {Component} from 'preact-compat';import 'preact-compat';",
        "import {createElement} from 'preact-compat'; const a=x.nodeName;",
        "import {Component} from 'preact-compat'; const = ;",
    ]
    results = inspect_files("preact", {f"a{i}.ts": s for i, s in enumerate(samples)})
    for name, row in results.items():
        assert "reason" in row, (name, row)
    assert inspect_files("react", {"a.ts": "// require('react-dom/test-utils')"}) == {"a.ts": {}}


def test_vue_type_only_and_default_merge():
    prefix = "import Vue from 'vue';\nimport { ref, Ref as R } from '@vue/composition-api';\n"
    body = "const r: R<number> = ref(2); Vue.nextTick(()=>r.value++);"
    result = inspect_files(
        "vue",
        {
            "ok.ts": prefix + body,
            "plugin.ts": prefix + "Vue.use(plugin)",
            "collision.ts": prefix + "let nextTick;" + body,
            "value.ts": prefix + "Vue.nextTick(()=>R());",
        },
    )
    assert result["ok.ts"][
        "output"
    ] == "\nimport { nextTick, ref, type Ref as R } from 'vue';\n" + body.replace(
        "Vue.nextTick", "nextTick"
    )
    assert all("reason" in result[name] for name in ("collision.ts", "plugin.ts", "value.ts"))


def test_cli_does_not_write(tmp_path):
    for package in ("react", "react-dom"):
        folder = tmp_path / "node_modules" / package
        folder.mkdir(parents=True)
        (folder / "package.json").write_text(json.dumps(dict(name=package, version="18.3.1")))
    sample = tmp_path / "sample.ts"
    source = "import * as utils from 'react-dom/test-utils'; utils.act(fn);"
    sample.write_text(source)
    args = ["rules", "preview-imports", "--framework", "react", "--project", str(tmp_path)]
    result = CliRunner().invoke(main, args)
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["changes"]["sample.ts"]["kind"] == "namespace"
    assert sample.read_text() == source
    (folder / "package.json").write_text('{"name":"react-dom","version":"19.0.0"}')
    assert CliRunner().invoke(main, args).exit_code == 1


def test_upstream_evidence():
    from tests.release.import_forms import EXAMPLES, HERE

    report = json.loads((HERE / "import-forms.json").read_text(encoding="utf8"))
    assert set(report["controlled"]["passed"]) == set(EXAMPLES)
    projects = report["projects"]
    assert sum(row["matched"] for row in projects.values()) == 19
    assert sum(row["changed"] for row in projects.values()) == 13
    for row in projects.values():
        assert row["changed"] == sum("kind" in x for x in row["files"].values())
        assert all(bool(x.get("symbols")) != bool(x.get("reason")) for x in row["files"].values())
