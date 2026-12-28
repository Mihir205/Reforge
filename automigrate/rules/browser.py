"""Compile and compare a controlled template before and after a candidate edit."""

import json
import subprocess
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from automigrate.adapters.registry import get_adapter
from automigrate.analysis.index import CompilerParser

HOSTS = {"div", "p", "span", "section", "article"}

MAIN = """
import 'zone.js';
import '@angular/compiler';
import {Component} from '@angular/core';
import {NgIf} from '@angular/common';
import {bootstrapApplication} from '@angular/platform-browser';

@Component({selector:'check-root', imports:[NgIf], templateUrl:'./before.html'})
class Before {visible = true; label = 'Apricot';}
@Component({selector:'check-root', templateUrl:'./after.html'})
class After {visible = true; label = 'Apricot';}
bootstrapApplication((window as any).variant === 'before' ? Before : After);
"""


def compare_browser(rule):
    if rule.host not in HOSTS:
        raise ValueError("No controlled fixture for this tag")
    tag = rule.host
    element = f'<{tag} data-check="host">' + "{{ label }}" + f"</{tag}>"
    before = element.replace("data-check", '*ngIf="visible" data-check')
    expected = "@if (visible) { " + element + " }"
    if "alias" in rule.captures:
        element = element.replace("{{ label }}", '<b *ngIf="visible">{{ fruit }}</b>')
        before = element.replace("data-check", '*ngIf="visible && label as fruit" data-check')
        expected = "@if (visible && label; as fruit) { " + element + " }"
    transform = get_adapter(rule.framework).apply_candidate
    after = transform(rule, before)
    if after != expected or transform(rule, after) != after:
        raise ValueError("Unexpected browser fixture edit")
    main = MAIN
    if "alias" in rule.captures:
        main = main.replace("templateUrl:'./after.html'",
                            "imports:[NgIf], templateUrl:'./after.html'")
    return _render(main, before, after)


def compare_nested(rule):
    """Compile only controlled templates, never the user's training examples."""
    from automigrate.adapters.angular.parser import analyze, conditional_preview

    before = (
        '<section *ngIf="visible"><div *ngFor="let row of [label]">'
        '<p *ngIf="row" data-check="host">{{row}}</p></div></section>'
        '<span *ngIf="!visible">Hidden</span>'
        '<em *ngIf="visible && label as fruit; else missing">{{fruit}}</em>'
        '<ng-template #missing>Missing {{label}}</ng-template>'
    )
    result = conditional_preview(rule, before)
    if len(result["applied"]) != 3:
        raise ValueError("Expected three plain conditional matches")
    after = analyze(result["output"])["output"]
    if "@else" not in after or "@for" not in after or analyze(after)["output"] != after:
        raise ValueError("Nested loop or fallback failed")
    main = MAIN.replace("import {NgIf}", "import {NgIf, NgFor}").replace(
        "imports:[NgIf]", "imports:[NgIf, NgFor]"
    )
    return _render(main, before, after)


def _render(main, before, after):
    root = CompilerParser().root.resolve()
    compiler = root / "node_modules/@angular/compiler-cli/bundles/src/bin/ngc.js"
    cache = root / ".reforge"
    cache.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=cache) as temp:
        folder = Path(temp)
        (folder / "package.json").write_text('{"type":"module"}')
        options = dict(
            target="ES2022",
            module="NodeNext",
            strict=True,
            experimentalDecorators=True,
            skipLibCheck=True,
        )
        (folder / "tsconfig.json").write_text(
            json.dumps(
                dict(
                    compilerOptions=options,
                    angularCompilerOptions=dict(strictTemplates=True),
                    files=["main.ts"],
                )
            )
        )
        (folder / "main.ts").write_text(main)
        for name, body in (("before", before), ("after", after)):
            (folder / f"{name}.html").write_text(
                '<button (click)="visible = !visible">Toggle</button>'
                + body
                + "<aside>Unchanged</aside>"
            )
        for script in (compiler, Path(__file__).with_name("browser.mjs")):
            proc = subprocess.run(
                ["node", str(script)],
                cwd=folder,
                timeout=90,
                capture_output=True,
                encoding="utf8",
                errors="replace",
            )
            if proc.returncode:
                raise ValueError(f"{script.name} failed: " + (proc.stderr or proc.stdout)[:900])
        data = json.loads(proc.stdout)
        if not data.get("browser") or len(data.get("states", [])) != 3:
            raise ValueError("Incomplete browser comparison")
        return dict(
            chrome=data["browser"],
            browser_states=3,
            snapshot=sha256(proc.stdout.encode()).hexdigest(),
        )
