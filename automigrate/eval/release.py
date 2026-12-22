"""Reproduce synthetic project benchmarks without modifying a checkout."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from automigrate.analysis.graph import build_graph
from automigrate.knowledge.search import search
from automigrate.knowledge.store import bundled, database
from automigrate.rules.learn import DEFAULTS, compare, inspect_pairs, learn, propose
from automigrate.rules.registry import registry
from automigrate.rules.schema import Evidence
from automigrate.rules.validation import exercise


def benchmark(root, size):
    expected = set()
    positive = set()
    sources = {}
    (root / "package.json").write_text('{"dependencies":{"@angular/core":"20.3.0"}}')
    for i in range(size):
        name = f"card{i}"
        script, template = name + ".ts", name + ".html"
        expected.add((script, template, "USES_TEMPLATE"))
        text = 'import {Component} from "@angular/core";\n'
        if i:
            previous = f"card{i-1}"
            text += f'import {{Card{i-1}}} from "./{previous}";\n'
            expected.add((script, previous + ".ts", "IMPORTS"))
        text += (f'@Component({{selector:"app-card-{i}",templateUrl:"./{template}"}})\n'
                 f'export class Card{i} {{ visible = true; }}')
        (root / script).write_text(text)
        if i % 2 == 0:
            positive.add(template)
        expression = "visible" if i % 2 == 0 else "visible as alias"
        sources[template] = f'<div *ngIf="{expression}">Card {i}</div>'
        (root / template).write_text(sources[template])
    start = perf_counter()
    graph = build_graph(root)
    full = perf_counter() - start
    (root / "card0.html").write_text(sources["card0.html"].replace("Card", "Entry"))
    start = perf_counter()
    updated = build_graph(root)
    incremental = perf_counter() - start
    edges = {(e["source"], e["target"], e["kind"]) for e in graph["edges"]
             if e["kind"] in ("IMPORTS", "USES_TEMPLATE")}
    facts = inspect_pairs([dict(before=text, after="") for text in sources.values()])
    matches = {k for k, f in zip(sources, facts, strict=True) if f.get("eligible")}
    print(json.dumps(dict(components=size, files=[len(graph["files"]), size*2],
                          dependencies=[len(edges & expected), len(expected)], extra=len(edges-expected),
                          precision=[len(matches & positive), len(matches)], positives=len(positive),
                          full_s=round(full, 3), incremental_s=round(incremental, 3),
                          stable_edges=graph["edges"] == updated["edges"])), flush=True)
    return graph


def run(model):
    with TemporaryDirectory() as temp:
        root = Path(temp)
        for size in (100, 500):
            project = root / str(size)
            project.mkdir()
            graph = benchmark(project, size)
        with database(root / "knowledge.db") as db:
            bundled(db, "angular")
            for directive in ("ngIf", "ngFor", "ngSwitch"):
                hits = search(db, directive, migration="control_flow", target="20.3.0")
                print(directive, [r["line"] for r in hits], flush=True)
            hits = search(db, "ngIf @if conditional", migration="control_flow", target="20.3.0")
        if model:
            context = {"relationships": [e for e in graph["edges"] if e["kind"] == "USES_TEMPLATE"][:25],
                       "unresolved_count": len(graph["unresolved"]), "cycles": graph["cycles"][:5]}
            facts = compare(DEFAULTS, [])
            metrics = {}
            try:
                proposal = propose(model, facts, hits, context, metrics=metrics)
            finally:
                print(model, metrics, flush=True)
            rule = learn("benchmark", [*DEFAULTS, proposal.positive],
                         [Evidence(**{k: hit[k] for k in ("origin", "line", "digest")})
                          for hit in hits])
            rule.negatives.append(proposal.negative)
            with registry(root / "benchmark.db") as db:
                print("Held-out test", exercise(db, rule))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--model")
    run(parser.parse_args().model)
