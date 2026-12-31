"""Opt-in npm and Chrome checks for React, Vue and Preact."""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from verify_stages import verify_stages

REACT = """import React from 'react';
import ReactDOM from 'react-dom';
function App() { return <main>Reforge sample</main>; }
ReactDOM.render(<App/>, document.getElementById('app'));
"""
REACT_API = """import React from 'react';
import ReactDOM from 'react-dom';
function App() {
  const [message, setMessage] = React.useState('Ready');
  async function save(event) {
    event.preventDefault();
    const name = event.currentTarget.elements.itemName.value;
    const response = await fetch('/api/items', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({name:window.badRequest ? 'wrong' : name})
    });
    setMessage((await response.json()).message);
    location.hash = 'saved';
  }
  return <><main>Reforge sample</main><form onSubmit={save}>
    <input name="itemName"/><button>Save</button></form><output>{message}</output></>;
}
ReactDOM.render(<App/>, document.getElementById('app'));
"""
API_FLOW = {
    "ready": "form",
    "api": [
        dict(
            method="POST",
            path="/api/items",
            body={"name": "Apples"},
            status=201,
            response={"message": "Saved Apples"},
        )
    ],
    "steps": [
        dict(action="fill", selector="input", value="Apples"),
        dict(action="click", selector="button"),
        dict(action="wait", selector="output", expect_text="Saved Apples"),
    ],
}
VUE = """import Vue from 'vue';
import App from './App.js';
new Vue({ render: h => h(App) }).$mount('#app');
"""
PREACT = """import {render} from 'preact';
import {h, Counter} from './shared.js';
render(h(Counter), document.getElementById('app'));
"""
COUNTER = """import {Component, createElement as h} from 'preact-compat';
export {h};
export class Counter extends Component {
  render() {
    return h('section', null, h('main', null, 'Reforge sample'),
      h('button', {onClick: () => this.setState({clicked: true})},
        this.state.clicked ? 'Updated' : 'Start'));
  }
}
"""
CHECK = """const {chromium} = require('playwright-core');
const assert = require('node:assert/strict');
const deps = require('./package.json').dependencies;
if ((deps.react || deps.vue || deps.preact).split('.')[0] === process.env.REFORGE_FAIL_MAJOR) {
  process.exit(3);
}
(async () => {
  const browser = await chromium.launch({channel:'chrome',headless:true});
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.setContent('<div id="app"></div>');
    await page.addScriptTag({path:'dist/app.js'});
    const text = await page.locator('main').innerText({timeout:5000});
    assert.equal(text,'Reforge sample');
    const states = [];
    if (deps.preact) {
      const button = page.locator('button');
      states.push(await button.innerText({timeout:5000}));
      await button.click({timeout:5000});
      await page.getByText('Updated', {exact:true}).waitFor({timeout:5000});
      states.push(await button.innerText());
      assert.deepEqual(states, ['Start','Updated']);
    }
    assert.deepEqual(errors,[]);
    require('node:fs').writeFileSync('snapshot.json',JSON.stringify({text,chrome:browser.version(),
      ...(states.length ? {states} : {})}));
  } finally { await browser.close(); }
})().catch(e=>{console.error(e); process.exitCode=1;});
"""


def verify(work, name, deps, source, target, project_wide=False):
    vue_shared = name == "vue" and "@vue/composition-api" in deps
    api_check = source == REACT_API
    app = work / ("react-api" if api_check else "vue-shared" if vue_shared else name)
    (app / "src").mkdir(parents=True)
    entry = app / ("src/main.jsx" if name == "react" else "src/main.js")
    if project_wide:
        source = "import {check} from './service.js'; check();\n" + source
        (app / "src/api.js").write_text("export {act as perform} from 'react-dom/test-utils';\n")
        (app / "src/shared.js").write_text(
            "export {perform} from './api.js'; export {check} from './service.js';\n"
        )
        (app / "src/service.js").write_text(
            "import {perform} from './shared.js'; export function check(){"
            "if(typeof perform !== 'function') throw Error('Missing act');}\n"
        )
        (app / "tsconfig.json").write_text('{"compilerOptions":{"jsx":"react","allowJs":true}}')
    entry.write_text(source, encoding="utf8")
    if name == "preact":
        (app / "src/shared.js").write_text(COUNTER)
    if vue_shared:
        (app / "src/shared.js").write_text(
            "import {isRef} from '@vue/composition-api';\n"
            "export function label(x) { return isRef(x) ? x.value : x; }\n"
        )
        (app / "src/App.js").write_text(
            "import * as Vue from 'vue'; import {label} from './shared.js';\n"
            "export default {render(legacy){"
            "const h = typeof legacy === 'function' ? legacy : Vue.h;"
            "return h('main', label('Reforge sample'));}};"
        )
    elif name == "vue":
        (app / "src/App.js").write_text(
            "import { h } from 'vue'; export default {render(){return h('main','Reforge sample')}};"
        )
    check = CHECK
    if project_wide:
        (app / "src/admin.jsx").write_text(
            source.replace("Reforge sample", "Admin sample").replace("'app'", "'admin'"),
            encoding="utf8",
        )
        check = check.replace('<div id="app"></div>', '<div id="app"></div><div id="admin"></div>')
        check = check.replace(
            "const text = await page.locator('main')",
            """
    await page.addScriptTag({path:'dist/admin.js'});
    assert.equal(await page.locator('#admin main').innerText({timeout:5000}), 'Admin sample');
    const text = await page.locator('#app main')""",
        )
    (app / "test.cjs").write_text(check)
    pkg = dict(
        name="sample-" + name,
        private=True,
        dependencies=deps,
        devDependencies={"esbuild": "0.25.10", "playwright-core": "1.55.0"},
        scripts={
            "build": f"esbuild src/{entry.name} --bundle --jsx=automatic --outfile=dist/app.js",
            "test": "node test.cjs",
        },
    )
    if project_wide:
        pkg["scripts"]["build"] = (
            "esbuild app=src/main.jsx admin=src/admin.jsx --bundle --jsx=automatic --outdir=dist"
        )
    if api_check:
        (work / "flow.json").write_text(json.dumps(API_FLOW))
        (app / "index.cjs").write_text(
            "const bad = require('./package.json').dependencies.react.split('.')[0] "
            "=== process.env.REFORGE_FAIL_BROWSER;"
            "require('fs').writeFileSync('dist/index.html',"
            "'<div id=app></div><script>window.badRequest='+bad+'</script>"
            "<script src=/app.js></script>');"
        )
        pkg["scripts"]["build"] += " --minify && node index.cjs"
    (app / "package.json").write_text(json.dumps(pkg))
    subprocess.run(
        [
            shutil.which("npm"),
            "install",
            "--package-lock-only",
            "--ignore-scripts",
            "--no-fund",
            "--no-audit",
        ],
        cwd=app,
        check=True,
        timeout=240,
    )
    output = work / (app.name + "-out")
    args = [
        sys.executable,
        "-m",
        "automigrate.cli",
        "upgrade",
        str(app),
        "--framework",
        name,
        "--target",
        str(target),
        "--output",
        str(output),
    ]
    if project_wide:
        args.extend(["--project-wide", "--entry", "src/main.jsx", "--entry", "src/admin.jsx"])
    if name == "preact" or vue_shared:
        args.append("--project-wide")
    first = int(deps[name].split(".")[0])
    if api_check:
        args.extend(["--browser-check", str(work / "flow.json")])
    report = verify_stages(
        name, app, output, args, first, target, target, direct=True, browser_failure=api_check
    )
    if vue_shared:
        final = json.loads((output / "upgrade.json").read_bytes())[-1]
        stage = Path(final["path"])
        assert "createApp(App)" in (stage / "src/main.js").read_text()
        assert "from 'vue'" in (stage / "src/shared.js").read_text()
        assert "src/App.js" in final["affected"]
        lock = json.loads((stage / "package-lock.json").read_bytes())["packages"]
        assert "node_modules/@vue/composition-api" not in lock
        assert lock["node_modules/vue"]["version"] == "3.5.22"
        report.update(source=deps, target=lock[""]["dependencies"], affected=final["affected"])
        (work / "vue-shared-report.json").write_text(json.dumps(report, indent=2) + "\n")
    if name == "preact":
        base, final = json.loads((output / "upgrade.json").read_bytes())
        stage = Path(final["path"])
        assert (stage / "src/shared.js").read_text() == COUNTER.replace(
            "preact-compat", "preact/compat"
        )
        assert (stage / "src/main.js").read_bytes() == entry.read_bytes()
        lock = json.loads((stage / "package-lock.json").read_bytes())["packages"]
        assert "node_modules/preact-compat" not in lock
        assert lock["node_modules/preact"]["version"] == "10.26.4"
        assert "src/main.js" in final["affected"]
        report.update(
            source=deps,
            target=lock[""]["dependencies"],
            affected=final["affected"],
            states=json.loads((stage / "snapshot.json").read_bytes())["states"],
        )
        (work / "preact-report.json").write_text(json.dumps(report, indent=2) + "\n")
    if project_wide:
        base, final = json.loads((output / "upgrade.json").read_bytes())
        assert "src/service.js" in final["affected"]
        assert ["src/service.js", "src/shared.js"] in final["cycles"]
        for file in (
            "package.json",
            "package-lock.json",
            "tsconfig.json",
            "src/api.js",
            "src/main.jsx",
            "src/admin.jsx",
        ):
            original = (app / file).read_bytes()
            assert (Path(base["path"]) / file).read_bytes() == original
            assert (Path(final["path"]) / file).read_bytes() != original
        report.update(
            affected=final["affected"], cycles=final["cycles"], changes=final["migrations"]
        )
        (work / "project-wide.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf8"
        )
    print(name, "passed", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", type=Path)
    parser.add_argument(
        "--case", choices=["react", "react-api", "vue", "vue-shared", "preact", "project-wide"]
    )
    args = parser.parse_args()
    work = args.work or Path(tempfile.mkdtemp(prefix="reforge-plugins-"))
    print(work, flush=True)
    if args.case == "project-wide":
        verify(work, "react", {"react": "18.3.1", "react-dom": "18.3.1"}, REACT, 19, True)
    if args.case in (None, "react"):
        verify(work, "react", {"react": "18.3.1", "react-dom": "18.3.1"}, REACT, 19)
    if args.case in (None, "react-api"):
        verify(work, "react", {"react": "18.3.1", "react-dom": "18.3.1"}, REACT_API, 19)
    if args.case in (None, "vue"):
        verify(work, "vue", {"vue": "2.7.16"}, VUE, 3)
    if args.case in (None, "vue-shared"):
        verify(work, "vue", {"vue": "2.6.14", "@vue/composition-api": "1.7.2"}, VUE, 3)
    if args.case in (None, "preact"):
        verify(work, "preact", {"preact": "8.5.3", "preact-compat": "3.19.0"}, PREACT, 10)
