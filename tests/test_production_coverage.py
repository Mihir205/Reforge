import json
import os
from collections import Counter

import pytest

from automigrate.rules.import_plan import inspect_files
from tests.release.production_coverage import HERE, category
from tests.release.validation import inspect


@pytest.mark.skipif(os.getenv("REFORGE_BROWSER_TESTS") != "1", reason="Requires Chrome")
def test_checkbox_in_browser():
    from automigrate.rules.browser import MAIN, _render

    before = '<input type="checkbox" *ngIf="visible" data-check="checkbox" [checked]="visible">'
    after = inspect("angular", {"input.html": before})["input.html"]["output"]
    assert after.startswith("@if (visible)")
    assert _render(MAIN, before, after)["browser_states"] == 3


def test_development_replay():
    baseline = json.loads((HERE / "coverage-baseline.json").read_bytes())
    result = json.loads((HERE / "coverage-replay.json").read_bytes())
    assert len(baseline) == len(result["projects"]) == 32
    groups = Counter()
    previous = 0
    for old in baseline:
        assert old["pin"]["held_out"] is False
        queue = result["projects"][old["pin"]["repo"]]
        assert not set(queue).intersection(old["changed_files"])
        assert len(queue) + len(old["changed_files"]) == old["matched"]
        previous += len(old["changed_files"])
        groups.update(queue.values())
    assert groups == result["groups"] and groups.total() == 344
    totals = result["totals"]
    assert totals["previous"] == previous == 345
    assert totals["previews"] == previous + groups["new preview"] >= 350
    assert totals["remaining"] == groups.total() - groups["new preview"]
    assert totals["repeat_edits"] == 0 and totals["exact_checks"] >= 47


def test_review_accounting():
    old = json.loads((HERE / "review-baseline.json").read_bytes())
    report = json.loads((HERE / "production-coverage.json").read_bytes())
    pins = json.loads((HERE / "validation-pins.json").read_bytes())
    counts = {}
    groups = Counter()
    assert set(old) == set(report["projects"]) == {p["repo"] for p in pins}
    for pin in pins:
        repo = pin["repo"]
        framework = pin["framework"]
        baseline = old[repo]
        assert baseline["sha256"] == pin["sha256"]
        files = report["projects"][repo]
        assert files.keys() == baseline["review"].keys()
        count = counts.setdefault(framework, Counter())
        count["previous"] += baseline["matched"] - len(files)
        for name, item in files.items():
            group = category(framework, name, baseline["review"][name])
            assert group == item["group"]
            groups[group] += 1
            assert item["status"] in ("preview", "review")
            if group in ("archived", "unconfirmed text match"):
                assert item["status"] == "review"
            count["reviewed"] += 1
            count["recovered" if item["status"] == "preview" else "remaining"] += 1
    assert groups == report["groups"] and groups.total() == 323
    for framework, total in counts.items():
        assert total == Counter(report["summary"][framework])


def test_void_elements():
    files = {
        "ok.html": '<input type="checkbox" *ngIf="ready" [checked]="value">',
        "async.html": '<input *ngIf="source | async">',
        "else.html": '<input *ngIf="ok; else other">',
        "broken.html": '<div *ngIf="ok">',
    }
    results = inspect("angular", files)
    assert (
        results["ok.html"]["output"] == '@if (ready) { <input type="checkbox" [checked]="value"> }'
    )
    for name in ("async.html", "else.html", "broken.html"):
        assert results[name]["output"] == files[name]


@pytest.mark.parametrize(
    "framework,destination,host,symbol",
    [
        ("react", "react", "react-dom/test-utils", "act"),
        ("preact", "preact/compat", "preact-compat", "createElement"),
        ("vue", "vue", "@vue/composition-api", "ref"),
    ],
)
def test_namespace_imports(framework, destination, host, symbol):
    source = (
        f"import * as lib from '{destination}';\nimport {{ {symbol} as fn }} from '{host}'; fn();"
    )
    files = {
        "ok.ts": source,
        "collision.ts": source.replace("as fn", "as lib"),
        "unknown.ts": source.replace("{ " + symbol + " as", "{ other as"),
        "type.ts": source.replace("import *", "import type *"),
    }
    rows = inspect_files(framework, files)
    assert rows["ok.ts"]["output"] == source.replace(host, destination)
    for name in ("collision.ts", "unknown.ts", "type.ts"):
        assert "reason" in rows[name]


def test_preact_brackets():
    prefix = "import * as P from 'preact-compat'; "
    cases = [
        "P['createElement']('p')",
        "P[key]()",
        "P['DOM']()",
        "P['createElement']=x",
        "use(P['Component'])",
    ]
    rows = inspect_files("preact", {f"{i}.js": prefix + case for i, case in enumerate(cases)})
    assert rows.pop("0.js")["output"] == (prefix + cases[0]).replace(
        "preact-compat", "preact/compat"
    )
    assert all("reason" in row for row in rows.values())
