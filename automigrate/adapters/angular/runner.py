"""Execute sequential upgrades in new workspaces. Never replace the input tree."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import click

from automigrate.upgrades import copy_project as copy_project
from automigrate.upgrades import run_stages

from .dependencies import TARGETS, satisfies, target_versions
from .migrations import control_flow, migrate
from .peers import resolve
from .recovery import diagnose
from .upgrade import plan, read, requirements


def execute(path, args, env):
    process = subprocess.run(
        args,
        cwd=path,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=600,
        encoding="utf-8",
        errors="replace",
    )
    if process.returncode:
        raise ValueError(f"{args[1]} failed: " + (process.stdout + process.stderr)[-2500:])


def environment(major, node18):
    env = dict(
        os.environ,
        NG_CLI_ANALYTICS="false",
        # Keep ng update on the installed target CLI instead of downloading latest.
        NG_DISABLE_VERSION_CHECK="true",
        CI="true",
        npm_config_force="false",
        npm_config_legacy_peer_deps="false",
        npm_config_strict_peer_deps="true",
    )
    if major <= 17 and node18:
        env["PATH"] = str(node18.resolve()) + os.pathsep + env["PATH"]
    node = shutil.which("node", path=env["PATH"])
    if not node:
        raise ValueError("Node.js executable missing")
    version = subprocess.check_output([node, "--version"], text=True).strip().lstrip("v")
    req = requirements(major, int(TARGETS[major][0].split(".")[1]))["node"]
    if not any(satisfies(version, expr.strip().replace(",", " ")) for expr in req.split("||")):
        raise ValueError(f"Node {version} incompatible with Angular {major}. Need {req}")
    env["REFORGE_NODE"] = node
    return env


def install(folder, major, initial, env):
    path = folder / "package.json"
    pkg = read(path)
    extra = {}
    if not initial:
        targets = target_versions(pkg, major)
        extra = resolve(pkg, read(folder / "package-lock.json"), major, targets)
        targets.update(extra)
        for section in ("dependencies", "devDependencies"):
            for name in pkg.get(section, {}):
                if name in targets:
                    pkg[section][name] = targets[name]
        path.write_text(json.dumps(pkg, indent=2) + "\n", encoding="utf-8")
    npm = shutil.which("npm")
    if not npm:
        raise ValueError("npm required")
    args = [npm, "ci" if initial else "install", "--no-audit", "--no-fund"]
    try:
        execute(folder, args, env)
    except ValueError as exc:
        if not any(code in str(exc) for code in ("ETIMEDOUT", "EAI_AGAIN", "ECONNRESET")):
            raise
        execute(folder, args, env)
    core = read(folder / "node_modules/@angular/core/package.json")["version"]
    if int(core.split(".")[0]) != major or (not initial and core != TARGETS[major][0]):
        raise ValueError("Installed Angular differs from target")
    return extra


class AngularUpgrade:
    name = "angular"
    excludes = {".angular"}
    # Preserve 0.4.0 settings files, which predate framework selection.
    legacy_settings = True
    diagnose = staticmethod(diagnose)

    def __init__(self, node18):
        self.node18 = node18

    def current_major(self, root, target):
        pkg = read(root / "package.json")
        if (
            pkg.get("workspaces")
            or not (root / "angular.json").is_file()
            or not (root / "package-lock.json").is_file()
        ):
            raise ValueError("Expected a single Angular CLI project with an npm lockfile")
        if not all(pkg.get("scripts", {}).get(k) for k in ("build", "test")):
            raise ValueError("Noninteractive build and test scripts required")
        return int(plan(root, target)["versions"]["@angular/core"]["version"].split(".")[0])

    def environment(self, major):
        return environment(major, self.node18)

    def install(self, folder, major, initial, env):
        return install(folder, major, initial, env)

    def migrate(self, previous, folder, major, initial, env, extra, transform):
        actions = migrate(previous, folder, env, execute, extra) if not initial else []
        changed = control_flow(folder) if transform and major == 20 and not initial else []
        return dict(migrations=actions, control_flow=changed)

    def validate(self, folder, script, env):
        execute(folder, [shutil.which("npm"), "run", script], env)


def run_upgrade(
    root, output, target, node18, transform=False, resume=False, rollback=None, model=None
):
    return run_stages(
        AngularUpgrade(node18), root, output, target, transform, resume, rollback, model
    )


@click.command("upgrade")
@click.argument("project", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--target", required=True, type=click.IntRange(16, 20))
@click.option("--output", type=click.Path(path_type=Path))
@click.option("--node18", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--dry-run", is_flag=True)
@click.option(
    "--control-flow",
    "transform",
    is_flag=True,
    help="Convert eligible templates on reaching Angular 20",
)
@click.option("--resume", is_flag=True)
@click.option("--rollback-to", "rollback", type=click.IntRange(16, 20))
@click.option("--suggest", "model", help="Local Ollama model for failure guidance")
def upgrade(project, target, output, node18, dry_run, transform, resume, rollback, model):
    """Upgrade a trusted npm workspace in a separate output directory."""
    try:
        if sum((dry_run, resume, rollback is not None)) > 1:
            raise ValueError("Choose only one of dry-run, resume or rollback")
        if dry_run:
            result = plan(project, target)
        else:
            result = run_upgrade(
                project,
                output or project.resolve().with_name(project.resolve().name + "-upgrade"),
                target,
                node18,
                transform,
                resume,
                rollback,
                model,
            )
        click.echo(json.dumps(result, indent=2))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        raise click.ClickException(str(exc)) from exc
