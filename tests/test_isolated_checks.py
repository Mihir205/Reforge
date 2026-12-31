import asyncio
import io
import json
import os
import tarfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from click.testing import CliRunner

from automigrate import isolation
from automigrate.analysis.index import build_index
from automigrate.cli import main
from automigrate.mcp_server.tools.run_test_suite import run_test_suite
from automigrate.rules.execution import apply_rule


def project(path, command="node check.js"):
    (path / "package.json").write_text(
        json.dumps(dict(scripts=dict(build="node build.js", test=command)))
    )
    (path / "build.js").write_text("require('fs').writeFileSync('result.txt','ok')")
    (path / "check.js").write_text("""
const assert=require('node:assert/strict');
const fs=require('node:fs');
assert.equal(fs.readFileSync('result.txt','utf8'),'ok');
assert.equal(process.getuid(),1000);
assert.deepEqual(Object.keys(require('node:os').networkInterfaces()),['lo']);
assert.equal(fs.existsSync('.env'),false);
assert.equal(process.env.REFORGE_PRIVATE,undefined);
assert.throws(()=>fs.writeFileSync('/etc/reforge.txt','x'));
console.log('isolated success');
""")
    (path / ".env").write_text("REFORGE_PRIVATE=secret")


@pytest.mark.parametrize(
    "command",
    [
        "node ../check.js",
        "npm install",
        "node check.js && echo bad",
        "node -e x",
        "node absent.js",
        "node --testx.js",
        "node check.js\n",
    ],
)
def test_reject_commands(tmp_path, command):
    project(tmp_path, command)
    with pytest.raises(ValueError, match="Unsupported test"):
        isolation.prepare(tmp_path, io.BytesIO(), ("test",))


def test_source_archive(tmp_path):
    project(tmp_path)
    buf = io.BytesIO()
    commands, count = isolation.prepare(tmp_path, buf, ("build", "test"))
    assert count == 3 and commands[1] == ["node", "check.js"]
    with tarfile.open(fileobj=buf) as archive:
        assert set(archive.getnames()) == {"package.json", "build.js", "check.js"}
    (tmp_path / "linked.js").hardlink_to(tmp_path / "check.js")
    with pytest.raises(ValueError, match="unlinked"):
        isolation.prepare(tmp_path, io.BytesIO(), ("test",))


def test_docker_error_includes_image_command(tmp_path, monkeypatch):
    monkeypatch.setattr(isolation, "run", lambda *args: dict(passed=False, exit_code=125))
    result = CliRunner().invoke(main, ["verify-isolated", str(tmp_path)])
    assert result.exit_code == 1 and f"docker pull {isolation.IMAGE}" in result.output


def test_explicit_node_directory_never_falls_back_to_path(tmp_path):
    from automigrate.adapters.angular.runner import environment

    with pytest.raises(ValueError, match="--node18"):
        environment(16, tmp_path)


def test_missing_runtime(tmp_path, monkeypatch):
    project(tmp_path)
    monkeypatch.setattr(isolation.shutil, "which", lambda _: None)
    result = run_test_suite(str(tmp_path), isolated=True)
    assert not result.passed and "Docker" in result.logs
    assert not (tmp_path / "result.txt").exists()


def test_reject_adapter_and_rule(tmp_path, monkeypatch):
    from automigrate.adapters import registry

    adapter = SimpleNamespace(get_test_command=lambda _: ["node", "other.js"])
    monkeypatch.setattr(registry, "get_adapter", lambda _: adapter)
    assert "Unsupported adapter" in run_test_suite(str(tmp_path)).logs
    with pytest.raises(ValueError, match="Unsupported rule"):
        apply_rule(None, SimpleNamespace(migration="execute"), tmp_path, tmp_path)


def test_mcp_caller_cannot_disable_isolation(tmp_path, monkeypatch):
    from automigrate.mcp_server import server

    calls = []

    def capture(**kwargs):
        calls.append(kwargs["isolated"])
        return SimpleNamespace(model_dump=lambda: {})

    monkeypatch.setattr(server, "run_test_suite", capture)
    monkeypatch.delenv("REFORGE_TRUSTED_MCP_TESTS", raising=False)
    request = {"project_path": str(tmp_path), "isolated": False}
    asyncio.run(server.call_tool("run_test_suite", request))
    monkeypatch.setenv("REFORGE_TRUSTED_MCP_TESTS", "1")
    asyncio.run(server.call_tool("run_test_suite", request))
    assert calls == [True, False]


def test_linked_cache(tmp_path):
    cache = tmp_path / ".reforge"
    cache.mkdir()
    original = tmp_path / "original"
    original.write_text("unchanged")
    (cache / "index.sqlite3").hardlink_to(original)
    with pytest.raises(ValueError, match="linked analysis"):
        build_index(tmp_path, persist=True)
    assert original.read_text() == "unchanged"


@pytest.mark.parametrize("count", [10_000, 50_000, 100_000])
def test_scale_evidence(count):
    suffix = "" if count == 10_000 else f"-{count}"
    data = json.loads((Path(__file__).parent / f"release/scale-check{suffix}.json").read_bytes())
    first, repeat, change = [data["runs"][k] for k in ("cold", "repeat", "one_change")]
    assert first["files"] == repeat["reused"] == count
    assert first["digest"] == repeat["digest"] and repeat["resolved"] == 0
    assert change["reused"] == count - 1 and change["resolved"] == 100
    assert change["digest"] == first["digest"]
    assert all(
        r["seconds"] > 0 and r["peak_rss_mib"] > 0 and r["unresolved"] == 0
        for r in data["runs"].values()
    )


def test_upgrade_rejects_unapproved_scripts_and_targets(tmp_path, monkeypatch):
    project(tmp_path, "npm install")
    monkeypatch.setattr(isolation.shutil, "which", lambda _: pytest.fail("ran docker"))
    with pytest.raises(ValueError, match="Unsupported isolated"):
        isolation.run(tmp_path, upgrade=("react", 21))
    with pytest.raises(ValueError, match="lock"):
        isolation.run(tmp_path, upgrade=("preact", 10))
    (tmp_path / "package-lock.json").write_text("{}")
    with pytest.raises(ValueError, match="Unsupported test"):
        isolation.run(tmp_path, upgrade=("preact", 10))
    with pytest.raises(ValueError, match="angular.json"):
        isolation.run(tmp_path, upgrade=("angular", 20))
    with pytest.raises(ValueError, match="retry-once"):
        isolation.run(tmp_path, upgrade=("vue", 3), retry_once=True)
    (tmp_path / "angular.json").write_text("{}")
    with pytest.raises(ValueError, match="Unsupported test"):
        isolation.run(tmp_path, upgrade=("angular", 20))


@pytest.mark.skipif(os.getenv("REFORGE_ANGULAR_DOCKER_TESTS") != "1", reason="Angular image")
def test_angular_recovery(tmp_path, monkeypatch):
    import subprocess

    for name in ("package.json", "package-lock.json"):
        data = subprocess.check_output([
            "docker", "run", "--rm", "--network=none", "--pull=never",
            isolation.ANGULAR_IMAGE, "cat", f"/opt/angular/16/{name}",
        ], timeout=60)
        (tmp_path / name).write_bytes(data)
    (tmp_path / "angular.json").write_text(json.dumps({
        "version": 1, "projects": {"app": {
            "root": "", "sourceRoot": "src", "projectType": "application",
            "architect": {"build": {
                "builder": "@angular-devkit/build-angular:browser",
                "options": {"main": "src/main.ts", "tsConfig": "tsconfig.json"},
            }},
        }},
    }))
    (tmp_path / "tsconfig.json").write_text(json.dumps({
        "compilerOptions": {
            "target": "ES2022", "moduleResolution": "node", "skipLibCheck": True,
            "experimentalDecorators": True, "outDir": "dist",
        }, "files": ["src/main.ts"],
    }))
    (tmp_path / "src").mkdir()
    (tmp_path / "src/main.ts").write_text("""
import {Component} from '@angular/core';
import {bootstrapApplication} from '@angular/platform-browser';
@Component({selector:'app-root', standalone:true, template:'<p>Reforge</p>'})
class App {}
bootstrapApplication(App);
""")
    (tmp_path / "build.cjs").write_text("""
const base = './node_modules/@angular/compiler-cli/';
const ngc = require(base + 'package.json').bin.ngc;
require('node:child_process').execFileSync(process.execPath,
    [base + ngc, '-p', 'tsconfig.json'], {stdio:'inherit'});
""")
    (tmp_path / "test.cjs").write_text("""
const fs = require('node:fs');
const assert = require('node:assert/strict');
const major = parseInt(require('./node_modules/@angular/core/package.json').version);
assert.equal(process.versions.node, major <= 17 ? '18.20.8' : '22.18.0');
assert.equal(process.getuid(), 1000);
assert.deepEqual(Object.keys(require('node:os').networkInterfaces()), ['lo']);
assert.equal(process.env.REFORGE_PRIVATE, undefined);
assert.match(fs.readFileSync('dist/main.js','utf8'), /Reforge/);
if (major === 17 && !fs.existsSync('/tmp/once')) {
    fs.writeFileSync('/tmp/once','failed');
    process.exit(3);
}
""")
    monkeypatch.setenv("REFORGE_PRIVATE", "host only")

    def snapshot():
        return {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

    original = snapshot()
    result = isolation.run(tmp_path, timeout=600, upgrade=("angular", 20), retry_once=True)
    assert snapshot() == original
    assert result["passed"], result["logs"]
    report = json.loads(result["logs"])
    assert [s["major"] for s in report["stages"]] == [16, 17, 18, 19, 20]
    assert all(s["migrations"] for s in report["stages"][1:])
    assert report["recovery"] == {
        "resumed_from": 16, "failed": {"framework": "angular", "major": 17, "stage": "test"}
    }


def lock_sample(tmp_path):
    import shutil
    import subprocess

    subprocess.run(
        [
            shutil.which("npm"),
            "install",
            "--package-lock-only",
            "--ignore-scripts",
            "--no-audit",
            "--no-fund",
        ],
        cwd=tmp_path,
        check=True,
        timeout=120,
    )


@pytest.mark.skipif(os.getenv("REFORGE_UPGRADE_TESTS") != "1", reason="Local upgrade image")
@pytest.mark.parametrize("framework,target", [("react", 18), ("react", 19), ("vue", 3)])
def test_isolated_mounts(tmp_path, framework, target):
    project(tmp_path)
    package = tmp_path / "package.json"
    pkg = json.loads(package.read_bytes())
    src = tmp_path / "src"
    src.mkdir()
    if framework == "react":
        version = "16.14.0" if target == 18 else "18.3.1"
        pkg["dependencies"] = {"react": version, "react-dom": version}
        code = "import DOM from 'react-dom'; DOM.render(view, root);"
        mount = "createRoot"
    else:
        pkg["dependencies"] = {"vue": "2.6.14", "@vue/composition-api": "1.7.2"}
        code = (
            "import Vue from 'vue'; import App from './App.js'; "
            "new Vue({render: h => h(App)}).$mount('#app');"
        )
        (src / "App.js").write_text(
            "import {isRef} from '@vue/composition-api'; export default {check:isRef};"
        )
        mount = "createApp"
    (src / "main.js").write_text(code)
    package.write_text(json.dumps(pkg))
    (tmp_path / "check.js").write_text(
        "const fs=require('node:fs'); const assert=require('node:assert/strict');"
        f"const upgraded=parseInt(require('./package.json').dependencies.{framework})==={target};"
        f"assert.equal(fs.readFileSync('src/main.js','utf8').includes('{mount}'), upgraded);"
        "assert.equal(fs.readFileSync('result.txt','utf8'),'ok');"
    )
    lock_sample(tmp_path)
    result = isolation.run(tmp_path, upgrade=(framework, target))
    assert result["passed"], result["logs"]
    assert (src / "main.js").read_text() == code
    assert not (tmp_path / "result.txt").exists()


@pytest.mark.skipif(os.getenv("REFORGE_UPGRADE_TESTS") != "1", reason="Local upgrade image")
def test_isolated_preact_upgrade(tmp_path, monkeypatch):
    project(tmp_path)
    package = tmp_path / "package.json"
    pkg = json.loads(package.read_bytes())
    pkg["dependencies"] = {"preact": "8.5.3", "preact-compat": "3.19.0"}
    pkg["scripts"]["pretest"] = "exit 17"
    package.write_text(json.dumps(pkg))
    (tmp_path / "api.js").write_text("export {Component} from 'preact-compat';")
    (tmp_path / "check.js").write_text("""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const pkg = require('./package.json');
const legacy = pkg.dependencies.preact === '8.5.3';
assert.equal(fs.readFileSync('result.txt','utf8'),'ok');
const specifier = ['preact', 'compat'].join(legacy ? '-' : '/');
assert.equal(fs.readFileSync('api.js','utf8'), "export {Component} from '"+specifier+"';");
assert.equal(require('preact/package.json').version, pkg.dependencies.preact);
assert.equal(process.getuid(), 1000);
assert.deepEqual(Object.keys(require('node:os').networkInterfaces()), ['lo']);
assert.equal(process.env.REFORGE_PRIVATE, undefined);
""")
    lock_sample(tmp_path)
    original = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    monkeypatch.setenv("REFORGE_PRIVATE", "private")
    args = ["upgrade-isolated", str(tmp_path), "--framework", "preact", "--target", "10"]
    result = CliRunner().invoke(main, args)
    assert result.exit_code == 0, result.output
    report = json.loads(result.output)
    assert report["passed"] and report["image"] == isolation.UPGRADE_IMAGE
    assert [r["major"] for r in json.loads(report["logs"])] == [8, 10]
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == original


@pytest.mark.skipif(os.getenv("REFORGE_DOCKER_TESTS") != "1", reason="Requires local Docker image")
def test_container(tmp_path, monkeypatch):
    project(tmp_path)
    monkeypatch.setenv("REFORGE_PRIVATE", "host value")
    result = CliRunner().invoke(main, ["verify-isolated", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert "isolated success" in result.output and not (tmp_path / "result.txt").exists()
    (tmp_path / "check.js").write_text("console.log('a'.repeat(9000));process.exitCode=3")
    result = isolation.run(tmp_path, ("test",))
    assert not result["passed"] and result["exit_code"] == 3 and len(result["logs"]) == 8192
    (tmp_path / "check.js").write_text("setInterval(()=>{},1000)")
    with pytest.raises(ValueError, match="timed out"):
        isolation.run(tmp_path, ("test",), timeout=3)
