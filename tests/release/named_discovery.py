"""Freeze local model proposals before replay. Only controlled examples run in Chrome."""

import argparse
import json
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from automigrate.analysis.index import CompilerParser
from automigrate.rules.import_plan import inspect_files
from automigrate.rules.named_discovery import discover_named, scope

from .learning_benchmark import PACKAGES
from .real_world import HERE
from .upstream_coverage import sources

EXAMPLES = {
    "react": """import React from 'react';
import {act as perform} from 'react-dom/test-utils';
perform(()=>{window.result=React.isValidElement(React.createElement('span'))?42:0});""",
    "vue": """import {defineComponent, nextTick} from '@vue/composition-api';
const C=defineComponent({name:'Probe'});
nextTick(()=>{window.result=C.name==='Probe'?42:0});""",
    "preact": """import {createElement,cloneElement as clone} from 'preact-compat';
const el=clone(createElement('div',{id:'old'}),{id:'new'});
const root=document.createElement('div');
mount.render(el,root);
window.result=root.firstElementChild.id==='new'?42:0;""",
}


def generate(work, model):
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
    root = work / "before"
    rules = {}
    profiles = {}
    for framework, text in EXAMPLES.items():
        name = framework + ".js"
        (root / name).write_text(text)
        facts = scope(framework)
        result = discover_named(framework, root, model=model)
        if name not in result["previews"]:
            raise ValueError(f"{framework} proposal failed: {result.get('reason')}")
        candidate = result["candidate"]
        rules[framework] = candidate
        (work / (framework + ".json")).write_text(json.dumps(candidate))
        symbols = candidate["rule"]["symbols"]
        output = inspect_files(framework, {name: text}, named_symbols=symbols)[name]["output"]
        assert output == text.replace(facts["host"], facts["destination"])
        (work / "after" / name).write_text(output)
        profiles[framework] = dict(
            host=facts["host"], destination=facts["destination"], values=symbols
        )
        if framework == "vue":
            (root / name).write_text(
                "import Vue from 'vue'; import api from '@vue/composition-api'; Vue.use(api);\n"
                + text
            )
        if framework == "preact":
            for side, body, key in (("before", text, "host"), ("after", output, "destination")):
                (work / side / name).write_text(f"const mount=require('{facts[key]}');\n" + body)
    (work / "checks.json").write_text(
        json.dumps(dict(profiles=profiles, examples=[f + ".js" for f in EXAMPLES]))
    )
    chrome = json.loads(
        subprocess.check_output(
            ["node", HERE / "import_forms.cjs", CompilerParser().root.resolve(), work], timeout=120
        )
    )
    return rules, chrome


def check(work, pin):
    f = pin["framework"]
    host = scope(f)["host"]
    project = pin["repo"], pin["tag"], pin["sha256"]
    with TemporaryDirectory(dir=work) as folder:
        root = Path(folder)
        for package in PACKAGES["before"]:
            dep = package.rsplit("@", 1)[0]
            target = root / "node_modules" / dep / "package.json"
            target.parent.mkdir(parents=True)
            shutil.copyfile(work / "before" / "node_modules" / dep / "package.json", target)
        names = {}
        scanned = 0
        for name, text in sources(f, project):
            scanned += 1
            if host not in text:
                continue
            key = str(scanned) + "".join(Path(name).suffixes)
            names[key] = name
            (root / key).write_bytes(text.encode())
        report = discover_named(f, root, candidate=work / (f + ".json"))
        if "reason" in report:
            raise ValueError(report["reason"])
        return dict(
            **pin,
            scanned=scanned,
            matched=len(names),
            recovered=[names[k] for k in report["previews"]],
            confidence=report.get("confidence"),
            review={names[k]: v for k, v in report["review"].items()},
            unchanged_or_baseline=len(names) - len(report["review"]) - len(report["previews"]),
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen2.5-coder:3b")
    args = parser.parse_args()
    with TemporaryDirectory() as temp:
        work = Path(temp)
        rules, chrome = generate(work, args.model)
        projects = []
        for pin in json.loads((HERE / "discovery-pins.json").read_bytes()):
            result = check(work, pin)
            print(pin["repo"], result["matched"], len(result["recovered"]), flush=True)
            projects.append(result)
    report = dict(model=args.model, candidates=rules, controlled=chrome, projects=projects)
    (HERE / "named-discovery.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
