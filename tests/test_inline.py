from automigrate.adapters.angular.parser import analyze
from automigrate.mcp_server.tools.scan_project import scan_project


def test_escaped_literals_and_unrelated_typescript():
    source = r"""import {Component as C} from '@angular/core';
const unrelated = '<p *ngIf="unchanged">keep</p>';
@C({template: '<div *ngIf="ok">It\'s ready</div>'}) class A {}
@C({template: "<input *ngIf=\"ok\" [value]=\"text\">"}) class B {}
"""
    result = analyze(source, inline=True)
    assert len(result["applied"]) == 2
    assert result["output"].startswith(source.split("@C")[0])
    assert r"It\'s ready" in result["output"]
    assert r'[value]=\"text\"' in result["output"]
    assert not analyze(result["output"], inline=True)["matches"]


def test_shared_or_dynamic_preserves_whole_file():
    prefix = """import * as ng from '@angular/core';
@ng.Component({template: '<p *ngIf="ok">Ready</p>'}) class A {}
"""
    for value in ('`<b *ngIf="ok">${name}</b>`', 'computed',
                  '`<b *ngIf="ok; else wait">X</b><i *ngIf="ok; else wait">Y</i>'
                  '<ng-template #wait>No</ng-template>`'):
        source = prefix + '@ng.Component({template: ' + value + '}) class B {}'
        result = analyze(source, inline=True)
        assert result["skipped"] and not result["applied"]
        assert result["output"] == source


def test_shared_external_and_queried_fallback(tmp_path):
    component = """import {Component, ViewChild} from '@angular/core';
@Component({templateUrl:'./shared.html'}) class A {}
@Component({templateUrl:'shared.html'}) class B {}
@Component({templateUrl:'./other.html'}) class C { @ViewChild('wait') wait: any; }
"""
    (tmp_path / "app.ts").write_text(component)
    (tmp_path / "shared.html").write_text('<p *ngIf="ok">Hello</p>')
    (tmp_path / "other.html").write_text(
        '<p *ngIf="ok; else wait">Ready</p><ng-template #wait>No</ng-template>')
    report = scan_project(str(tmp_path))
    assert report.ambiguous_count == 2 and report.deterministic_count == 0


def test_nested_fallback_and_out_of_scope_reference():
    host = '<p *ngIf="ok; else wait">Ready</p>'
    fallback = '<ng-template #wait>No</ng-template>'
    safe = analyze('<section>' + host + fallback + '</section>')
    assert '@else { No }' in safe["output"] and '#wait' not in safe["output"]
    unsafe = '<section>' + host + '</section>' + fallback
    assert analyze(unsafe)["output"] == unsafe


def test_multiple_batches(tmp_path):
    for i in range(65):
        (tmp_path / f"owner{i}.ts").write_text(
            "import {Component} from '@angular/core';"
            "@Component({templateUrl:'shared.html'}) class Owner {}"
            "@Component({template:'<p *ngIf=\"ok\">Hello</p>'}) class Inline {}")
    (tmp_path / "shared.html").write_text('<b *ngIf="ok">Shared</b>')
    scan = scan_project(str(tmp_path))
    assert scan.ambiguous_count == 1
    assert scan.deterministic_count == 65
