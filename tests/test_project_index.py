import json
import shutil
from pathlib import Path

from click.testing import CliRunner

from automigrate.analysis.index import build_index, load_index
from automigrate.cli import main

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def test_real_projects(tmp_path):
    for name in ["angular-baseline", "angular-catalog"]:
        shutil.copytree(FIXTURES / name, tmp_path / name,
                        ignore=shutil.ignore_patterns("node_modules", "dist"))
    result = CliRunner().invoke(main, ["inspect", str(tmp_path), "-j"])
    assert result.exit_code == 0, result.exception
    index = json.loads(result.output)
    assert not (tmp_path / ".reforge").exists()
    app = index["applications"][0]
    assert app["frameworks"]["angular"]["locked"] == "20.3.0"
    assert len(index["files"]["angular-baseline/app.ts"]["components"]) == 3
    catalog = index["files"]["angular-catalog/src/catalog/catalog.ts"]
    assert catalog["components"][0]["template_path"] == "angular-catalog/src/catalog/views/products.html"
    assert catalog["components"][0]["selector"] == "catalog-root"
    assert not index["diagnostics"]


def test_workspace_and_incremental_index(tmp_path):
    (tmp_path / "package.json").write_text('{"workspaces":["apps/*"]}')
    (tmp_path / "angular.json").write_text(json.dumps({"projects": {"demo": {
        "root": "apps/demo", "sourceRoot": "apps/demo/src",
        "architect": {"build": {"options": {"browser": "apps/demo/src/main.ts"}}}
    }}}))
    package = tmp_path / "apps/demo"
    src = package / "src"
    src.mkdir(parents=True)
    (package / "package.json").write_text('{"dependencies":{"@angular/core":"^20"}}')
    installed = tmp_path / "node_modules/@angular/core"
    installed.mkdir(parents=True)
    (installed / "package.json").write_text('{"version":"20.3.0"}')
    (installed / "ignored.ts").write_text("export class Ignore {}")
    (tmp_path / "package-lock.json").write_text(json.dumps({"packages": {
        "node_modules/@angular/core": {"version": "20.2.0"}}}))
    (src / "main.ts").write_text(
        "import {Component as C, NgModule} from '@angular/core';\n"
        "@C({templateUrl:'./hello.html'}) export class External {}\n"
        "@C({template:'<b *ngIf=\"ok\">Yes</b>'}) export class Inline {}\n"
        "@NgModule({}) export class DemoModule {}"
    )
    template = src / "hello.html"
    template.write_text("<p>Hello</p>")
    other = tmp_path / "apps/web"
    other.mkdir()
    (other / "package.json").write_text('{"dependencies":{"react":"^19"}}')
    (other / "app.tsx").write_text("export const App = () => <div/>")
    (other / "helper.js").write_text("export function helper() {}")
    (other / "view.jsx").write_text("export function View(){return <b/>}")
    result = CliRunner().invoke(main, ["index", str(tmp_path), "--json-output"])
    assert result.exit_code == 0, result.exception
    first = load_index(tmp_path)
    assert first.model_dump() == json.loads(result.output)
    assert first.reused == 0 and len(first.files) == 5
    demo = next(a for a in first.applications if a.get("frameworks", {}).get("angular"))
    assert demo["frameworks"]["angular"] == {
        "declared": "^20", "installed": "20.3.0", "locked": "20.2.0"}
    assert any(a.get("entry") == "apps/demo/src/main.ts" for a in first.applications)
    facts = first.files["apps/demo/src/main.ts"]
    assert facts.imports[0]["module"] == "@angular/core"
    assert facts.exports == ["External", "Inline", "DemoModule"]
    assert facts.symbols[2]["kind"] == "module"
    assert facts.components[0]["line"] == 2
    assert facts.components[1]["inline"]["directives"][0]["name"] == "ngIf"
    assert first.files["apps/web/app.tsx"].symbols[0]["kind"] == "function"
    assert build_index(tmp_path, persist=True).reused == 5
    template.unlink()
    (other / "helper.js").write_text("function (")
    updated = build_index(tmp_path, persist=True)
    assert updated.reused == 3
    assert "apps/demo/src/hello.html" not in updated.files
    assert updated.files["apps/web/helper.js"].diagnostics
    assert "unresolved template" in updated.diagnostics[0]
    assert updated == load_index(tmp_path)
