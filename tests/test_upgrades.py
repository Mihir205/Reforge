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


def test_migrate_only_exact_ranges(tmp_path):
    import json

    from automigrate.adapters.angular.migrations import migrate

    old, new = tmp_path / "old", tmp_path / "new"
    for root, version in [(old, "16.2.12"), (new, "17.3.12")]:
        for name in ("core", "cli"):
            folder = root / "node_modules/@angular" / name
            folder.mkdir(parents=True)
            (folder / "package.json").write_text(
                json.dumps({"version": version, "ng-update": {"migrations": "index.json"}})
            )
    commands = []
    actions = migrate(
        old, new, {"REFORGE_NODE": "node"}, lambda path, args, env: commands.append(args)
    )
    assert len(actions) == 2
    assert commands[1][-5:] == ["--migrate-only", "--from", "16.2.12", "--to", "17.3.12"]
    assert not migrate(new, new, {"REFORGE_NODE": "node"}, None)


def test_library_resolution():
    import pytest

    from automigrate.adapters.angular.peers import resolve

    pkg = {"dependencies": {"@angular/material": "16", "@angular/cdk": "16"}}
    data = {
        "17.0.1": {},
        "17.0.2": {"deprecated": "unsafe"},
        "17.0.3": {"peerDependencies": {"@angular/core": "^18"}},
    }
    assert set(resolve(pkg, {}, 17, {"@angular/core": "17.3.12"}, lambda _: data).values()) == {
        "17.0.1"
    }
    with pytest.raises(ValueError, match="No compatible"):
        resolve(pkg, {}, 18, {}, lambda _: data)
    lock = {"packages": {"node_modules/private": {"peerDependencies": {"@angular/core": "^16"}}}}
    with pytest.raises(ValueError, match="Peer conflict"):
        resolve({"dependencies": {"private": "1"}}, lock, 17, {"@angular/core": "17.3.12"}, None)


def test_recovery(tmp_path, monkeypatch):
    import json

    import pytest

    from automigrate.adapters.angular import runner

    root, out = tmp_path / "input", tmp_path / "output"
    root.mkdir()
    (root / "package.json").write_text(
        json.dumps(
            {
                "dependencies": {"@angular/core": "16.2.12"},
                "scripts": {"build": "build", "test": "test"},
            }
        )
    )
    for name in ("angular.json", "package-lock.json"):
        (root / name).write_text("{}")
    monkeypatch.setattr(runner, "environment", lambda *a: {})
    monkeypatch.setattr(runner, "install", lambda *a: {})
    monkeypatch.setattr(runner, "migrate", lambda *a: [])

    def fail(folder, args, env):
        if folder.name == "angular-17" and args[-1] == "test":
            raise ValueError("broken test")

    monkeypatch.setattr(runner, "execute", fail)
    args = root, out, 17, None
    with pytest.raises(ValueError, match="broken test"):
        runner.run_upgrade(*args)
    assert json.loads((out / "failure.json").read_bytes())["stage"] == "test"
    rows = runner.run_upgrade(*args, resume=True)
    assert [r["major"] for r in rows] == [16, 17]
    assert rows[1]["path"] != str(out / "angular-17")
    assert runner.run_upgrade(*args, rollback=16) == rows[:1]
    (out / "angular-16/package.json").write_text("{}")
    with pytest.raises(ValueError, match="Changed checkpoint"):
        runner.run_upgrade(*args, resume=True)
