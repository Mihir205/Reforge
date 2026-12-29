"""Review-only model proposals for clusters missed by pinned import previews."""

import difflib
import json
from collections import defaultdict
from hashlib import sha256
from typing import Literal

from . import assisted
from .import_plan import MOVES, inspect_files, preview
from .schema import StrictModel

EVIDENCE = {
    "guide": "https://react.dev/warnings/react-dom-test-utils",
    "guidance": (
        "React replaces the test-utils act export with react.act. "
        "Other test-utils APIs were removed."
    ),
    "example": "https://github.com/testing-library/react-hooks-testing-library/blob/v8.0.1/src/dom/pure.ts",
    "observed": "import { act } from 'react-dom/test-utils'",
}


class Proposal(StrictModel):
    operation: Literal["move_named_import", "human_review"]
    symbol: str
    destination: str
    guard: Literal["typeof_only", "unrestricted"]


EXPECTED = Proposal(
    operation="move_named_import", symbol="act", destination="react", guard="typeof_only"
)


def validate(rule):
    if rule != EXPECTED:
        raise ValueError("Proposal is outside the verified declaration scope")
    prefix = "import {act as a} from 'react-dom/test-utils'; "
    positive = prefix + "export type Action = typeof a;"
    negative = [
        prefix + "export {a};",
        prefix + "export type Action = typeof a; declare const a: string;",
        positive.replace("act as", "other as"),
        positive.replace("act as", "act, other as"),
        prefix + "export type Action = string;",
        positive.replace("import {", "import type {"),
        positive + " export {a as run};",
    ]
    batch = {f"reject{i}.d.ts": s for i, s in enumerate(negative)}
    rows = inspect_files("react", dict(batch, **{"positive.d.ts": positive}), declaration_rule=True)
    if rows["positive.d.ts"].get("output") != positive.replace(
        "react-dom/test-utils", "react"
    ) or any("reason" not in rows[k] for k in batch):
        raise ValueError("Candidate failed isolated declaration checks")


def discover(framework, project, *, model=None, candidate=None):
    baseline = preview(framework, project)
    groups = defaultdict(list)
    for name, reason in baseline["review"].items():
        groups[reason].append(name)
    report = dict(
        framework=framework,
        source=baseline["source"],
        target=baseline["target"],
        clusters=dict(groups),
        review=baseline["review"].copy(),
        previews={},
    )
    names = groups.get("declaration file", [])
    if framework != "react" or not names:
        return report
    facts = dict(
        framework=framework,
        source=baseline["source"],
        target=baseline["target"],
        pattern="declaration file with a named import used only in typeof queries",
        evidence=EVIDENCE,
    )
    key = sha256(json.dumps(facts, sort_keys=True).encode()).hexdigest()
    eligible = []
    for start in range(0, len(names), 40):
        files = {
            name: (project / name).read_bytes().decode("utf-8-sig")
            for name in names[start : start + 40]
        }
        for name, item in inspect_files(framework, files, declaration_rule=True).items():
            if item.get("output"):
                eligible.append(name)
            else:
                report["review"][name] = item.get("reason", "No supported reference")
    if not eligible:
        return report
    names = eligible
    try:
        if candidate:
            data = json.loads(candidate.read_bytes())
            if (
                not isinstance(data, dict)
                or data.get("scope") != key
                or any(
                    data.get(field) != expected
                    for field, expected in dict(
                        evidence=EVIDENCE,
                        status="inactive",
                        source=baseline["source"],
                        target=baseline["target"],
                    ).items()
                )
            ):
                raise ValueError("Candidate evidence or version mismatch")
            rule = Proposal.model_validate(data.get("rule"))
        elif model:
            prompt = (
                "Propose a safe named import migration using the evidence. Keep a typeof_only "
                "guard for declarations. Use human_review if uncertain. Return JSON only.\n"
                + json.dumps(dict(facts, observations=len(names)))
            )
            rule = Proposal.model_validate_json(
                assisted.request(model, prompt, None, False, schema=Proposal)
            )
        else:
            raise ValueError("Provide a local model or saved candidate")
        validate(rule)
    except ValueError as exc:
        report["reason"] = str(exc)[:300]
        return report

    host = MOVES[framework]["host"]
    for start in range(0, len(names), 40):
        files = {
            name: (project / name).read_bytes().decode("utf-8-sig")
            for name in names[start : start + 40]
        }
        for name, item in inspect_files(framework, files, declaration_rule=True).items():
            source = files[name]
            output = item.get("output")
            if (
                not output
                or source.count(host) != 1
                or output != source.replace(host, rule.destination)
            ):
                report["review"][name] = item.get("reason", "Unexpected edit")
                continue
            report["previews"][name] = "".join(
                difflib.unified_diff(
                    source.splitlines(True), output.splitlines(True), fromfile=name, tofile=name
                )
            )
            del report["review"][name]
    if report["previews"]:
        report["candidate"] = dict(
            scope=key,
            rule=rule.model_dump(),
            evidence=EVIDENCE,
            status="inactive",
            source=baseline["source"],
            target=baseline["target"],
        )
    return report
