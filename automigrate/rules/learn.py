"""Infer a bounded edit from examples and optionally request an Ollama proposal."""

from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess

from automigrate.analysis.index import CompilerParser
from automigrate.knowledge.search import search
from automigrate.knowledge.store import bundled, database
from .schema import ALIAS_CONTRACT, Candidate, CONTRACT, Evidence, Example, Proposal

DEFAULTS = [
    Example(before='<div *ngIf="loggedIn">Welcome</div>',
            after='@if (loggedIn) { <div>Welcome</div> }'),
    Example(before='<p class="notice" *ngIf="allowed">{{ title }}</p>',
            after='@if (allowed) { <p class="notice">{{ title }}</p> }'),
]
NEGATIVES = ['<p *ngIf="data$ | async as data">{{ data }}</p>',
             '<div *ngIf="ready; else fallback">Ready</div>', '<div>Unconditional</div>']


def paired_examples(before, after):
    def files(root):
        return {p.relative_to(root).as_posix(): p for p in root.rglob("*.html") if p.is_file()}

    old, new = files(before), files(after)
    if old.keys() != new.keys() or len(old) < 2:
        raise ValueError("Supply two or more matching relative HTML paths in both directories")
    examples, evidence = [], []
    for key in sorted(old):
        texts = []
        for path in (old[key], new[key]):
            data = path.read_bytes()
            evidence.append(Evidence(origin=str(path.resolve()), digest=sha256(data).hexdigest(), line=1))
            texts.append(data.decode("utf-8-sig"))
        examples.append(Example(before=texts[0], after=texts[1]))
    return examples, evidence


def inspect_pairs(pairs):
    result = subprocess.run(
        ["node", str(Path(__file__).with_name("compare.mjs")), str(CompilerParser().root.resolve())],
        input=json.dumps(pairs), capture_output=True, encoding="utf-8", timeout=60,
    )
    if result.returncode:
        raise ValueError("Angular comparison failed: " + result.stderr[:300])
    return json.loads(result.stdout)


def compare(examples, negatives):
    if len(examples) < 2:
        raise ValueError("Supply at least two conditional examples")
    pairs = [e.model_dump() for e in examples] + [{"before": text, "after": ""} for text in negatives]
    facts = inspect_pairs([dict(pair, allowAlias=i < len(examples))
                           for i, pair in enumerate(pairs)])
    for i, fact in enumerate(facts):
        if "error" in fact:
            raise ValueError(f"Example {i + 1}: {fact['error']}")
        if fact["eligible"] != (i < len(examples)):
            raise ValueError(f"Example {i + 1} contradicts the selector or its preconditions")
    positive = facts[:len(examples)]
    if len({"alias" in item for item in positive}) > 1:
        raise ValueError("Learn aliased and plain conditionals separately")
    contract = ALIAS_CONTRACT if "alias" in positive[0] else CONTRACT
    for capture in contract["captures"]:
        if len({item[capture] for item in positive}) < 2:
            raise ValueError(f"Examples must vary the {capture} capture")
    return positive


def propose(model, facts, passages, graph_facts, *, metrics=None):
    from time import perf_counter
    from langchain_ollama import ChatOllama
    from ollama import ResponseError

    client = ChatOllama(model=model, temperature=0, format="json", num_predict=512,
                        base_url=os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
                        client_kwargs={"timeout": float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "60"))})
    context = {"differences": facts, "documentation": [r["body"][:600] for r in passages],
               "project": graph_facts}
    prompt = json.dumps(context) + "\n" + (
        "Propose one declarative Angular structural conditional rule as JSON. "
        "Supply one NEW positive before/after HTML pair using a simple *ngIf on one element. "
        "Preserve its children and other attributes exactly. Use @if with the same condition. "
        "Supply a negative template without a directive. No scripts or executable code. "
        'Here is an existing training example: {"directive":"ngIf","operation":"wrap_if","positive":'
        r'{"before":"<div *ngIf=\"loggedIn\">Welcome</div>",'
        '"after":"@if (loggedIn) { <div>Welcome</div> }"},"negative":"<span>Always visible</span>"}. '
        "Keep the JSON keys and use a different example. Replace div with span, "
        "replace loggedIn with a different boolean variable and Welcome with new text "
        "in BOTH before and after. Keep the negative a non-empty unconditional element. "
        "Output the changed JSON only."
    )
    try:
        start = perf_counter()
        response = client.invoke(prompt)
        if metrics is not None:
            metrics.update(seconds=round(perf_counter() - start, 3), usage=response.usage_metadata)
    except ResponseError as exc:
        raise ValueError(f"Ollama returned {exc.status_code}: {exc.error[:250]}") from exc
    except Exception as exc:
        raise ValueError(f"Ollama proposal failed ({type(exc).__name__})") from exc
    return Proposal.model_validate_json(response.content)


def learn(rule_id, examples, evidence, *, model=None, project=None, docs_db=None):
    facts = compare(examples, NEGATIVES)
    contract = ALIAS_CONTRACT if "alias" in facts[0] else CONTRACT
    if model and contract is ALIAS_CONTRACT:
        raise ValueError("Alias rules require reviewed pairs")
    hosts = {item["host"] for item in facts}
    host = "*" if len(hosts) > 1 else hosts.pop()
    negatives = list(NEGATIVES)
    evidence = list(evidence)
    graph_digest = None
    if model:
        from automigrate.analysis.graph import build_graph

        graph = build_graph(project)
        graph_facts = {
            "relationships": [e for e in graph["edges"] if e["kind"] in
                              {"USES_TEMPLATE", "REFERENCES", "RENDERS"}][:25],
            "unresolved_count": len(graph["unresolved"]),
            "cycles": graph["cycles"][:5],
        }
        graph_digest = sha256(json.dumps(graph_facts, sort_keys=True).encode()).hexdigest()
        with database(docs_db) as db:
            bundled(db, "angular")
            hits = search(db, "ngIf @if conditional", migration="control_flow",
                          source="20.3.0", target="20.3.0")
        if not hits:
            raise ValueError("No compatible migration evidence")
        evidence.extend(Evidence(origin=h["origin"], line=h["line"], digest=h["digest"]) for h in hits)
        proposal = propose(model, facts, hits, graph_facts)
        if proposal.positive.before.strip() in {e.before.strip() for e in examples}:
            raise ValueError("The model repeated a training case")
        examples = [*examples, proposal.positive]
        negatives.append(proposal.negative)
        extended = compare(examples, negatives)
        if host != "*" and extended[-1]["host"] != host:
            raise ValueError("Model proposal exceeds observed host scope")
    return Candidate(id=rule_id, version=1, host=host, evidence=evidence, examples=examples,
                     negatives=negatives, model=model, graph_digest=graph_digest, **contract)
