import json

import pytest

from automigrate.adapters.angular.modern import inspect_apis, modernize
from automigrate.adapters.angular.standalone import check_workspace


def test_review_options_scopes_and_state(tmp_path):
    (tmp_path / "src").mkdir()
    path = tmp_path / "src/main.ts"
    original = """import {Component, importProvidersFrom} from '@angular/core';
import {bootstrapApplication} from '@angular/platform-browser';
import {HttpClientModule} from '@angular/common/http';
import {RouterModule} from '@angular/router';
@Component({providers: [importProvidersFrom(HttpClientModule)]})
class App {
  #state = 0;
  change() { return this.#state++; }
}
bootstrapApplication(App, {providers: [importProvidersFrom(RouterModule.forRoot([], opts))]});
"""
    path.write_text(original)
    _, findings = inspect_apis(tmp_path, apply=True)
    assert {f["kind"] for f in findings} == {"standalone_router", "http_provider", "signal_state"}
    assert all(f["reason"] for f in findings)
    assert path.read_text() == original


def test_unsafe_timing_blocks_group(tmp_path):
    (tmp_path / "src").mkdir()
    path = tmp_path / "src/app.ts"
    source = """import {Component, Input, ViewChild, Output, EventEmitter} from '@angular/core';
@Component({template: ''})
class App {
  @Input() label = '';
  @ViewChild('child', {static:true}) child: any;
  @Output() event = new EventEmitter(true);
}
"""
    path.write_text(source)
    report = {}
    with pytest.raises(ValueError, match="timing"):
        modernize(tmp_path, None, None, {}, {}, report)
    assert {item["kind"] for item in report["review"]} == {"Output", "ViewChild"}
    assert path.read_text() == source


def test_unsupported_version(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "angular.json").write_text("{}")
    (tmp_path / "package.json").write_text(
        json.dumps({"scripts": {"test": "test", "build": "build"}})
    )
    core = tmp_path / "node_modules/@angular/core"
    core.mkdir(parents=True)
    (core / "package.json").write_text('{"version":"19.2.0"}')
    with pytest.raises(ValueError, match="20.3.0"):
        check_workspace(tmp_path)
