"""Exercise the bounded edit on independent examples before enabling approval."""

import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from automigrate.adapters.registry import get_adapter
from automigrate.analysis.index import CompilerParser
from .learn import compare
from .registry import check_conflicts


def validate(db, candidate):
    check_conflicts(db, candidate)
    if candidate.migration == "rename_call":
        from .calls import validate as validate_call
        if hasattr(candidate, "proposal"):
            from .assisted import check_proposal
            check_proposal(candidate)
        return validate_call(candidate)
    if candidate.migration == "move_import":
        from .imports import validate as validate_import
        return validate_import(candidate)
    if candidate.migration == "signal_inputs":
        from .signal import infer
        if infer(candidate.examples) != candidate.host:
            raise ValueError("Signal host scope differs from training data")
        return {"schema": True, "examples": len(candidate.examples)}
    facts = compare(candidate.examples, candidate.negatives)
    if ("alias" in facts[0]) != ("alias" in candidate.captures):
        raise ValueError("Alias scope differs from training examples")
    if candidate.host != "*" and any(f["host"] != candidate.host for f in facts):
        raise ValueError("Candidate scope excludes a training example")
    return {"schema": True, "examples": len(facts), "negatives": len(candidate.negatives)}


def compile_fixture(template, *, signal_script=None):
    """Compile only our controlled held-out fixture. Never run model-provided tests."""
    root = CompilerParser().root.resolve()
    modules = root / "node_modules"
    compiler = modules / "@angular/compiler-cli/bundles/src/bin/ngc.js"
    version = json.loads((modules / "@angular/core/package.json").read_text())["version"]
    if version != "20.3.0" or not compiler.is_file():
        raise ValueError("Install the Angular 20.3.0 baseline fixture with npm ci")
    cache = root / ".reforge"
    cache.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=cache) as temp:
        folder = Path(temp)
        (folder / "package.json").write_text('{"type":"module"}')
        (folder / "tsconfig.json").write_text(json.dumps({
            "compilerOptions": {"target": "ES2022", "module": "NodeNext", "strict": True,
                                "experimentalDecorators": True},
            "angularCompilerOptions": {"strictTemplates": True}, "files": ["check.ts"],
        }))
        (folder / "check.html").write_text(template, encoding="utf-8")
        (folder / "check.ts").write_text("""
import {Component, inject, InjectionToken} from '@angular/core';
export const VISIBLE = new InjectionToken<boolean>('visible');
@Component({selector:'check-root', templateUrl:'./check.html'})
export class Check {
  visible = inject(VISIBLE);
  label = 'Apricot';
}
""")
        assertions = """
  assert.equal(html.includes('data-rule="held-out"'), visible);
  assert.equal(html.includes('<strong>Apricot</strong>'), visible);
"""
        if signal_script is not None:
            assertions = "  assert.ok(html.includes(visible ? '>Pear<' : '>Peach<'));"
        (folder / "render.mjs").write_text("""
import 'zone.js/node';
import '@angular/compiler';
import { bootstrapApplication } from '@angular/platform-browser';
import { provideServerRendering, renderApplication } from '@angular/platform-server';
import assert from 'node:assert/strict';
import { Check, VISIBLE } from './check.js';
for (const visible of [true, false]) {
  const html = await renderApplication(
    context => bootstrapApplication(Check, {
      providers: [provideServerRendering(), {provide: VISIBLE, useValue: visible}]
    }, context), {document:'<check-root></check-root>', url:'/'});
""" + assertions + """
}
""")
        if signal_script is not None:
            # Only the independently constructed fixture reaches ngc and the renderer.
            (folder / "card.html").write_text(template, encoding="utf-8")
            (folder / "check.ts").write_text(signal_script + """
import {inject, InjectionToken} from '@angular/core';
export const VISIBLE = new InjectionToken<boolean>('visible');
@Component({selector:'check-root', imports:[Card],
 template: '<app-card [fruitName]="visible ? first : second" />'})
export class Check {
  visible = inject(VISIBLE);
  first = 'Pear';
  second = 'Peach';
}
""", encoding="utf-8")
        for script in (compiler, folder / "render.mjs"):
            result = subprocess.run(["node", str(script)], cwd=folder, capture_output=True,
                                    encoding="utf-8", timeout=90)
            if result.returncode:
                raise ValueError(f"{script.name} failed: {(result.stderr or result.stdout)[:1200]}")


def exercise(db, candidate):
    checks = validate(db, candidate)
    if candidate.migration == "rename_call":
        from .calls import exercise as test_call
        return test_call(candidate, checks)
    if candidate.migration == "move_import":
        from .imports import exercise as test_import
        return test_import(candidate, checks)
    if candidate.migration == "signal_inputs":
        from .signal import exercise as test_signal
        return test_signal(candidate, checks)
    transform = get_adapter(candidate.framework).apply_candidate
    for pair in candidate.examples:
        output = transform(candidate, pair.before)
        if output == pair.before or transform(candidate, output) != output:
            raise ValueError("A training case failed matching or idempotence")

    tag = "section" if candidate.host == "*" else candidate.host
    if not re.fullmatch("div|section|article|aside|span|p|main|li|header|footer|b|i|strong|h[1-6]", tag):
        raise ValueError("No controlled render fixture for this host")
    alias = "alias" in candidate.captures
    body = "<strong>{{ fruit }}</strong>" if alias else "<strong>{{ label }}</strong>"
    condition = "visible && label as fruit" if alias else "visible"
    header = "visible && label; as fruit" if alias else "visible"
    source = f'<{tag} data-rule="held-out" *ngIf="{condition}">{body}</{tag}>'
    expected = f'@if ({header}) {{ <{tag} data-rule="held-out">{body}</{tag}> }}'
    if any(e.before.strip() == source for e in candidate.examples):
        raise ValueError("Held-out example overlaps training data")
    output = transform(candidate, source)
    if output != expected or transform(candidate, output) != output:
        raise ValueError("Held-out output or idempotence mismatch")
    excluded = "value" if alias else "value as item"
    negatives = [*candidate.negatives, f'<{tag} *ngIf="{excluded}">item</{tag}>',
                 f'<{tag} *ngIf="visible; else other">Text</{tag}>',
                 f'<{tag} *ngIf="stream | async">Text</{tag}>']
    if candidate.host != "*":
        other = "aside" if tag != "aside" else "span"
        negatives.append(f'<{other} *ngIf="visible">Other</{other}>')
    if any(transform(candidate, text) != text for text in negatives):
        raise ValueError("Rule modified a negative case")
    compile_fixture(output)
    return dict(checks, held_out=1, negatives=len(negatives), idempotent=True,
                compiled=True, render_states=2)
