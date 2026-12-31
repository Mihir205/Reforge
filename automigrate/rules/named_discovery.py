"""Evidence-constrained named import proposals. Candidates never enable application."""

import difflib
import json
from hashlib import sha256
from typing import Literal

from pydantic import Field

from automigrate.frameworks import PROFILES

from . import assisted
from .import_plan import MOVES, inspect_files, preview
from .schema import StrictModel

GUIDES = {
    "vue": dict(
        symbols=["defineComponent", "nextTick"],
        guide="https://vuejs.org/api/general.html",
        example="https://github.com/vuejs/composition-api/blob/v1.7.2/test/setup.spec.js",
        observed="The setup tests import defineComponent and await nextTick().",
        guidance="Vue 3 exports defineComponent and nextTick directly from vue.",
    ),
    "preact": dict(
        symbols=["cloneElement"],
        guide="https://preactjs.com/guide/v10/upgrade-guide/",
        example="https://github.com/preactjs/preact-compat/blob/3.19.0/test/index.js",
        guidance="The compatibility module moved into preact/compat.",
        observed="The compatibility tests call cloneElement(element, { children }).",
    ),
    "react": dict(
        symbols=["act"],
        guide="https://react.dev/warnings/react-dom-test-utils",
        example="https://github.com/testing-library/react-hooks-testing-library/blob/v8.0.1/src/dom/pure.ts",
        guidance="Move only act to react and preserve the existing default React import.",
        observed="The React Hooks Testing Library DOM entry imports the named act export.",
    ),
}


class Rule(StrictModel):
    operation: Literal["move_named_values", "human_review"]
    destination: str
    symbols: list[str] = Field(max_length=8)
    guard: Literal["named_values_only", "default_react_present"]


class Selection(StrictModel):
    operation: Literal["move_named_values", "human_review"]
    symbols: list[str] = Field(max_length=8)


def scope(framework):
    move = MOVES[framework]
    return dict(
        framework=framework,
        source=move["source"],
        target=move["target"],
        host=move["host"],
        destination=PROFILES[framework].destination,
        guard="default_react_present" if framework == "react" else "named_values_only",
        evidence=GUIDES[framework],
        base_symbols=move["values"],
    )


def validate(framework, rule):
    facts = scope(framework)
    if (
        rule.operation != "move_named_values"
        or rule.destination != facts["destination"]
        or rule.guard != facts["guard"]
        or not rule.symbols
        or len(set(rule.symbols)) != len(rule.symbols)
        or not set(rule.symbols) <= set(facts["evidence"]["symbols"])
    ):
        raise ValueError("Proposal needs review: unverified symbols, guard or destination")
    prefix = "import React from 'react'; " if framework == "react" else ""
    host = facts["host"]
    positives = {
        f"case{i}.ts": prefix + f"import {{ {s} as local }} from '{host}'; local();"
        for i, s in enumerate(rule.symbols)
    }
    text = positives["case0.ts"]
    negatives = [
        text.replace(" as local", ", unknown as local"),
        text + "const local=1;",
        text.replace("import {", "import type {"),
        text + text,
        text + f"import '{rule.destination}';",
        text.replace("import {", "import plugin, {"),
    ]
    probes = {f"reject{i}.ts": s for i, s in enumerate(negatives)}
    rows = inspect_files(framework, positives | probes, named_symbols=rule.symbols)
    if any(
        rows[n].get("output") != s.replace(host, rule.destination) for n, s in positives.items()
    ) or any(not rows[n].get("reason") for n in probes):
        raise ValueError("Isolated candidate checks failed")
    return len(rows)


def discover_named(framework, project, *, model=None, candidate=None):
    base = preview(framework, project)
    facts = scope(framework)
    host = facts["host"]
    allowed = facts["evidence"]["symbols"]
    review = base["review"].copy()
    report = dict(
        framework=framework,
        source=facts["source"],
        target=facts["target"],
        clusters={},
        previews={},
        review=review,
    )
    for name, reason in review.items():
        report["clusters"].setdefault(reason, []).append(name)
    observations = set()
    eligible = []
    names = [
        n
        for n, r in review.items()
        if r in ("unverified named export", "existing destination import")
    ]
    # Explicit discovery can still evaluate the original default React examples
    # after the standard planner learns to handle them.
    if framework == "react":
        names.extend(n for n, row in base["changes"].items() if row["kind"] == "named")

    def batches(paths, symbols):
        for i in range(0, len(paths), 40):
            files = {n: (project / n).read_bytes().decode("utf-8-sig") for n in paths[i : i + 40]}
            for name, row in inspect_files(framework, files, named_symbols=symbols).items():
                if row.get("output") and files[name].count(host) == 1:
                    yield name, files[name], row

    for name, _, row in batches(names, allowed):
        observations.update(set(row["symbols"]) & set(allowed))
        eligible.append(name)
    report["observations"] = sorted(observations)
    if not eligible:
        return report
    try:
        if candidate:
            saved = json.loads(candidate.read_bytes())
            if (
                not isinstance(saved, dict)
                or saved.get("scope") != facts
                or saved.get("status") != "inactive"
            ):
                raise ValueError("Changed evidence or scope")
            rule = Rule.model_validate(saved.get("rule"))
        elif model:
            prompt = (
                "Select the named imports supported by this migration evidence. "
                "Use operation move_named_values for supported symbols, otherwise human_review. "
                "Return JSON with operation and symbols only.\n"
                + json.dumps(
                    dict(
                        framework=framework,
                        source=facts["source"],
                        target=facts["target"],
                        evidence=facts["evidence"],
                        observed=sorted(observations),
                    )
                )
            )
            selection = Selection.model_validate_json(
                assisted.request(model, prompt, None, False, schema=Selection)
            )
            rule = Rule(
                **selection.model_dump(), destination=facts["destination"], guard=facts["guard"]
            )
            if not set(rule.symbols) <= observations:
                raise ValueError("Unobserved symbols require review")
        else:
            report["reason"] = "Provide a model or saved candidate"
            return report
        checks = validate(framework, rule)
        data = dict(scope=facts, status="inactive", rule=rule.model_dump())
        data["digest"] = sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
        if candidate and saved != data:
            raise ValueError("Candidate contents changed")
    except ValueError as exc:
        report["reason"] = str(exc)[:240]
        return report
    fingerprints = set()
    for name, source, row in batches(eligible, rule.symbols):
        output = row["output"]
        if output != source.replace(host, rule.destination):
            continue
        report["previews"][name] = "".join(
            difflib.unified_diff(
                source.splitlines(True), output.splitlines(True), fromfile=name, tofile=name
            )
        )
        review.pop(name, None)
        fingerprints.add(sha256(source.encode()).digest())
    if report["previews"]:
        report["candidate"] = data
        # Evidence points, not an estimated probability of a correct migration.
        distinct = len(fingerprints)
        report["confidence"] = dict(
            isolated_checks=checks,
            matching_files=len(report["previews"]),
            score=2 + int(distinct >= 2),
            maximum=3,
            level="corroborated" if distinct >= 2 else "single example",
            requires_review=True,
        )
    return report
