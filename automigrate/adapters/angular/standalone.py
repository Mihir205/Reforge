"""Stage Angular workspace migrations, validate them and publish one group."""

import json
import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from automigrate.agent.files import replace_bytes, save_backup
from automigrate.analysis.graph import build_graph, impact
from automigrate.analysis.index import inventory, load_index
from automigrate.mcp_server.tools.secrets_scan import run_secrets_scan

MODES = ("convert-to-standalone", "prune-ng-modules", "standalone-bootstrap")


def command(stage, args, payload=None):
    result = subprocess.run(
        args,
        cwd=stage,
        input=payload,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=240,
        env={**os.environ, "NG_CLI_ANALYTICS": "false", "CI": "true"},
    )
    if result.returncode:
        raise ValueError(
            f"{' '.join(args[-3:])} failed: " + (result.stdout + result.stderr)[-1800:]
        )


def check_workspace(root):
    if not (root / "angular.json").is_file() or not (root / "src").is_dir():
        raise ValueError("Expected an Angular CLI workspace with angular.json and src/")
    pkg = json.loads((root / "package.json").read_text(encoding="utf-8-sig"))
    for script in ("build", "test"):
        if not pkg.get("scripts", {}).get(script):
            raise ValueError(f"Required npm script missing: {script}")
    for name in ("core", "cli"):
        manifest = root / f"node_modules/@angular/{name}/package.json"
        if json.loads(manifest.read_text(encoding="utf-8"))["version"] != "20.3.0":
            raise ValueError("Workspace migration requires Angular core and CLI 20.3.0")


def sources(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in inventory(root / "src")}


def publish(root, state, before, edits):
    for name, data in edits.items():
        save_backup(state, name, before[name], data)
    if sources(root) != before:
        raise ValueError("Sources changed during workspace validation")
    written = []
    try:
        for name, data in edits.items():
            path = root / name
            if (
                path.is_symlink()
                or not path.resolve().is_relative_to(root)
                or path.read_bytes() != before[name]
            ):
                raise ValueError(f"Concurrent edit to {name}")
            if data is None:
                path.unlink()
            else:
                replace_bytes(path, data)
            written.append(name)
    except BaseException:
        conflicts = []
        for name in reversed(written):
            path = root / name
            try:
                if (
                    path.is_symlink()
                    or not path.resolve().is_relative_to(root)
                    or (path.read_bytes() if path.exists() else None) != edits[name]
                ):
                    conflicts.append(name)
                else:
                    replace_bytes(path, before[name])
            except OSError:
                conflicts.append(name)
        if conflicts:
            raise ValueError(f"Manual recovery required for {conflicts}")
        raise


def convert(root, stage, report, before, rule=None):
    npm = shutil.which("npm")
    if not npm:
        raise ValueError("npm is required")
    cli = root / "node_modules/@angular/cli/bin/ng.js"
    graph = build_graph(stage)
    report["unresolved"] = graph["unresolved"]
    report["diagnostics"] = graph["diagnostics"]
    if graph["diagnostics"] or any(
        e["source"].startswith("src/") and e["reason"] != "unknown selector"
        for e in graph["unresolved"]
    ):
        raise ValueError("Unresolved project dependencies or parse diagnostics. Review the report.")
    if rule is not None:
        from automigrate.rules.signal import convert as signal_convert
        return signal_convert(stage, cli, npm, graph, before, report, rule)
    if report.get("migration_type") == "modern_apis":
        from .modern import modernize

        return modernize(stage, cli, npm, graph, before, report)
    if not any(
        "NgModule" in symbol["decorators"]
        for name, facts in load_index(stage).files.items()
        if name.startswith("src/")
        for symbol in facts.symbols
    ):
        return {}
    owners = {
        (e["target"], e["owner"]): e["source"]
        for e in graph["edges"]
        if e["kind"] == "USES_TEMPLATE"
    }
    children = [
        dict(e, source=owners.get((e["source"], e["owner"]), e["source"]))
        for e in graph["edges"]
        if e["kind"] == "RENDERS"
    ]
    for mode in MODES:
        command(
            stage,
            [
                "node",
                str(cli),
                "generate",
                "@angular/core:standalone",
                "--mode=" + mode,
                "--path=src",
                "--interactive=false",
            ],
        )
        report["modes"].append(mode)
    after = sources(stage)
    if after == before:
        return {}
    if after.keys() - before.keys() or any(
        not name.endswith(".ts") and before[name] != after.get(name) for name in before
    ):
        raise ValueError("Unexpected file changes require manual review")
    try:
        command(stage, [npm, "run", "build"])
    except ValueError as exc:
        if "NG8001" not in str(exc) or not children or sources(stage) != after:
            raise
        eligible = [
            e
            for e in children
            if e["source"] in after
            and e["target"] in after
            and before[e["source"]] != after[e["source"]]
            and before[e["target"]] != after[e["target"]]
        ]
        command(stage, ["node", str(Path(__file__).with_suffix(".mjs"))], json.dumps(eligible))
        after = sources(stage)
        report["import_repair"] = True
        command(stage, [npm, "run", "build"])
    if sources(stage) != after:
        raise ValueError("Build modified staged sources")
    edits = {k: after.get(k) for k in sorted(before) if before[k] != after.get(k)}
    for name, data in edits.items():
        if not name.endswith(".ts") or (data and b"TODO(standalone-migration)" in data):
            raise ValueError(f"Manual review required for {name}")
        if data and not run_secrets_scan(name, data.decode()).passed:
            raise ValueError(f"Secrets check blocked {name}")
    report["impacts"] = {name: impact(graph, name)["affected"] for name in edits}
    command(stage, [npm, "test"])
    if sources(stage) != after:
        raise ValueError("Tests modified staged sources")
    report["checks"] = {"build": "passed", "test": "passed"}
    return edits


def run(root, output, dry_run, migration="standalone_components", rule=None):
    root = root.resolve()
    check_workspace(root)
    state = dict(project_path=str(root), output_dir=str(output), run_id="run_" + uuid4().hex)
    folder = output / state["run_id"]
    report = dict(
        state,
        framework="angular",
        migration_type=migration,
        dry_run=dry_run,
        modes=[],
        files=[],
        status="blocked",
    )
    folder.mkdir(parents=True)
    if rule is not None:
        from automigrate.rules.registry import digest
        report["rule"] = dict(id=rule.id, version=rule.version, digest=digest(rule))
    try:
        before = sources(root)
        cache = root / ".reforge"
        cache.mkdir(exist_ok=True)
        if cache.is_symlink() or not cache.resolve().is_relative_to(root):
            raise ValueError("Invalid staging directory")
        with TemporaryDirectory(dir=cache) as temp:
            stage = Path(temp)
            for path in inventory(root):
                relative = path.relative_to(root)
                if relative.parts[0] == "reports" or path.is_relative_to(folder.resolve()):
                    continue
                target = stage / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, target)
            if sources(stage) != before:
                raise ValueError("Project changed during staging")
            edits = convert(root, stage, report, before, rule)
        report["files"] = [
            dict(
                file=name,
                **({"rule": report["rule"]} if rule is not None else {}),
                strategy="angular_schematic",
                confidence_score=None,
                action="delete" if data is None else "update",
                human_review_required=False,
            )
            for name, data in edits.items()
        ]
        if edits and not dry_run:
            publish(root, state, before, edits)
        if edits:
            report["status"] = "planned" if dry_run else "applied"
        else:
            report["status"] = "review" if report.get("review") else "no_changes"
        return report
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        report["error"] = str(exc)
        raise ValueError(f"{exc} (report: {folder / 'report.json'})") from exc
    finally:
        count = len(report["files"])
        report["summary"] = dict(
            total_files=count,
            auto_approved=count if report["status"] == "applied" else 0,
            flagged_for_review=count if report["status"] == "blocked" and count
            else len({f["file"] for f in report.get("review", [])}),
        )
        (folder / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
