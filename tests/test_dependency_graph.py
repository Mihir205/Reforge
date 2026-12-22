import json
import sqlite3

from click.testing import CliRunner
import networkx as nx
import pytest

from automigrate.analysis import graph
from automigrate.cli import main


@pytest.fixture
def workspace(tmp_path):
    files = {
        "tsconfig.json": '{"compilerOptions":{"baseUrl":".","paths":{"@lib":["lib/index.ts"]}}}',
        "lib/index.ts": "export {Store, read} from './store';",
        "lib/store.ts": "export class Store {} export function read(){return 1}",
        "child.ts": """import {Component} from '@angular/core';
@Component({selector:'app-child',template:'<b>Child</b>'}) export class Child {}""",
        "page.ts": """import {Component, inject} from '@angular/core';
import {Store, read} from '@lib';
import {Child} from './child';
@Component({selector:'app-page', imports:[Child], templateUrl:'./page.html'})
export class Page extends Store {
  store = inject(Store);
  run() { return read(); }
}""",
        "page.html": """<app-child></app-child>
<p *ngIf="ok; else fallback">Ready</p>
<b *ngIf="ready; else fallback">Ok</b>
<ng-template #fallback>Waiting</ng-template>""",
        "module.ts": """import {NgModule} from '@angular/core';
import {Page} from './page';
@NgModule({declarations:[Page]}) export class AppModule {}""",
        "routes.ts": "export const routes = [{loadComponent: () => import('./page').then(m => m.Page)}]",
        "a.ts": "import './b';",
        "b.ts": "import './a';",
        "broken.ts": "import {missing} from './child'; import './absent';",
    }
    for name, source in files.items():
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(source, encoding="utf-8")
    return tmp_path


def test_resolution(workspace):
    data = graph.build_graph(workspace)
    edges = {(e["source"], e["kind"], e["target"]) for e in data["edges"]}
    assert {
        ("page.ts", "IMPORTS", "lib/index.ts"),
        ("lib/index.ts", "EXPORTS", "lib/store.ts"),
        ("page.ts", "CALLS", "lib/store.ts"),
        ("page.ts", "EXTENDS", "lib/store.ts"),
        ("page.ts", "INJECTS", "lib/store.ts"),
        ("module.ts", "DECLARES", "page.ts"),
        ("page.ts", "USES_TEMPLATE", "page.html"),
        ("page.html", "RENDERS", "child.ts"),
        ("routes.ts", "ROUTES_TO", "page.ts"),
    } <= edges
    assert data["cycles"] == [["a.ts", "b.ts"]]
    assert graph.impact(data, "a.ts")["migration_units"] == [["a.ts", "b.ts"]]
    assert {item["reference"] for item in data["unresolved"]} >= {"missing", "'./absent'"}
    refs = graph.dependencies(data, symbol="fallback", reverse=True)
    assert [r["line"] for r in refs] == [2, 3]
    assert all(r["inferred"] for r in refs)
    assert graph.impact(data, "page.html")["affected"] == [
        "module.ts", "page.html", "page.ts", "routes.ts"]
    assert graph.dependencies(data, file="lib/store.ts", symbol="read", reverse=True)
    assert graph.dependencies(data, symbol="Page")
    assert data["migration_units"].index(["page.html"]) < data["migration_units"].index(["page.ts"])


def test_cli_exports_and_refresh(workspace, monkeypatch):
    runner = CliRunner()

    def invoke(command, *args):
        result = runner.invoke(main, [command, str(workspace), *args])
        assert result.exit_code == 0, result.exception
        return result.output

    data = json.loads(invoke("graph"))
    exported = nx.parse_graphml(invoke("graph", "--format", "graphml"))
    assert exported.number_of_edges() == len(data["edges"])
    assert "flowchart LR" in invoke("graph", "--format", "mermaid")
    assert "module.ts" in json.loads(invoke("impact", "--file", "page.html"))["affected"]
    assert json.loads(invoke("dependencies", "--symbol", "Page", "--reverse"))
    assert runner.invoke(main, ["impact", str(workspace), "--file", "unknown"]).exit_code == 2
    with sqlite3.connect(workspace / ".reforge/index.sqlite3") as db:
        assert json.loads(db.execute("SELECT snapshot FROM graph").fetchone()[0]) == data

    changes = []
    resolve = graph._resolve

    def capture(root, files, configs, changed, compiler):
        changes.append(changed)
        return resolve(root, files, configs, changed, compiler)

    monkeypatch.setattr(graph, "_resolve", capture)
    (workspace / "lib/store.ts").write_text("export class Store {}")
    updated = graph.build_graph(workspace)
    assert "page.ts" in changes[-1] and "a.ts" not in changes[-1]
    assert any(item["reference"] == "read" for item in updated["unresolved"])
    with sqlite3.connect(workspace / ".reforge/index.sqlite3") as db:
        db.execute("DELETE FROM graph")
        db.execute("DELETE FROM resolutions")
        db.execute("DELETE FROM files")
    assert graph.build_graph(workspace) == updated
