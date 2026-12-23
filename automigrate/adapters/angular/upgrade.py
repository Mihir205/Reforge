"""Read-only Angular upgrade plans for a single npm package root."""

import json
from pathlib import Path
import re
import subprocess

import click
from packaging.specifiers import SpecifierSet
from .dependencies import dependency_graph, target_versions

# https://angular.dev/reference/versions
# Indexed by minor. Each entry is the exclusive TypeScript upper bound.
TS = {
    16: ("4.9.3", ["5.1", "5.2", "5.2"]),
    17: ("5.2", ["5.3", "5.4", "5.4", "5.5"]),
    18: ("5.4", ["5.5", "5.6", "5.6"]),
    19: ("5.5", ["5.7", "5.8", "5.9"]),
    20: ("5.8", ["5.9", "5.9", "6.0", "6.0"]),
}
NODE = {
    16: ">=16.14,<17 || >=18.10,<19",
    17: ">=18.13,<19 || >=20.9,<21",
    18: ">=18.19.1,<19 || >=20.11.1,<21 || >=22,<23",
    19: ">=18.19.1,<19 || >=20.11.1,<21 || >=22,<23",
    20: ">=20.19,<21 || >=22.12,<23 || >=24,<25",
}


def requirements(major, minor):
    low, limits = TS[major]
    if minor >= len(limits):
        raise ValueError(f"Unknown Angular minor {major}.{minor}")
    return {"node": NODE[major], "typescript": f">={low},<{limits[minor]}",
            "rxjs": ">=6.5.3,<7 || >=7.4,<8"}


def read(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected an object in {path}")
    return data


def exact(value):
    return isinstance(value, str) and re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", value)


def inventory(root):
    pkg = read(root / "package.json")
    lockfile = root / "package-lock.json"
    lock = read(lockfile) if lockfile.exists() else {}
    versions, warnings = {}, []
    for name in ("@angular/core", "@angular/cli", "typescript", "rxjs", "zone.js"):
        declared = next((pkg[k][name] for k in ("dependencies", "devDependencies", "peerDependencies")
                         if name in pkg.get(k, {})), None)
        key = f"node_modules/{name}"
        manifest = root / key / "package.json"
        installed = read(manifest).get("version") if manifest.exists() else None
        locked = (lock.get("packages", {}).get(key, {}).get("version")
                  or lock.get("dependencies", {}).get(name, {}).get("version"))
        if installed and locked and installed != locked:
            warnings.append(f"{name} installed {installed} differs from lock {locked}")
        if not installed:
            warnings.append(f"{name} installation unverified")
        value = installed or locked or declared
        versions[name] = dict(declared=declared, installed=installed, locked=locked,
                              version=value if exact(value) else None)
    try:
        node = subprocess.check_output(["node", "--version"], text=True, timeout=10).strip().lstrip("v")
    except (OSError, subprocess.SubprocessError):
        node = None
    versions["node"] = {"version": node if exact(node) else None}
    return versions, warnings, pkg.get("scripts", {})


def mismatches(versions, required):
    return [name for name, ranges in required.items()
            if not versions[name]["version"] or not any(
                versions[name]["version"] in SpecifierSet(option.strip())
                for option in ranges.split("||"))]


def plan(root, target):
    pkg = read(root / "package.json")
    lock = root / "package-lock.json"
    edges = dependency_graph(pkg, read(lock) if lock.exists() else {})
    versions, warnings, scripts = inventory(root)
    core = versions["@angular/core"]["version"]
    if not core:
        raise ValueError("Cannot resolve exact @angular/core version. Check package.json, "
                         "package-lock.json or install dependencies.")
    major, minor, _ = map(int, core.split("."))
    if major not in TS or target not in TS or target < major:
        raise ValueError("Supported plans cover Angular 16–20 without downgrades")
    cli = versions["@angular/cli"]["version"]
    if not cli or int(cli.split(".")[0]) != major:
        warnings.append("Resolve missing or mismatched Angular CLI major before updating")
    current = requirements(major, minor)
    for name in mismatches(versions, current):
        warnings.append(f"{name} missing or incompatible with Angular {core}: {current[name]}")
    verify = []
    for script in ("build", "test"):
        if scripts.get(script):
            verify.append(f"npm run {script}")
        else:
            warnings.append(f"Missing npm {script} script. Define a verification command")
    steps = []
    for dest in range(major + 1, target + 1):
        last = len(TS[dest][1]) - 1
        required = requirements(dest, last)
        steps.append(dict(source=dest-1, target=dest, expected_minor=f"{dest}.{last}.x",
                          packages=target_versions(pkg, dest),
                          requirements=required, incompatible_with_snapshot=mismatches(versions, required),
                          command=f"npx ng update @angular/cli@^{dest} @angular/core@^{dest}",
                          verify=verify))
    return dict(versions=versions, current_requirements=current, target=target, edges=edges,
                conflicts=[e for e in edges if e["compatible"] is False],
                warnings=warnings, steps=steps)


@click.command("angular-plan")
@click.argument("project", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--target", required=True, type=click.IntRange(16, 20), help="Target Angular major")
def angular_plan(project, target):
    """Print an advisory JSON upgrade plan without running updates."""
    try:
        result = plan(project, target)
    except (ValueError, OSError, AttributeError, TypeError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps(result, indent=2))
