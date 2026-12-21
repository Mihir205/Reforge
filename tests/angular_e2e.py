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
