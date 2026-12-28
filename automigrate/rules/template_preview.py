"""Explicit multi-site plan for approved conditional rules."""

import difflib
import json
from collections import Counter
from hashlib import sha256

from automigrate.adapters.angular.parser import conditional_preview
from automigrate.agent.graph import encode_candidate
from automigrate.agent.state import ValidationResult
from automigrate.analysis.graph import build_graph, impact
from automigrate.mcp_server.tools.secrets_scan import run_secrets_scan

from .registry import digest


def prepare(rule, project):
    root = project.resolve()
    manifest = root / "node_modules/@angular/core/package.json"
    if json.loads(manifest.read_text(encoding="utf8")).get("version") != rule.target_version:
        raise ValueError("Angular version differs from rule target")
    graph = build_graph(root, persist=False)
    owners = Counter(e["target"] for e in graph["edges"] if e["kind"] == "USES_TEMPLATE")
    changes, review, edits, hashes = {}, {}, {}, {}
    for name in sorted(graph["files"]):
        if not name.endswith((".html", ".ts")) or name.endswith(".d.ts"):
            continue
        path = root / name
        if path.resolve() != path:
            raise ValueError("Linked template input")
        original = path.read_bytes()
        hashes[name] = sha256(original).hexdigest()
        if b"*ngIf" not in original:
            continue
        inline = name.endswith(".ts")
        if not inline and owners[name] != 1:
            review[name] = ["Expected one external template owner"]
            continue
        source = original.decode("utf8").replace("\r\n", "\n")
        result = conditional_preview(rule, source, inline=inline)
        output = result["output"]
        if result["skipped"] or output == source:
            review[name] = result["skipped"] or ["No matching conditional"]
            continue
        if not run_secrets_scan(name, output).passed:
            raise ValueError(f"Secrets check blocked {name}")
        migrated = encode_candidate(original, output)
        edits[name] = (original, migrated)
        changes[name] = dict(
            sites=len(result["applied"]),
            affected=impact(graph, name)["affected"],
            diff="".join(
                difflib.unified_diff(
                    source.splitlines(True), output.splitlines(True), fromfile=name, tofile=name
                )
            ),
        )
    payload = [str(root), digest(rule), hashes, changes, review]
    token = sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    return dict(plan=token, changes=changes, review=review), edits


def preview(rule, project):
    return prepare(rule, project)[0]


def verify(rule, name, original, current):
    """Check exact scoped replay. Other selectors may legitimately remain."""
    result = conditional_preview(
        rule, original.decode("utf8").replace("\r\n", "\n"), inline=name.endswith(".ts")
    )
    ok = (
        bool(result["applied"])
        and not result["skipped"]
        and (encode_candidate(original, result["output"]) == current)
    )
    return ValidationResult(
        stage="VerificationAgent",
        passed=ok,
        errors=[] if ok else ["Template differs from scoped replay"],
    )
