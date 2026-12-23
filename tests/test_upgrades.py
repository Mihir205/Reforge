from automigrate.adapters.angular.dependencies import dependency_graph, target_versions


def test_peer_edges_and_targets():
    pkg = {"dependencies": {"@angular/core": "^16", "zone.js": "~0.13.0"}}
    lock = {
        "packages": {
            "node_modules/lib": {"peerDependencies": {"@angular/core": "^17"}},
            "node_modules/@angular/core": {"version": "16.2.12"},
        }
    }
    edges = dependency_graph(pkg, lock)
    assert next(e for e in edges if e["kind"] == "peer")["compatible"] is False
    assert target_versions(pkg, 20) == {"@angular/core": "20.3.0", "zone.js": "0.15.1"}


def test_upgrade_preview_and_workspace_guard(tmp_path):
    import json
    from click.testing import CliRunner
    from automigrate.cli import main

    manifest = tmp_path / "package.json"
    manifest.write_text(json.dumps({"dependencies": {"@angular/core": "16.2.12"}}))
    args = ["upgrade", str(tmp_path), "--target", "20"]
    result = CliRunner().invoke(main, [*args, "--dry-run"])
    assert result.exit_code == 0, result.output
    assert len(json.loads(result.output)["steps"]) == 4
    assert list(tmp_path.iterdir()) == [manifest]
    assert "outside" in CliRunner().invoke(main, [*args, "--output", str(tmp_path / "sub")]).output


def test_copy_excludes_installed_packages(tmp_path):
    from automigrate.adapters.angular.runner import copy_project

    root = tmp_path / "source"
    (root / "node_modules").mkdir(parents=True)
    (root / "app.ts").write_text("test")
    copy_project(root, tmp_path / "copy")
    assert not (tmp_path / "copy/node_modules").exists()
    assert (tmp_path / "copy/app.ts").read_text() == "test"
