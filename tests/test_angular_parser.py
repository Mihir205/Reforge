"""Exercise the default adapter, file transformation and CLI review path."""

from pathlib import Path
import json

import pytest
from click.testing import CliRunner

from automigrate.cli import main
from automigrate.mcp_server.tools.apply_ast_transform import apply_ast_transform_to_string
from automigrate.mcp_server.tools.scan_project import scan_project

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/angular-baseline"


def test_generated_template_is_idempotent():
    original = (FIXTURE / "automatic.html").read_text(encoding="utf-8")
    result = apply_ast_transform_to_string(original)
    assert not result.patterns_skipped_ambiguous
    assert result.patterns_applied.count("ngif_else") == 2
    output = result.transformed_content
    assert "@if (user; as person)" in output
    assert "@for (item of items; track key($index, item); let i = $index)" in output
    assert "<section>@switch (ready)" in output
    assert "@if (item.visible)" in output
    assert not apply_ast_transform_to_string(output).was_modified


def test_discovery_ignores_comments_and_preserves_source_spans(tmp_path):
    prefix = '<!-- <p *ngIf="ignored">x</p> -->🌱'
    source = prefix + "<div title='>' *ngIf='a > b'><div *ngIf='b'>ok</div></div>"
    (tmp_path / "case.html").write_text(source, encoding="utf-8")
    assert scan_project(str(tmp_path), framework="angular").total_patterns_found == 2
    output = apply_ast_transform_to_string(source).transformed_content
    assert output == prefix + "@if (a > b) { <div title='>'>@if (b) { <div>ok</div> }</div> }"


@pytest.mark.parametrize("source", [
    '<p *ngIf="ok; else missing">x</p>',
    '<div [ngSwitch]="x"><b *ngSwitchCase="1">A</b><i *ngSwitchCase="1">B</i></div>',
    '<p *ngIf="x">unterminated',
    '<section [ngSwitch]="x"><i>static</i><p *ngSwitchDefault>default</p></section>',
    '<p *ngIf="ok; then yes; else no"></p>',
])
def test_unsafe_templates_are_preserved(source):
    result = apply_ast_transform_to_string(source)
    assert not result.was_modified
    assert result.patterns_skipped_ambiguous


def test_shared_reference_is_reviewed_without_model_call(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    original = (FIXTURE / "before.html").read_bytes()
    template = project / "shared.html"
    template.write_bytes(original)
    reports = tmp_path / "runs"
    result = CliRunner().invoke(main, [
        "migrate", str(project), "--framework", "angular", "--output-dir", str(reports)
    ])
    assert result.exit_code == 0, result.exception
    assert template.read_bytes() == original
    run, = reports.iterdir()
    record = json.loads((run / "report.json").read_text())["files"][0]
    assert record["human_review_required"]
    assert record["retry_count"] == 0
    assert "pending" in (run / "review/REVIEW_shared.html.md").read_text(encoding="utf-8")
