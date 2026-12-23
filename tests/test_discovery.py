import json

from click.testing import CliRunner

from automigrate.adapters.registry import detect_framework, inventory
from automigrate.cli import _resolve_framework_and_migration, main


def package(root, deps):
    root.mkdir(parents=True, exist_ok=True)
    (root / "package.json").write_text(json.dumps({"dependencies": deps}))


def test_workspace(tmp_path):
    package(tmp_path / "a", {"react": "^18"})
    package(tmp_path / "b", {"vue": "^3"})
    package(tmp_path / "node_modules" / "other", {"@angular/core": "17"})
    (tmp_path / "a/app.tsx").write_text("import React from 'react'")
    (tmp_path / "b/App.vue").write_text('<script lang="ts"></script>')
    (tmp_path / "package-lock.json").write_text(
        json.dumps(
            {
                "packages": {
                    "a/node_modules/react": {"version": "18.3.1"},
                    "node_modules/react": {"version": "17.0.2"},
                    "node_modules/vue": {"version": "3.5.0"},
                }
            }
        )
    )
    before = set(tmp_path.rglob("*"))
    result = CliRunner().invoke(main, ["detect", str(tmp_path)])
    assert result.exit_code == 0, result.output
    a, b = json.loads(result.output)
    assert a["path"] == "a" and b["path"] == "b"
    assert a["matches"][0]["version"] == "18.3.1"
    assert b["matches"][0]["registered"] is False
    assert a["languages"] == b["languages"] == ["TypeScript"]
    assert a["package_managers"] == ["npm"]
    assert detect_framework(str(tmp_path)) is None
    result = CliRunner().invoke(main, ["migrate", str(tmp_path), "--framework", "react"])
    assert "Select one application" in result.output
    assert before == set(tmp_path.rglob("*"))


def test_ambiguous(tmp_path):
    package(tmp_path, {"react": "18", "@angular/core": "17"})
    result = CliRunner().invoke(main, ["migrate", str(tmp_path)])
    assert result.exit_code and "angular, react" in result.output
    assert _resolve_framework_and_migration(str(tmp_path), "react", "class_to_hooks")[0] == "react"


def test_source_and_config(tmp_path):
    (tmp_path / "app.jsx").write_text("import {useState} from 'react';")
    (tmp_path / "yarn.lock").touch()
    (tmp_path / "pnpm-lock.yaml").touch()
    app = inventory(str(tmp_path))[0]
    assert app["matches"][0]["framework"] == "react"
    assert app["languages"] == ["JavaScript"]
    assert app["warnings"] == ["Conflicting package managers"]
    (tmp_path / "angular.json").touch()
    assert inventory(str(tmp_path))[0]["status"] == "ambiguous"


def test_unknown(tmp_path):
    (tmp_path / "package.json").write_text("{")
    app = inventory(str(tmp_path))[0]
    assert app["status"] == "unknown" and app["warnings"]
    assert detect_framework(str(tmp_path)) is None


def test_lockfile_direct_deps_only(tmp_path):
    packages = {
        "": {"dependencies": {"vue": "^3"}},
        "node_modules/vue": {"version": "3.5.0"},
        "node_modules/react": {"version": "18.3.1"},
    }
    (tmp_path / "package-lock.json").write_text(json.dumps({"packages": packages}))
    matches = inventory(str(tmp_path))[0]["matches"]
    assert [m["framework"] for m in matches] == ["vue"]
    assert matches[0]["version"] == "3.5.0"


def test_scanner_does_not_guess_or_substitute(tmp_path):
    import pytest

    from automigrate.mcp_server.tools.scan_project import scan_project

    with pytest.raises(ValueError, match="specify"):
        scan_project(str(tmp_path), migration_type="control_flow")
    package(tmp_path, {"react": "18"})
    with pytest.raises(ValueError, match="No adapter"):
        scan_project(str(tmp_path), framework="vue", migration_type="components")
