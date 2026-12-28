"""Derive package moves from compiler-checked pairs and versioned local evidence."""

import json
import re
import subprocess
from hashlib import sha256
from pathlib import Path

from automigrate.analysis.index import CompilerParser, inventory
from automigrate.frameworks import PACKAGES
from automigrate.knowledge.store import database, passages

from .schema import Example, GroupImportCandidate, ImportCandidate, ImportEvidence, RecoveredGroup

SCRIPTS = {".js", ".ts", ".jsx", ".tsx"}


def analyze(**payload):
    result = subprocess.run(
        [
            "node",
            str(Path(__file__).with_name("imports.mjs")),
            str(CompilerParser().root.resolve()),
        ],
        input=json.dumps(payload),
        capture_output=True,
        encoding="utf-8",
        timeout=60,
    )
    if result.returncode:
        raise ValueError("Import analysis failed: " + result.stderr[:300])
    return json.loads(result.stdout)


def observations(examples):
    if len({pair.before.strip() for pair in examples}) < 2:
        raise ValueError("Supply at least two distinct examples")
    return analyze(pairs=[pair.model_dump() for pair in examples])


def infer(examples):
    edits = observations(examples)
    if not edits[0] or any(edit != edits[0] for edit in edits):
        raise ValueError("Expected the same named import move with no unrelated edits")
    return edits[0]


def derive(
    before, after, docs_db, framework, source, target, rule_id, *, fallback_model=None, retries=1
):
    def files(root):
        return {p.relative_to(root): p for p in inventory(root) if p.suffix in SCRIPTS}

    old, new = files(before), files(after)
    if old.keys() != new.keys():
        raise ValueError("Training paths must match")
    examples, evidence = [], []
    for name in sorted(old):
        texts = {}
        for kind, path in (("before", old[name]), ("after", new[name])):
            data = path.read_bytes()
            texts[kind] = data.decode("utf-8-sig")
            evidence.append(
                ImportEvidence(
                    kind=kind, origin=str(path.resolve()), line=1, digest=sha256(data).hexdigest()
                )
            )
        examples.append(Example(**texts))
    if fallback_model:
        edits = observations(examples)
        if not edits[0] or any(item != edits[0] for item in edits):
            from .recovery import recover

            return recover(
                edits,
                examples,
                evidence,
                docs_db,
                framework,
                source,
                target,
                rule_id,
                fallback_model,
                retries,
            )
        edit = edits[0]
    else:
        edit = infer(examples)
    return build_candidate(edit, examples, evidence, docs_db, framework, source, target, rule_id)


def build_candidate(edit, examples, evidence, docs_db, framework, source, target, rule_id):
    terms = [edit["host"], edit["destination"], *edit.get("symbols", [edit["symbol"]])]
    with database(docs_db) as docs:
        for row in passages(docs, framework, "move_import", source, target):
            if row["kind"] not in ("guide", "codemod") or not all(
                row[k] for k in ("source_range", "target_range")
            ):
                continue
            if all(
                re.search(r"(?<![\w@/-])" + re.escape(term) + r"(?![\w/-])", row["body"])
                for term in terms
            ):
                evidence.append(
                    ImportEvidence(
                        **{
                            k: row[k]
                            for k in (
                                "kind",
                                "origin",
                                "line",
                                "digest",
                                "source_range",
                                "target_range",
                            )
                        }
                    )
                )
    guides = [e for e in evidence if e.kind == "guide"]
    codemods = [e for e in evidence if e.kind == "codemod"]
    if not any(g.digest != c.digest and g.origin != c.origin for g in guides for c in codemods):
        raise ValueError(
            "Need distinct version-matched guide and codemod naming both modules and symbol"
        )
    symbol, host = edit["symbol"], edit["host"]
    grouped = "symbols" in edit
    model = GroupImportCandidate if grouped else ImportCandidate
    return model(
        id=rule_id,
        version=1,
        framework=framework,
        source_version=source,
        target_version=target,
        selector=f"{framework}:{source}:{target}:{symbol}" + (":group" if grouped else ""),
        **edit,
        evidence=evidence,
        examples=examples,
        negatives=negatives(host, symbol, edit["destination"], edit),
    )


def negatives(host, symbol, destination, edit=None):
    other = "other"
    if edit and "symbols" in edit:
        while other in edit["symbols"] + edit["retained"]:
            other += "_"
    return [
        f'import type {{ {symbol} }} from "{host}";',
        f'import {{ {symbol}, {other} }} from "{host}";',
        f'import * as helpers from "{host}";',
        f'import {{ {symbol} }} from "{destination}";',
        f'import {{ {symbol} }} from "{host}"; import "{destination}";',
        f'// import {{ {symbol} }} from "{host}";',
        f'import {{ otherName as {symbol} }} from "{host}";',
    ]


def transform(rule, samples):
    fields = {"host", "symbol", "destination", "symbols", "retained"}
    return analyze(rule=rule.model_dump(include=fields), samples=samples)


def validate(rule):
    if isinstance(rule, RecoveredGroup):
        from .recovery import combined

        edit = combined(observations(rule.examples))
    else:
        edit = infer(rule.examples)
    if edit != rule.model_dump(include={"host", "symbol", "destination", "symbols", "retained"}):
        raise ValueError("Rule differs from observed import moves")
    return {"schema": True, "examples": len(rule.examples)}


def exercise(rule, checks):
    held = f"import {{ {rule.symbol} as reforgeHeldOut }} from '{rule.host}';\nreforgeHeldOut();"
    if isinstance(rule, GroupImportCandidate):
        held = (
            f"import {{ {rule.symbol} as firstHeld, {rule.symbol} as secondHeld }} "
            f"from '{rule.host}';"
        )
    if isinstance(rule, RecoveredGroup):
        bindings = ", ".join(f"{name} as held{i}" for i, name in enumerate(rule.symbols))
        held = f"import {{ {bindings} }} from '{rule.host}';"
    if any(e.before.strip() == held for e in rule.examples):
        raise ValueError("Held-out example overlaps training data")
    expected = held.replace(f"'{rule.host}'", f"'{rule.destination}'")
    guards = negatives(rule.host, rule.symbol, rule.destination, rule.model_dump())
    cases = list(dict.fromkeys(rule.negatives + guards))
    inputs = [e.before for e in rule.examples] + [held] + cases
    outputs = [e.after for e in rule.examples] + [expected] + cases
    if transform(rule, inputs) != outputs:
        raise ValueError("Import examples, negative cases or idempotence failed")
    return dict(checks, negatives=len(cases), held_out=True, idempotence=True, reparse=True)


def preview(rule, project):
    import difflib

    manifest = project / "node_modules" / PACKAGES[rule.framework] / "package.json"
    if json.loads(manifest.read_text(encoding="utf8")).get("version") != rule.source_version:
        raise ValueError("Installed version differs from the rule source version")
    changes, review = {}, []
    scripts = [p for p in inventory(project) if p.suffix in SCRIPTS]
    for start in range(0, len(scripts), 100):
        sources = {}
        for path in scripts[start : start + 100]:
            name = path.relative_to(project).as_posix()
            try:
                text = path.read_text(encoding="utf8")
            except UnicodeError:
                review.append(name)
                continue
            if rule.host in text:
                sources[name] = text
        if not sources:
            continue
        for name, result in zip(sources, transform(rule, list(sources.values())), strict=True):
            original = sources[name]
            if result is None or result == original:
                review.append(name)
            else:
                changes[name] = "".join(
                    difflib.unified_diff(
                        original.splitlines(True),
                        result.splitlines(True),
                        fromfile=name,
                        tofile=name,
                    )
                )
    return dict(changes=changes, review=review)
