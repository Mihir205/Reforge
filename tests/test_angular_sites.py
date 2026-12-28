import json
import os
from pathlib import Path

from automigrate.adapters.angular.parser import analyze, conditional_preview
from automigrate.agent.state import TestResult as SuiteResult
from automigrate.rules import execution, validation
from automigrate.rules.browser import compare_nested
from tests.release.angular_sites import wildcard
from tests.release.learning_benchmark import alias_rule, plain_rule
from tests.test_rule_lifecycle import rule_cli  # noqa: F401


def test_scope_and_repeat():
    text = '<div *ngIf="a"><p *ngIf="b">x</p></div><div *ngIf="user as u">{{u.name}}</div>'
    result = conditional_preview(plain_rule(), text)
    assert (
        result["output"]
        == '@if (a) { <div><p *ngIf="b">x</p></div> }<div *ngIf="user as u">{{u.name}}</div>'
    )
    result = conditional_preview(alias_rule(), text)
    assert "@if (user; as u)" in result["output"] and '*ngIf="b"' in result["output"]
    assert conditional_preview(wildcard(), '<p *ngIf="a">ok</p><div *ngIf="s | async">x</div>')[
        "skipped"
    ]


def test_interpolated_fallback():
    text = (
        '<div *ngIf="person as p; else absent">{{p.name}}</div>'
        "<ng-template #absent>{{profile?.label}}</ng-template>"
    )
    assert "@else {{{profile?.label}}}" in analyze(text)["output"]
    for unsafe in (
        text + '<div [ngTemplateOutlet]="absent"></div>',
        text.replace("profile?.label", "getLabel()"),
    ):
        assert analyze(unsafe)["output"] == unsafe


def test_reviewed_batch(rule_cli, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(validation, "compile_fixture", lambda template: None)
    rule_cli("test")
    rule_cli("approve")
    root = tmp_path / "app"
    manifest = root / "node_modules/@angular/core/package.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text('{"version":"20.3.0"}')
    ts = root / "app.ts"
    html = root / "app.html"
    ts.write_text("""import {Component} from '@angular/core';
@Component({templateUrl:'./app.html'}) class A {}
@Component({template:'<section><p *ngIf="ready">A</p></section>'}) class B {}
""")
    html.write_bytes(b'<p *ngIf="ok">ok</p>\r\n<ul *ngFor="let x of xs"><b *ngIf="x">b</b></ul>')
    args = ["--project", root]
    report = json.loads(rule_cli("preview", *args))
    assert set(report["changes"]) == {"app.ts", "app.html"}
    assert report["changes"]["app.html"]["sites"] == 2
    apply = [*args, "--output-dir", tmp_path / "reports", "--template-plan", report["plan"]]
    old = html.read_bytes()
    html.write_bytes(old + b" ")
    assert "Stale" in rule_cli("apply", *apply, success=False)
    html.write_bytes(old)
    original = ts.read_bytes()

    def fail(*args, **kwargs):
        assert b"@if" in ts.read_bytes() and b"@if" in html.read_bytes()
        return SuiteResult(passed=False, total=1, failed=1, logs="failed")

    monkeypatch.setattr(execution, "run_test_suite", fail)
    monkeypatch.setattr(execution, "run_static_validation", lambda *args, **kwargs: {})
    assert "test_failure" in rule_cli("apply", *apply, success=False)
    assert html.read_bytes() == old and ts.read_bytes() == original


def test_sites_release():
    data = json.loads((Path(__file__).parent / "release/angular-sites.json").read_text())
    assert len(data["files"]) == 23
    assert data["changed_files"] == sum(bool(r["changed"]) for r in data["files"].values())
    assert data["changed_files"] >= 14
    demos = json.loads((Path(__file__).parent / "release/angular-demos.json").read_text())
    assert demos["archive"] == data["archive"]
    assert len(set(demos["matching"])) == 15
    assert len(demos["interactions"]) == 3
    if os.getenv("REFORGE_BROWSER_TESTS") == "1":
        assert compare_nested(wildcard())["browser_states"] == 3
