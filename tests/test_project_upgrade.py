import json

import pytest

from automigrate.adapters.project_upgrade import ProjectUpgrade
from automigrate.rules.import_plan import inspect_files
from automigrate.upgrades import run_stages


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
