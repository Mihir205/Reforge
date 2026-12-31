"""Replay fixed source matches, then run only controlled code in Chrome."""

import json
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from automigrate.analysis.index import CompilerParser
from automigrate.frameworks import PROFILES
from automigrate.rules.import_plan import MOVES, inspect_files

from .learning_benchmark import EXPECTED_MODULES, PACKAGES
from .real_world import EXTRA, HERE, REPORT
from .upstream_coverage import sources

EXAMPLES = {
    "react_existing.js": """import * as React from 'react';
import {act as run} from 'react-dom/test-utils';
run(()=>{window.result=React.isValidElement(React.createElement('p'))?42:0});""",
    "vue_existing.js": """import * as Vue from 'vue';
import {isRef} from '@vue/composition-api';
window.result=Vue.version && !isRef(1)?42:0;""",
    "preact_literal.js": """import * as compat from 'preact-compat';
window.result=compat['isValidElement'](compat['createElement']('i',null))?42:0;""",
    "react_namespace.js": """import * as utils from 'react-dom/test-utils';
utils.act(()=>{window.result=42});""",
    "react_destructure.js": """const {act: run}=require('react-dom/test-utils');
run(()=>{window.result=42});""",
    "vue_tick.ts": """import Vue from 'vue';
import {ref, Ref as Box, computed} from '@vue/composition-api';
declare global { interface Window { result: number } }
const n: Box<number>=ref(41);
const x=computed(()=>n.value+1);
Vue.nextTick(()=>{window.result=x.value});""",
    "preact_mixed.js": """import P, {createElement as h} from 'preact-compat';
window.result=P.isValidElement(h('span',null))?42:0;""",
    "preact_dynamic.js": """(async()=>{
const {createElement:h, isValidElement:valid}=await import('preact-compat');
window.result=valid(h('b',null))?42:0;})();""",
    "preact_member.js": """const unmount=require('preact-compat').unmountComponentAtNode;
const root=document.createElement('div');
mount.render(mount.createElement('div',null,'ok'),root);
unmount(root);window.result=root.textContent===''?42:0;""",
}


def expected_source(framework, source):
    """Independent expected edits specific to the pinned examples."""
    expected = source.replace(MOVES[framework]["host"], EXPECTED_MODULES[framework])
    if framework == "vue":
        expected = re.sub(r"\bRef\b", "type Ref", expected, count=1)
        if "Vue.nextTick(" in source:
            expected = expected.replace("import Vue from 'vue'", "")
            expected = re.sub(r"import \{(?=[^}\n]*\} from 'vue')", "import { nextTick,", expected)
            expected = expected.replace("Vue.nextTick(", "nextTick(")
    return expected


def corpus():
    data = json.loads(REPORT.read_text())
    results = {}
    for group, projects in data.items():
        for framework, summary in projects.items():
            if framework not in MOVES:
                continue
            archive = dict(sources(framework, EXTRA if group == "expansion" else None))
            inputs = {name: archive[name] for name in summary["files"]}
            rows = inspect_files(framework, inputs)
            for name, row in rows.items():
                output = row.pop("output", None)
                if output is not None and output != expected_source(framework, inputs[name]):
                    raise ValueError(f"Unexpected source change in {name}")
                if not row:
                    raise ValueError("Unclassified source file")
            results[summary["repository"]] = dict(
                framework=framework,
                tag=summary["tag"],
                files=rows,
                changed=sum("kind" in r for r in rows.values()),
                matched=len(rows),
            )
    return results


def browser(work):
    profiles = {
        name: dict(move, destination=PROFILES[name].destination) for name, move in MOVES.items()
    }
    for name, source in EXAMPLES.items():
        framework = name.split("_")[0]
        result = inspect_files(framework, {name: source})[name]
        if "output" not in result:
            raise ValueError(f"{name}: {result}")
        for side, text in [("before", source), ("after", result["output"])]:
            if name == "vue_tick.ts" and side == "before":
                text = "import plugin from '@vue/composition-api';Vue.use(plugin);\n" + text
            if name == "preact_member.js":
                mod = profiles[framework]["host" if side == "before" else "destination"]
                text = f"const mount=require('{mod}');\n" + text
            (work / side / name).write_text(text, encoding="utf8")
    config = dict(profiles=profiles, examples=list(EXAMPLES))
    (work / "checks.json").write_text(json.dumps(config))
    root = CompilerParser().root.resolve()
    for side in ("before", "after"):
        subprocess.run(
            [
                "node",
                root / "node_modules/typescript/bin/tsc",
                "--noEmit",
                "--strict",
                "--skipLibCheck",
                "--moduleResolution",
                "node",
                "--target",
                "ES2020",
                "vue_tick.ts",
            ],
            cwd=work / side,
            check=True,
            timeout=60,
        )
    return json.loads(
        subprocess.check_output(["node", HERE / "import_forms.cjs", root, work], timeout=120)
    )


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        work = Path(temp)
        for side, packages in PACKAGES.items():
            (work / side).mkdir()
            subprocess.run(
                [
                    shutil.which("npm"),
                    "install",
                    "--prefix",
                    work / side,
                    "--ignore-scripts",
                    "--strict-peer-deps",
                    "--no-fund",
                    "--no-audit",
                    *packages,
                ],
                check=True,
                timeout=180,
            )
        results = dict(projects=corpus(), controlled=browser(work))
    (HERE / "import-forms.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf8")
