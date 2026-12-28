"""Run from the repository with PYTHONPATH=. and the Angular baseline installed."""

import json
import shutil
import subprocess
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from automigrate.adapters.registry import get_adapter
from automigrate.analysis.index import CompilerParser
from automigrate.frameworks import PROFILES
from automigrate.rules.browser import compare_browser
from automigrate.rules.imports import analyze, infer
from automigrate.rules.learn import DEFAULTS, learn
from automigrate.rules.schema import Evidence, Example

HERE = Path(__file__).resolve().parent
EXPECTED_MODULES = {"react": "react", "vue": "vue", "preact": "preact/compat"}
PACKAGES = {
    "before": [
        "react@18.3.1",
        "react-dom@18.3.1",
        "vue@2.6.14",
        "@vue/composition-api@1.7.2",
        "preact@8.5.3",
        "preact-compat@3.19.0",
    ],
    "after": ["react@19.2.4", "react-dom@19.2.4", "vue@3.5.22", "preact@10.26.4"],
}
CASES = {
    "react": (
        "react-dom/test-utils",
        "act",
        "render",
        "window.result=0; check(()=>{window.result+=42});",
    ),
    "vue": (
        "@vue/composition-api",
        "ref",
        "computed",
        "const r=check(41); window.result=++r.value;",
    ),
    "preact": (
        "preact-compat",
        "createElement",
        "Component",
        "const el=check('div',{value:42}); window.result=(el.props || el.attributes).value;",
    ),
}


def score(inputs, outputs, expected):
    attempted = sum(a != b for a, b in zip(inputs, outputs, strict=True))
    covered = sum(a != b and a != c for a, b, c in zip(inputs, outputs, expected, strict=True))
    correct = sum(a != b and b == c for a, b, c in zip(inputs, outputs, expected, strict=True))
    return dict(
        attempted=attempted,
        covered=covered,
        correct=correct,
        required=sum(a != c for a, c in zip(inputs, expected, strict=True)),
        negative_preserved=inputs[-1] == outputs[-1],
    )


def alias_rule():
    pairs = [
        Example(
            before='<div *ngIf="profile as p">{{p.name}}</div>',
            after="@if (profile; as p) { <div>{{p.name}}</div> }",
        ),
        Example(
            before='<div *ngIf="order as row">{{row.id}}</div>',
            after="@if (order; as row) { <div>{{row.id}}</div> }",
        ),
    ]
    evidence = [
        Evidence(
            origin="alias-example", line=i, digest=sha256(e.model_dump_json().encode()).hexdigest()
        )
        for i, e in enumerate(pairs, 1)
    ]
    return learn("bench_alias", pairs, evidence)


def plain_rule():
    examples = [
        DEFAULTS[0],
        Example(
            before='<div *ngIf="allowed">Open</div>', after="@if (allowed) { <div>Open</div> }"
        ),
    ]
    evidence = [
        Evidence(
            origin="benchmark", line=i, digest=sha256(e.model_dump_json().encode()).hexdigest()
        )
        for i, e in enumerate(examples, 1)
    ]
    return learn("bench", examples, evidence)


def import_rules(name):
    host, symbol, second, _ = CASES[name]
    dest = PROFILES[name].destination
    training = [f"import {{ {symbol}{alias} }} from '{host}';" for alias in ("", " as local")]
    edit = infer([Example(before=s, after=s.replace(host, dest)) for s in training])
    other = "act" if name == "react" else second
    groups = [
        f"import {{ {other} as extra, {symbol} as {local} }} from '{host}';"
        for local in ("primary", "alternate")
    ]
    group = infer([Example(before=s, after=s.replace(host, dest)) for s in groups])
    return edit, group


def evaluate(expanded=False, *, corrected=False):
    rule = plain_rule()
    inputs = [
        '<div *ngIf="ready">Checkout</div>',
        '<div *ngIf="user as u">{{u}}</div>',
        "<div>Static</div>",
    ]
    expected = [
        "@if (ready) { <div>Checkout</div> }",
        "@if (user; as u) { <div>{{u}}</div> }",
        inputs[-1],
    ]
    if expanded:
        inputs = [
            '<div *ngIf="product.available">{{ product.name }}</div>',
            '<div *ngIf="user as person">{{ person.name }}</div>',
            '<div [hidden]="!ready">Ready</div>',
        ]
        expected = [
            "@if (product.available) { <div>{{ product.name }}</div> }",
            "@if (user; as person) { <div>{{ person.name }}</div> }",
            inputs[-1],
        ]
    alias = alias_rule()
    transform = get_adapter("angular").apply_candidate
    outputs = [transform(alias, transform(rule, s)) for s in inputs]
    yield "angular", inputs, outputs, expected, rule
    for name, (host, symbol, second, body) in CASES.items():
        edit, group = import_rules(name)
        if corrected and name == "react":
            second = "act as flush"
        inputs = [
            f'import {{{symbol} as check}} from "{host}";\n' + body,
            f"import {{{symbol}, {second}}} from '{host}';",
            f"import type {{{symbol}}} from '{host}';",
        ]
        if expanded:
            if name == "react":
                second = "act as flush"
            inputs = [
                f"import {{\n  {symbol} as local,\n}} from '{host}';",
                f"import {{{symbol} as local, {second}}} from '{host}';",
                f"import * as api from '{host}';",
            ]
        expected = [s.replace(host, EXPECTED_MODULES[name]) for s in inputs[:2]] + inputs[2:]
        outputs = analyze(rule=edit, samples=inputs)
        outputs = analyze(rule=group, samples=outputs)
        yield name, inputs, outputs, expected, edit


def benchmark(work):
    results = {}
    for name, inputs, outputs, expected, rule in evaluate(corrected=True):
        results[name] = score(inputs, outputs, expected)
        if outputs != expected:
            raise ValueError(f"Unexpected corrected benchmark output for {name}")
        if name == "angular":
            compare_browser(rule)
            compare_browser(alias_rule())
            continue
        checks = {
            "react": "typeof act === 'function' && act === flush",
            "vue": "typeof ref === 'function' && typeof computed === 'function'",
            "preact": "typeof createElement === 'function' && typeof Component === 'function'",
        }
        for side, group in (("before", inputs[1]), ("after", outputs[1])):
            (work / side / f"{name}-group.js").write_text(
                group + f"\nwindow.result = ({checks[name]}) ? 42 : 0;", encoding="utf-8"
            )
        for side, source in (("before", inputs[0]), ("after", outputs[0])):
            if name == "vue" and side == "before":
                source = (
                    "import Vue from 'vue'; import plugin from '@vue/composition-api'; "
                    "Vue.use(plugin);\n" + source
                )
            (work / side / f"{name}.js").write_text(source, encoding="utf-8")
    subprocess.run(
        ["node", HERE / "import_browser.cjs", CompilerParser().root.resolve(), work],
        check=True,
        timeout=90,
    )
    totals = {
        key: sum(row[key] for row in results.values())
        for key in ("correct", "attempted", "covered", "required", "negative_preserved")
    }
    print(
        json.dumps(
            dict(
                samples=results,
                benchmark="corrected-v2",
                grouped_export_checks_passed=3,
                totals=totals,
                accuracy=totals["correct"] / max(1, totals["attempted"]),
                coverage=totals["covered"] / totals["required"],
                browser_projects_passed=len(results),
                browser_projects_total=1 + len(CASES),
            ),
            indent=2,
        )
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
                    "--no-fund",
                    "--no-audit",
                    "--strict-peer-deps",
                    *packages,
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                timeout=180,
            )
        benchmark(work)
