"""Run official migrations once in each fresh target workspace."""

from .upgrade import read


def migrate(previous, folder, env, execute, extra=()):
    cli = folder / "node_modules/@angular/cli/bin/ng.js"
    actions = []
    for name in ("@angular/cli", "@angular/core", *extra):
        old = read(previous / "node_modules" / name / "package.json")["version"]
        manifest = read(folder / "node_modules" / name / "package.json")
        new = manifest["version"]
        if old == new or not manifest.get("ng-update", {}).get("migrations"):
            continue
        args = [
            env["REFORGE_NODE"],
            str(cli),
            "update",
            name,
            "--migrate-only",
            "--from",
            old,
            "--to",
            new,
        ]
        execute(folder, args, env)
        actions.append({"package": name, "from": old, "to": new})
    return actions


def control_flow(folder):
    from automigrate.mcp_server.tools.apply_ast_transform import apply_ast_transform
    from automigrate.mcp_server.tools.scan_project import scan_project

    scan = scan_project(str(folder), framework="angular", migration_type="control_flow")
    if scan.ambiguous_count:
        raise ValueError("Control flow requires manual review. Retry without --control-flow")
    changed = []
    for name in sorted({item.file_path for item in scan.results}):
        path = folder / name
        result = apply_ast_transform(str(path))
        if not result.success or result.patterns_skipped_ambiguous:
            raise ValueError(f"Cannot transform {name}")
        if result.was_modified:
            path.write_text(result.transformed_content, encoding="utf-8")
            changed.append(name)
    return changed
