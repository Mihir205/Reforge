"""Opt-in npm + Chrome smoke test for both staged upgrade plugins."""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REACT = """import React from 'react';
import ReactDOM from 'react-dom';
function App() { return <main>Reforge sample</main>; }
ReactDOM.render(<App/>, document.getElementById('app'));
"""
VUE = """import Vue from 'vue';
import App from './App.js';
new Vue({ render: h => h(App) }).$mount('#app');
"""
CHECK = """const {chromium} = require('playwright-core');
const assert = require('node:assert/strict');
(async () => {
  const browser = await chromium.launch({channel:'chrome',headless:true});
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.setContent('<div id="app"></div>');
    await page.addScriptTag({path:'dist/app.js'});
    assert.equal(await page.locator('main').innerText({timeout:5000}),'Reforge sample');
    assert.deepEqual(errors,[]);
  } finally { await browser.close(); }
})().catch(e=>{console.error(e); process.exitCode=1;});
"""


def verify(work, name, deps, source, target):
    app = work / name
    (app / "src").mkdir(parents=True)
    entry = app / ("src/main.jsx" if name == "react" else "src/main.js")
    entry.write_text(source, encoding="utf8")
    if name == "vue":
        (app / "src/App.js").write_text(
            "import { h } from 'vue'; export default {render(){return h('main','Reforge sample')}};"
        )
    (app / "test.cjs").write_text(CHECK)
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
    output = work / (name + "-out")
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
    subprocess.run([*args, "--dry-run"], check=True, timeout=60)
    assert not output.exists()
    subprocess.run(args, check=True, timeout=1200)
    rows = json.loads((output / "upgrade.json").read_bytes())
    assert [r["major"] for r in rows] == [target - 1, target]
    assert rows[-1]["migrations"]
    assert entry.read_text(encoding="utf8") == source
    print(name, "passed", flush=True)


if __name__ == "__main__":
    work = Path(tempfile.mkdtemp(prefix="reforge-plugins-"))
    print(work, flush=True)
    verify(work, "react", {"react": "18.3.1", "react-dom": "18.3.1"}, REACT, 19)
    verify(work, "vue", {"vue": "2.7.16"}, VUE, 3)
