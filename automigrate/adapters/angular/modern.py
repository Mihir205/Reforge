"""Opt-in Angular API modernization in the shared staged workspace."""

import json
import subprocess
from pathlib import Path

from automigrate.analysis.graph import impact
from automigrate.analysis.index import CompilerParser, inventory
from automigrate.mcp_server.tools.secrets_scan import run_secrets_scan

from .standalone import command, sources


def inspect_apis(root, *, apply=False):
    files = [
        p.relative_to(root).as_posix()
        for p in inventory(root / "src")
        if p.suffix == ".ts" and not p.name.endswith(".d.ts")
    ]
    result = subprocess.run(
        ["node", str(Path(__file__).with_suffix(".mjs")), str(CompilerParser().root.resolve())],
        cwd=root,
        input=json.dumps(dict(files=files, apply=apply)),
        capture_output=True,
        encoding="utf-8",
        timeout=120,
    )
    if result.returncode:
        raise ValueError("TypeScript analysis failed: " + result.stderr[:500])
    return len(files), json.loads(result.stdout)


def modernize(stage, cli, npm, graph, before, report):
    _, findings = inspect_apis(stage)
    report["candidates"] = findings
    report["review"] = [f for f in findings if f["reason"]]
    kinds = {f["kind"] for f in findings if not f["reason"]}
    # The combined Angular schematic walks all declarations. Avoid rewriting an
    # early query or an asynchronous emitter as a side effect of another edit.
    if any(f["kind"] in {"Output", "ViewChild", "ContentChild"} for f in report["review"]):
        raise ValueError("Review query timing or event scheduling before migration")
    if not kinds:
        return {}
    for package in ("common", "router", "platform-browser"):
        if package == "router" and "standalone_router" not in kinds:
            continue
        manifest = cli.parents[2] / package / "package.json"
        if json.loads(manifest.read_text(encoding="utf-8"))["version"] != "20.3.0":
            raise ValueError(f"Expected @angular/{package} 20.3.0")
    if kinds & {"Input", "Output", "ViewChild", "ViewChildren", "ContentChild", "ContentChildren"}:
        command(
            stage,
            [
                "node",
                str(cli),
                "generate",
                "@angular/core:signals",
                "--path=src",
                "--interactive=false",
            ],
        )
        report["modes"].append("signals")
    if "inject" in kinds:
        command(
            stage,
            [
                "node",
                str(cli),
                "generate",
                "@angular/core:inject",
                "--path=src",
                "--interactive=false",
            ],
        )
        report["modes"].append("inject")
    if kinds & {"http_provider", "standalone_router", "signal_state"}:
        inspect_apis(stage, apply=True)
        report["modes"].append("typescript")
    _, remaining = inspect_apis(stage)
    report["review"] = [
        dict(f, reason=f["reason"] or "Unconverted API requires review") for f in remaining
    ]
    after = sources(stage)
    if before.keys() != after.keys():
        raise ValueError("Unexpected source creation or deletion")
    edits = {k: after[k] for k in sorted(before) if before[k] != after[k]}
    for name, data in edits.items():
        if not name.endswith((".ts", ".html")) or not run_secrets_scan(name, data.decode()).passed:
            raise ValueError(f"Review required for {name}")
    if not edits:
        return {}
    report["impacts"] = {k: impact(graph, k)["affected"] for k in edits}
    command(stage, [npm, "run", "build"])
    if sources(stage) != after:
        raise ValueError("Build modified staged sources")
    command(stage, [npm, "test"])
    if sources(stage) != after:
        raise ValueError("Validation modified staged sources")
    report["checks"] = {"build": "passed", "test": "passed"}
    return edits
