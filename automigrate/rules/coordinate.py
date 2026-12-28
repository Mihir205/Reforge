"""Review and apply a checked set of import and re-export moves."""

import difflib
import json
import subprocess
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from automigrate.agent.files import replace_bytes, save_backup
from automigrate.analysis.graph import build_graph, impact
from automigrate.analysis.index import CompilerParser, inventory
from automigrate.frameworks import PACKAGES
from automigrate.mcp_server.tools.secrets_scan import run_secrets_scan

from .registry import digest


def compile_moves(root, rule, *, verify=False):
    package = PACKAGES[rule.framework]
    manifest = root / "node_modules" / package / "package.json"
    installed = json.loads(manifest.read_text(encoding="utf-8"))
    if installed.get("version") != rule.target_version or installed.get("name", package) != package:
        raise ValueError("Install the exact target version before coordinating moves")
    request = dict(
        root=str(root),
        packageName=package,
        destination=rule.destination,
        host=rule.host,
        symbols=getattr(rule, "symbols", [rule.symbol]),
        grouped=hasattr(rule, "symbols"),
        verify=verify,
    )
    proc = subprocess.run(
        ["node", Path(__file__).with_suffix(".mjs"), CompilerParser().root.resolve()],
        input=json.dumps(request),
        capture_output=True,
        encoding="utf-8",
        timeout=120,
    )
    if proc.returncode:
        raise ValueError("TypeScript check failed: " + proc.stderr[:1200])
    data = json.loads(proc.stdout)
    if data["review"]:
        raise ValueError("Unresolved moves require review: " + ", ".join(data["review"]))
    return data["edits"]


def fingerprint(root, rule):
    files = {}
    for path in inventory(root):
        if path.suffix in {
            ".ts",
            ".tsx",
            ".js",
            ".jsx",
            ".mjs",
            ".cjs",
            ".mts",
            ".cts",
            ".vue",
            ".html",
            ".json",
        }:
            files[path.relative_to(root).as_posix()] = sha256(path.read_bytes()).hexdigest()
    return dict(project=str(root), rule=digest(rule), files=files)


def coordinate(root, rule, output, apply_digest=None):
    root = root.resolve()
    before = fingerprint(root, rule)
    moves = compile_moves(root, rule)
    if not moves:
        if apply_digest is not None:
            raise ValueError("Stale plan, no matching moves")
        return dict(status="no_matches", changed=0)
    graph = build_graph(root, persist=False)
    edits, changes = {}, {}
    for name, move in moves.items():
        path = root / name
        if path.resolve() != path or name not in before["files"] or name not in graph["files"]:
            raise ValueError(f"Untracked or linked input: {name}")
        data = path.read_bytes()
        if data.decode("utf-8-sig") != move["before"]:
            raise ValueError(f"Input changed during planning: {name}")
        if not run_secrets_scan(name, move["after"]).passed:
            raise ValueError(f"Secrets check blocked {name}")
        encoding = "utf-8-sig" if data.startswith(b"\xef\xbb\xbf") else "utf-8"
        edits[name] = data, move["after"].encode(encoding)
        changes[name] = dict(
            kind=move["kind"],
            affected=impact(graph, name)["affected"],
            diff="".join(
                difflib.unified_diff(
                    move["before"].splitlines(True),
                    move["after"].splitlines(True),
                    fromfile=name,
                    tofile=name,
                )
            ),
        )
    token = sha256(json.dumps([before, changes], sort_keys=True).encode()).hexdigest()
    if fingerprint(root, rule) != before:
        raise ValueError("Project changed during planning")
    if apply_digest is None:
        return dict(status="preview", changed=0, plan=token, changes=changes)
    if token != apply_digest:
        raise ValueError("Stale or mismatched plan. Preview again")
    run_id = "run_" + uuid4().hex
    folder = output.resolve() / run_id
    state = dict(output_dir=str(folder.parent), run_id=run_id, project_path=str(root))
    for name, (original, migrated) in edits.items():
        save_backup(state, name, original, migrated)
    staged = []
    try:
        for name, (original, migrated) in edits.items():
            path = root / name
            if path.resolve() != path or path.read_bytes() != original:
                raise ValueError(f"Concurrent edit to {name}")
            replace_bytes(path, migrated)
            staged.append(name)
        compile_moves(root, rule, verify=True)
        for name, (_, migrated) in edits.items():
            before["files"][name] = sha256(migrated).hexdigest()
        current = fingerprint(root, rule)
        if folder.is_relative_to(root):
            prefix = folder.relative_to(root).as_posix() + "/"
            current["files"] = {
                k: v for k, v in current["files"].items() if not k.startswith(prefix)
            }
        if current != before:
            raise ValueError("Project changed during validation")
        (folder / "coordinate.json").write_text(
            json.dumps(dict(plan=token, rule=digest(rule), changes=changes), indent=2),
            encoding="utf-8",
        )
    except BaseException:
        conflicts = []
        for name in reversed(staged):
            path = root / name
            try:
                if path.resolve() != path or path.read_bytes() != edits[name][1]:
                    conflicts.append(name)
                else:
                    replace_bytes(path, edits[name][0])
            except OSError:
                conflicts.append(name)
        if conflicts:
            raise ValueError(f"Manual recovery required for {conflicts}. Backups in {folder}")
        raise
    return dict(status="applied", changed=len(edits), run_dir=str(folder), plan=token)
