"""LangGraph workflows for advisory planning and explicit versioned execution."""

from collections import Counter
from hashlib import sha256
import json
import re

from langgraph.graph import END, START, StateGraph

from automigrate.analysis.graph import build_graph, impact
from automigrate.knowledge.search import search
from automigrate.knowledge.store import bundled, database
from .execution import apply_rule
from .learn import DEFAULTS, inspect_pairs, learn
from .registry import audit, candidates, get_candidate, lifecycle, registry
from .schema import Evidence
from .validation import validate


def sequence(*steps):
    graph = StateGraph(dict)
    previous = START
    for step in steps:
        graph.add_node(step.__name__, step)
        graph.add_edge(previous, step.__name__)
        previous = step.__name__
    graph.add_edge(previous, END)
    return graph.compile()


def index_project(state):
    root = state["root"]
    package = root / "node_modules/@angular/core/package.json"
    version = json.loads(package.read_text(encoding="utf-8")).get("version") if package.exists() else None
    return dict(state, version=version, graph=build_graph(root))


def retrieve(state):
    hits = []
    if state["version"] == "20.3.0":
        with database(state["docs"]) as db:
            bundled(db, "angular")
            hits = search(db, "ngIf @if conditional", migration="control_flow",
                          source=state["version"], target=state["version"])
    return dict(state, evidence=[{k: hit[k] for k in ("origin", "line", "digest")} for hit in hits])


def preview(state):
    graph = state["graph"]
    result = dict(version=state["version"], evidence=state["evidence"], unsupported=[],
                  matches=[], proposals=[], diagnostics=graph["diagnostics"],
                  unresolved=graph["unresolved"])
    if state["version"] != "20.3.0":
        result["unsupported"].append({"reason": "Requires installed Angular 20.3.0"})
        return result
    owners = Counter(e["target"] for e in graph["edges"] if e["kind"] == "USES_TEMPLATE")
    sources = {}
    for unit in graph["migration_units"]:
        for name in unit:
            if not name.endswith(".html"):
                continue
            source = (state["root"] / name).read_text(encoding="utf-8")
            for op in sorted(set(re.findall(r"\*ngFor\b|\[ngSwitch\]|\*ngSwitch\w+", source))):
                result["unsupported"].append(dict(file=name, operation=op))
            if "*ngIf" in source:
                sources[name] = source
    facts = inspect_pairs([dict(before=s, after="", allowAlias=True)
                           for s in sources.values()]) if sources else []
    with registry(state["db"]) as db:
        active = []
        for rule in candidates(db):
            if rule.migration in {"move_import", "rename_call"} or lifecycle(db, rule)[0] != "active":
                continue
            if rule.migration == "signal_inputs":
                from .signal import matches
                for script, template, _ in matches(state["root"], graph, rule):
                    result["matches"].append(dict(impact(graph, template), component=script,
                        rule={"id":rule.id, "version":rule.version}))
            else:
                active.append(rule)
        missing = []
        for name, fact in zip(sources, facts, strict=True):
            if owners[name] != 1 or not fact.get("eligible"):
                result["unsupported"].append(dict(file=name, operation="*ngIf",
                    reason="Expected one owner and one simple conditional host"))
                continue
            rule = next((r for r in active if r.host in ("*", fact["host"])
                         and ("alias" in r.captures) == ("alias" in fact)), None)
            if not rule and "alias" in fact:
                result["unsupported"].append(dict(file=name, operation="*ngIf",
                    reason="No approved conditional alias rule"))
                continue
            result["matches"].append(dict(impact(graph, name),
                rule={"id": rule.id, "version": rule.version} if rule else None))
            if not rule:
                missing.append(name)
        if missing and state["evidence"]:
            evidence = [Evidence(**row) for row in state["evidence"]]
            evidence.extend(Evidence(origin=f"bundled/example-{i}", line=1,
                digest=sha256(e.model_dump_json().encode()).hexdigest()) for i, e in enumerate(DEFAULTS))
            rule = learn("angular_ngif_to_if", DEFAULTS, evidence)
            proposal = rule.model_dump(include={"id", "selector", "operations", "host"})
            try:
                proposal["checks"] = validate(db, rule)
            except ValueError as exc:
                proposal["blocked"] = str(exc)
            result["proposals"].append(dict(proposal, files=missing))
        elif missing:
            result["unsupported"].append(dict(files=missing, reason="No compatible evidence"))
    return result


def verify_version(state):
    with registry(state["db"]) as db:
        rule = get_candidate(db, state["rule_id"], state["version"])
        if lifecycle(db, rule)[0] != "active":
            raise ValueError("Only an approved, active version can be applied")
        validate(db, rule)
    return dict(state, checked=rule)


def execute(state):
    with registry(state["db"]) as db:
        db.execute("BEGIN IMMEDIATE")
        rule = state["checked"]
        try:
            options = {}
            if state.get("template_plan") is not None:
                options["template_plan"] = state["template_plan"]
            result = apply_rule(db, rule, state["root"], state["output"], **options)
        except Exception as exc:
            audit(db, rule, "execution", {"error": type(exc).__name__})
            db.commit()
            raise
        audit(db, rule, "execution", {k: result[k] for k in ("status", "changed")})
        return result


planning = sequence(index_project, retrieve, preview)
execution = sequence(verify_version, execute)
