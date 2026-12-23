"""Release reporting must distinguish blocked dry runs from successful plans."""

import json

from click.testing import CliRunner

from automigrate.cli import main


def test_workspace_report(tmp_path):
    data = {
        "status": "blocked",
        "dry_run": True,
        "checks": {"build": "passed", "test": "failed"},
        "rule": {"id": "angular_signal_input", "version": 2},
        "review": [{"file": "app.ts", "line": 3, "reason": "Check query timing"}],
        "error": "Failed [test]",
        "files": [{"file": "app.ts", "strategy": "angular_schematic", "confidence_score": None}],
    }
    (tmp_path / "report.json").write_text(json.dumps(data))
    result = CliRunner().invoke(main, ["report", str(tmp_path)])
    assert result.exit_code == 0, result.output
    for expected in (
        "Blocked",
        "build: passed",
        "test: failed",
        "angular_signal_input v2",
        "Check query timing",
        "Failed [test]",
        "n/a",
    ):
        assert expected in result.output
    assert "Planned" not in result.output and "None" not in result.output
