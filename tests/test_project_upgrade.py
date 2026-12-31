import json
from pathlib import Path

import pytest

from automigrate.adapters.project_upgrade import ProjectUpgrade
from automigrate.rules.import_plan import inspect_files
from automigrate.upgrades import checkpoint, run_stages


def app(root, name):
    adapter = ProjectUpgrade(name)
    deps = adapter.packages[min(adapter.packages)]
    (root / "package.json").write_text(
        json.dumps(dict(dependencies=deps, scripts=dict(build="build", test="test")))
    )
    (root / "package-lock.json").write_text(
        json.dumps(dict(packages={"node_modules/" + k: dict(version=v) for k, v in deps.items()}))
    )
    (root / "src").mkdir()
    return adapter


def test_build_evidence():
    from tests.release.application_builds import APPS, ARCHIVE

    data = json.loads((Path(__file__).parent / "release/application-builds.json").read_bytes())
    assert data["sha256"] == ARCHIVE
    assert {row["app"] for row in data["apps"]} == set(APPS)
    assert len({row["source_sha256"] for row in data["apps"]}) == 10
    for row in data["apps"]:
        assert row["html_and_css_checked"] and row["original_unchanged"]
        assert set(row["changed"]) == {
            "package.json",
            "package-lock.json",
            "src/index.js",
            "tsconfig.json",
        }
        before, after = row["builds"]
        assert (before["version"], after["version"]) == ("16.14.0", "18.3.1")
        assert before["lock_sha256"] != after["lock_sha256"]
        assert all(
            stage["bundle_bytes"] and stage["bundle_check"] == "passed" for stage in row["builds"]
        )


def test_multiple_entries(tmp_path):
    app(tmp_path, "react")
    entries = ("src/main.jsx", "src/admin.jsx")
    adapter = ProjectUpgrade("react", entries=entries)
    for name in entries:
        (tmp_path / name).write_text(
            "import Root from 'react-dom'; import './theme.css'; "
            "Root.render(<main/>, document.getElementById('app'));"
        )
    with pytest.raises(ValueError, match="Unresolved local"):
        adapter.plan(tmp_path, 19)
    (tmp_path / "src/theme.css").write_text("main { color: red }")
    with pytest.raises(ValueError, match="unlisted mounts"):
        ProjectUpgrade("react").plan(tmp_path, 19)
    result = adapter.plan(tmp_path, 19)
    assert all("createRoot" in result["diffs"][name] for name in entries)
    (tmp_path / entries[1]).write_text("export default false")
    with pytest.raises(ValueError, match="Unsupported or ambiguous"):
        adapter.plan(tmp_path, 19)
    assert "Root.render" in (tmp_path / entries[0]).read_text()


def test_entry_guards(tmp_path):
    root = tmp_path / "app"
    root.mkdir()
    (root / "mount.js").write_text("")
    for entries in [("mount.js", "mount.js"), ("../mount.js",), ("missing.js",)]:
        with pytest.raises(ValueError, match="Invalid or duplicate"):
            ProjectUpgrade("react", entries=entries).mounts(root, ["mount.js"])
    out = tmp_path / "out"
    checkpoint(root, out, 19, False, False, None, ProjectUpgrade("react", entries=("mount.js",)))
    with pytest.raises(ValueError, match="settings changed"):
        checkpoint(root, out, 19, False, True, None, ProjectUpgrade("react"))


def test_preflight(tmp_path):
    adapter = app(tmp_path, "preact")
    path = tmp_path / "src/api.ts"
    path.write_text("export { Component as View } from 'preact-compat';")
    (tmp_path / "src/page.ts").write_text(
        "import {View} from './api'; export class Page extends View {}"
    )
    edits, report = adapter.prepare(tmp_path, 10)
    assert report["affected"] == ["src/api.ts", "src/page.ts"]
    assert "preact/compat" in edits["src/api.ts"]
    assert json.loads(edits["package.json"])["dependencies"] == {"preact": "10.26.4"}
    assert "preact-compat" in path.read_text()
    assert not (tmp_path / ".reforge").exists()
    path.write_text("export * from 'preact-compat';")
    with pytest.raises(ValueError, match="unverified re-export"):
        adapter.plan(tmp_path, 10)


def test_vue(tmp_path):
    adapter = app(tmp_path, "vue")
    (tmp_path / "src/main.js").write_text(
        "import Vue from 'vue'; import App from './App.js'; "
        "new Vue({ render: h => h(App) }).$mount('#app');"
    )
    (tmp_path / "src/App.js").write_text(
        "import {ref} from '@vue/composition-api'; export default {setup(){return {n:ref(0)}}};"
    )
    edits, report = adapter.prepare(tmp_path, 3)
    assert "createApp" in edits["src/main.js"]
    assert "from 'vue'" in edits["src/App.js"]
    assert json.loads(edits["package.json"])["dependencies"] == {"vue": "3.5.22"}
    second = tmp_path / "src/admin.js"
    second.write_text((tmp_path / "src/main.js").read_text().replace("#app", "#admin"))
    with pytest.raises(ValueError, match="unlisted mounts"):
        adapter.plan(tmp_path, 3)
    multi = ProjectUpgrade("vue", entries=("src/admin.js", "src/main.js"))
    edits, report = multi.prepare(tmp_path, 3)
    assert "createApp(App).mount('#admin')" in edits["src/admin.js"]
    assert "createApp(App).mount('#app')" in edits["src/main.js"]
    assert report["affected"] == ["src/App.js", "src/admin.js", "src/main.js"]


def test_unverified_exports():
    results = inspect_files(
        "react",
        {
            str(i) + ".ts": f"export {clause} from 'react-dom/test-utils';"
            for i, clause in enumerate(["*", "type {act}", "{act, other}", "* as utils"])
        },
    )
    assert all("reason" in item for item in results.values())


def test_preact_stages(tmp_path, monkeypatch):
    root = tmp_path / "app"
    root.mkdir()
    adapter = app(root, "preact")
    (root / "src/api.js").write_text("export {Component} from 'preact-compat';")

    def simulate_npm(folder, env, command, *args):
        if command == "uninstall":
            assert args[0] == "preact-compat"
            assert "--package-lock-only" in args and "--ignore-scripts" in args
            assert env["npm_config_strict_peer_deps"] == "true"
            assert (
                json.loads((folder / "package.json").read_bytes())["dependencies"]["preact"]
                == "8.5.3"
            )
            return
        if command == "run":
            return
        deps = json.loads((folder / "package.json").read_bytes())["dependencies"]
        lock = {}
        for name, version in deps.items():
            key = "node_modules/" + name
            (folder / key).mkdir(parents=True)
            lock[key] = {"version": version}
            (folder / key / "package.json").write_text(json.dumps(lock[key]))
        (folder / "package-lock.json").write_text(json.dumps({"packages": lock}))

    monkeypatch.setattr(adapter, "npm", simulate_npm)
    output = tmp_path / "out"
    rows = run_stages(adapter, root, output, 10)
    assert [row["major"] for row in rows] == [8, 10]
    assert run_stages(adapter, root, output, 10, rollback=8) == rows[:1]
    assert run_stages(adapter, root, output, 10, resume=True)[-1]["major"] == 10
