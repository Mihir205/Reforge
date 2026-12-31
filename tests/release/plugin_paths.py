"""Opt-in npm + Chrome smoke test for both staged upgrade plugins."""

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
VUE = """import Vue from 'vue';
import App from './App.js';
new Vue({ render: h => h(App) }).$mount('#app');
"""
CHECK = """const {chromium} = require('playwright-core');
const assert = require('node:assert/strict');
const deps = require('./package.json').dependencies;
if ((deps.react || deps.vue).split('.')[0] === process.env.REFORGE_FAIL_MAJOR) {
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
    assert.deepEqual(errors,[]);
    require('node:fs').writeFileSync('snapshot.json',JSON.stringify({text,chrome:browser.version()}));
  } finally { await browser.close(); }
})().catch(e=>{console.error(e); process.exitCode=1;});
"""


def verify(work, name, deps, source, target, project_wide=False):
    app = work / name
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
    if name == "vue":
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
    if project_wide:
        args.extend(["--project-wide", "--entry", "src/main.jsx", "--entry", "src/admin.jsx"])
    report = verify_stages(name, app, output, args, target - 1, target, target)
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
    parser.add_argument("--case", choices=["react", "vue", "project-wide"])
    args = parser.parse_args()
    work = args.work or Path(tempfile.mkdtemp(prefix="reforge-plugins-"))
    print(work, flush=True)
    if args.case == "project-wide":
        verify(work, "react", {"react": "18.3.1", "react-dom": "18.3.1"}, REACT, 19, True)
    if args.case in (None, "react"):
        verify(work, "react", {"react": "18.3.1", "react-dom": "18.3.1"}, REACT, 19)
    if args.case in (None, "vue"):
        verify(work, "vue", {"vue": "2.7.16"}, VUE, 3)
