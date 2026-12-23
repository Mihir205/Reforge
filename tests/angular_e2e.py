"""Opt-in release checks. Run python -m pytest tests/angular_e2e.py -v."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner

from automigrate.cli import main

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
BASE = FIXTURES / "angular-baseline"


def cli(*args):
    result = CliRunner().invoke(main, [str(arg) for arg in args])
    assert result.exit_code == 0, (result.output, result.exception)
    return result.output


def run(project, command="migrate", *options):
    output = project.parent / "run history"
    existing = set(output.glob("run_*"))
    cli(command, project, "--output-dir", output, *options)
    directory, = set(output.glob("run_*")) - existing
    report = json.loads((directory / "report.json").read_text(encoding="utf-8"))
    assert report["run_id"] == directory.name
    assert report["framework"] == "angular"
    assert (directory / "report.md").is_file()
    return directory, report


@pytest.fixture
def project(tmp_path, request, monkeypatch):
    # Both applications use the same locked compiler and npm scripts.
    root = tmp_path / "Angular workspace"
    shutil.copytree(FIXTURES / request.param, root,
                    ignore=shutil.ignore_patterns("node_modules", "dist", ".angular"))
    for name in ("package.json", "package-lock.json"):
        shutil.copy2(BASE / name, root / name)
    monkeypatch.setenv("REFORGE_ANGULAR_ROOT", str(root))
    monkeypatch.setattr("automigrate.agent.graph.AUTO_APPROVE_THRESHOLD", 90)
    npm = shutil.which("npm")
    assert npm, "Install Node and npm to run Angular release checks"
    subprocess.run([npm, "ci", "--ignore-scripts", "--no-audit", "--no-fund"],
                   cwd=root, check=True, timeout=180)
    subprocess.run([npm, "test"], cwd=root, check=True, timeout=120)
    return root


@pytest.mark.parametrize("project", ["angular-baseline"], indirect=True)
def test_mixed_project(project):
    source = project / "automatic.html"
    shared = project / "before.html"
    originals = {path: path.read_bytes() for path in project.glob("*.html")}
    scan = json.loads(cli("scan", project, "--json-output"))
    assert scan["framework"] == "angular"
    assert scan["ambiguous_count"] and scan["deterministic_count"]
    _, plan = run(project, "dry-run")
    assert plan["dry_run"] and plan["summary"]["total_files"] == 2
    assert plan["summary"]["auto_approved"] == 0
    assert all(path.read_bytes() == data for path, data in originals.items())

    directory, report = run(project)
    assert report["summary"]["auto_approved"] == report["summary"]["flagged_for_review"] == 1
    assert "Auto-approved: 1" in cli("report", directory)
    records = {item["file"]: item for item in report["files"]}
    migrated = records[source.name]
    assert migrated["validation"]["tests"] == "pass"
    assert "# pass 2" in migrated["attempts"][0]["tests"]["logs"]
    assert "@for" in source.read_text()
    assert shared.read_bytes() == originals[shared]
    assert "pending" in (directory / "review/REVIEW_before.html.md").read_text(encoding="utf-8")
    snapshot = source.read_bytes()
    _, repeat = run(project)
    assert repeat["summary"]["total_files"] == 1
    assert repeat["files"][0]["file"] == shared.name
    assert source.read_bytes() == snapshot
    cli("rollback", project, "--run-dir", directory)
    assert all(path.read_bytes() == data for path, data in originals.items())


@pytest.mark.parametrize("project", ["angular-catalog"], indirect=True)
def test_nested_project_and_failures(project):
    source = project / "src/catalog/views/products.html"
    original = source.read_bytes()
    directory, report = run(project)
    record, = report["files"]
    assert Path(record["file"]) == source.relative_to(project)
    assert record["validation"]["type_check"] == "pass"
    assert "# pass 1" in record["attempts"][0]["tests"]["logs"]
    assert "@for" in source.read_text()
    assert json.loads(cli("scan", project, "-j"))["total_patterns_found"] == 0
    cli("rollback", project, "--run-dir", directory)
    assert source.read_bytes() == original

    # Strict template type checking runs during ngc, after TypeScript passes.
    broken = original.replace(b"product.name", b"product.missingField")
    source.write_bytes(broken)
    _, failed = run(project, "migrate", "--max-retries", "1")
    record, = failed["files"]
    assert record["human_review_required"] and record["retry_count"] == 1
    assert len(record["attempts"]) == 2
    for attempt in record["attempts"]:
        assert not attempt["tests"]["passed"]
        assert "missingField" in attempt["tests"]["logs"]
    assert source.read_bytes() == broken

    source.write_bytes(original)
    package = project / "package.json"
    manifest = json.loads(package.read_text())
    del manifest["scripts"]["test"]
    package.write_text(json.dumps(manifest))
    _, skipped = run(project)
    record, = skipped["files"]
    assert record["validation"]["tests"] == "skip"
    assert record["human_review_required"] and record["retry_count"] == 0
    assert source.read_bytes() == original


@pytest.mark.parametrize("project", ["angular-baseline"], indirect=True)
def test_approved_rule_group(project, monkeypatch):
    """Exercise the public rule lifecycle with actual compilation and two owned templates."""
    monkeypatch.setenv("REFORGE_ANGULAR_ROOT", str(project))
    work = project.parent
    before, after = work / "inputs", work / "outputs"
    before.mkdir()
    after.mkdir()
    for tag, expression in [("div", "ready"), ("p", "enabled")]:
        (before / f"{tag}.html").write_text(f'<{tag} *ngIf="{expression}">Hello</{tag}>')
        (after / f"{tag}.html").write_text(f'@if ({expression}) {{ <{tag}>Hello</{tag}> }}')
    commands = ["rules", "--db", work / "rules.db"]
    cli(*commands, "learn", "--before", before, "--after", after)
    version = ["angular_ngif_to_if", "--version", "1"]
    cli(*commands, "validate", *version)
    checks = json.loads(cli(*commands, "test", *version))
    assert checks["compiled"] and checks["render_states"] == 2
    cli(*commands, "approve", *version)

    originals = {}
    for name in ["automatic.html", "before.html"]:
        path = project / name
        path.write_bytes(b'<h1 *ngIf="ready">Ready</h1>\r\n')
        originals[path] = path.read_bytes()
    # The original reference component still checks the full fixture.
    render = project / "render.test.mjs"
    render.write_text(render.read_text().replace(
        "assert.equal(await render(component, ready), expected);",
        "assert.equal(await render(component, ready), component === After ? expected : "
        "(ready ? '<h1>Ready</h1>' : ''));"
    ))
    args = [*commands, "apply", *version, "--project", project, "--output-dir", work / "runs"]
    preview = ["dry-run", project, "--docs-db", work / "knowledge.db"]
    proposed = json.loads(cli("rules", "--db", work / "empty.db", *preview))
    assert len(proposed["proposals"][0]["files"]) == 2
    assert json.loads(cli("rules", "--db", work / "empty.db", "list")) == []
    planned = json.loads(cli(*commands, *preview))
    assert not planned["proposals"] and len(planned["matches"]) == 2
    assert all(m["rule"]["version"] == 1 and len(m["affected"]) >= 2 for m in planned["matches"])
    assert all(path.read_bytes() == original for path, original in originals.items())
    result = json.loads(cli(*args))
    assert result["changed"] == 2
    directory = Path(result["run_dir"])
    report = json.loads((directory / "report.json").read_text())
    assert report["summary"]["auto_approved"] == 2
    assert len(report["impacts"]) == 2
    for item in report["files"]:
        assert item["rule"]["id"] == version[0] and item["rule"]["version"] == 1
        assert item["validation"]["tests"] == "pass"
    assert all(b"@if" in path.read_bytes() for path in originals)
    assert json.loads(cli(*args))["changed"] == 0
    cli("rollback", project, "--run-dir", directory)
    assert all(path.read_bytes() == original for path, original in originals.items())
    cli(*commands, "disable", *version)

@pytest.mark.parametrize("project", ["angular-baseline"], indirect=True)
def test_inline_component(project):
    component = project / "app.ts"
    template = project / "automatic.html"
    markup = template.read_text().replace('<p *ngIf', '<ng-container><p *ngIf').replace(
        '<ul>', '</ng-container><ul>')
    markup = markup.replace('<h1 ', '<h1 (click)="key(0, items[0])" [attr.title]="null" ')
    source = component.read_text().replace("templateUrl: './automatic.html'", "template: `" + markup + "`")
    component.write_text(source)
    template.write_text("")
    original = component.read_bytes()
    subprocess.run([shutil.which("npm"), "test"], cwd=project, check=True, timeout=120)
    _, plan = run(project, "dry-run")
    assert any(item["file"] == "app.ts" for item in plan["files"])
    assert component.read_bytes() == original
    directory, report = run(project)
    assert report["summary"]["auto_approved"] == 1
    output = component.read_text()
    assert '@for (' in output and '@switch (' in output and '@else' in output
    assert '(click)="key(0, items[0])" [attr.title]="null"' in output
    _, repeat = run(project)
    assert all(item["file"] != "app.ts" for item in repeat["files"])
    cli("rollback", project, "--run-dir", directory)
    assert component.read_bytes() == original


def test_standalone_group(tmp_path, monkeypatch):
    root = tmp_path / "Standalone project"
    shutil.copytree(FIXTURES / "angular-standalone", root, ignore=shutil.ignore_patterns("node_modules"))
    monkeypatch.setenv("REFORGE_ANGULAR_ROOT", str(root))
    npm = shutil.which("npm")
    for args in (["ci", "--ignore-scripts", "--no-fund", "--no-audit"], ["run", "build"], ["test"]):
        subprocess.run([npm, *args], cwd=root, check=True, timeout=240)
    options = ["-m", "standalone_components"]
    originals = {p: p.read_bytes() for p in (root / "src").glob("*.ts")}
    scan = json.loads(cli("scan", root, *options, "-j"))
    assert scan["total_patterns_found"] == 2
    _, plan = run_standalone(root, "dry-run", options)
    assert plan["status"] == "planned" and len(plan["files"]) == 3
    assert all(p.read_bytes() == data for p, data in originals.items())
    folder, report = run_standalone(root, "migrate", options)
    assert report["checks"] == {"build": "passed", "test": "passed"}
    assert "src/main.ts" in report["impacts"]["src/feature.ts"]
    assert "bootstrapApplication" in (root / "src/main.ts").read_text()
    assert "FeatureModule" not in (root / "src/feature.ts").read_text()
    assert "Child" in (root / "src/app.ts").read_text()
    assert "Auto-approved: 3" in cli("report", folder)
    for args in (["run", "build"], ["test"]):
        subprocess.run([npm, *args], cwd=root, check=True, timeout=120)
    _, repeat = run_standalone(root, "migrate", options)
    assert repeat["status"] == "no_changes"
    cli("rollback", root, "--run-dir", folder)
    assert all(p.read_bytes() == data for p, data in originals.items())


def run_standalone(root, command, options):
    output = root.parent / "standalone reports"
    before = set(output.glob("run_*"))
    cli(command, root, *options, "--output-dir", output)
    folder, = set(output.glob("run_*")) - before
    return folder, json.loads((folder / "report.json").read_text())


def test_modern_apis(tmp_path, monkeypatch):
    project = tmp_path / "modern project"
    project.mkdir()
    for path in (FIXTURES / "angular-standalone").glob("*.json"):
        shutil.copy2(path, project)
    shutil.copytree(FIXTURES / "angular-modern", project, dirs_exist_ok=True)
    monkeypatch.setenv("REFORGE_ANGULAR_ROOT", str(project))
    npm = shutil.which("npm")
    for args in (["ci", "--ignore-scripts", "--no-audit", "--no-fund"], ["run", "build"], ["test"]):
        subprocess.run([npm, *args], cwd=project, check=True, timeout=240)
    options = ["-m", "modern_apis"]
    originals = {p: p.read_bytes() for p in (project / "src").iterdir()}
    scan = json.loads(cli("scan", project, *options, "-j"))
    assert {m["pattern_id"] for m in scan["results"]} == {
        "Input", "Output", "ViewChild", "inject", "http_provider", "standalone_router", "signal_state"}
    _, plan = run_standalone(project, "dry-run", options)
    assert plan["status"] == "planned"
    assert all(p.read_bytes() == data for p, data in originals.items())
    folder, report = run_standalone(project, "migrate", options)
    assert report["checks"] == {"build": "passed", "test": "passed"}
    assert not report["review"]
    app = (project / "src/app.ts").read_text()
    for change in ("input(", "output<number>", "viewChild(", "inject(Scope)", "signal(0)", ".update("):
        assert change in app
    main = (project / "src/main.ts").read_text()
    assert "provideRouter(" in main and "provideHttpClient(withInterceptorsFromDi())" in main
    assert "HttpClientModule" not in main and "RouterModule" not in main
    assert "label()" in (project / "src/child.html").read_text()
    _, repeat = run_standalone(project, "migrate", options)
    assert repeat["status"] == "no_changes"
    cli("rollback", project, "--run-dir", folder)
    assert all(p.read_bytes() == data for p, data in originals.items())


def test_signal_rule_reuse(tmp_path):
    rules = ["rules", "--db", tmp_path / "rules.db"]
    version = ["angular_signal_input", "--version", "1"]
    for index, field in enumerate(("message", "caption")):
        project = tmp_path / field
        src = project / "src"
        src.mkdir(parents=True)
        for path in (FIXTURES / "angular-standalone").glob("*.json"):
            shutil.copy2(path, project)
        subprocess.run([shutil.which("npm"), "ci", "--ignore-scripts", "--no-audit", "--no-fund"],
                       cwd=project, check=True, timeout=240)
        component = src / "card.ts"
        template = src / "card.html"
        component.write_text("import {Component, Input} from '@angular/core';\n"
                             "@Component({selector:'app-card',templateUrl:'./card.html'})\n"
                             "export class Card { @Input() " + field + " = ''; }\n")
        template.write_text("<section>{{ " + field + " }}</section>\n")
        (src / "main.ts").write_text("""
import {Component} from '@angular/core';
import {bootstrapApplication} from '@angular/platform-browser';
import {Card} from './card';
@Component({selector:'app-root', imports:[Card], template:'<app-card [FIELD]="value" />'})
class App { value = 'Verified'; }
bootstrapApplication(App);
""".replace("FIELD", field))
        (project / "check.cjs").write_text("""
const {window} = new (require('jsdom').JSDOM)('<app-root></app-root>', {runScripts:'outside-only'});
const source = require('esbuild').buildSync({
  stdin:{contents:"import 'zone.js'; import '@angular/compiler'; import './dist/main.js';",
         resolveDir:process.cwd()}, bundle:true, write:false, platform:'browser'
});
window.eval(source.outputFiles[0].text);
setTimeout(() => {
  require('node:assert/strict').equal(window.document.querySelector('section').textContent, 'Verified');
  window.close();
}, 100);
""")
        originals = {p: p.read_bytes() for p in src.iterdir()}
        if not index:
            created = json.loads(cli(*rules, "generate", "--migration", "signal_inputs", "--project", project))
            assert created["status"] == "inactive"
            checks = json.loads(cli(*rules, "test", *version))
            assert checks["compiled"] and checks["render_states"] == 2
            cli(*rules, "approve", *version)
        plan = json.loads(cli(*rules, "dry-run", project, "--docs-db", tmp_path / "docs.db"))
        assert plan["matches"][0]["component"] == "src/card.ts"
        args = [*rules, "apply", *version, "--project", project, "--output-dir", tmp_path / "reports"]
        result = json.loads(cli(*args))
        assert result["changed"] == 2
        assert "readonly " + field in component.read_text() and field + "()" in template.read_text()
        directory = Path(result["run_dir"])
        report = json.loads((directory / "report.json").read_text())
        assert all(f["rule"] == result["rule"] for f in report["files"])
        assert json.loads(cli(*args))["status"] == "no_matches"
        cli("rollback", project, "--run-dir", directory)
        assert all(path.read_bytes() == data for path, data in originals.items())
