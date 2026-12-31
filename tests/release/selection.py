"""Read pinned application metadata only. Never extract, install or run project code."""

import argparse
import io
import json
import re
import tarfile
from collections import Counter
from hashlib import sha256
from pathlib import Path, PurePosixPath
from urllib.request import urlopen

from semantic_version import NpmSpec, Version

from .validation import HERE, production_pins, validate_independent


def assess(framework, pkg, lock, angular, files):
    deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
    name = "@angular/core" if framework == "angular" else framework
    packages = lock.get("packages", {})
    version = packages.get("node_modules/" + name, {}).get("version")
    reasons = []
    if not version:
        reasons.append("missing modern framework lock")
    for package in (name, "react-dom", "@vue/composition-api", "preact-compat"):
        locked = packages.get("node_modules/" + package, {}).get("version")
        if package in deps and locked:
            try:
                matches = NpmSpec(deps[package]).match(Version(locked))
            except (TypeError, ValueError):
                matches = False
            if not matches:
                reasons.append(f"manifest and lock disagree for {package}")
    if framework == "angular":
        if version and not re.fullmatch(r"1[6-9]\.\d+\.\d+", version):
            reasons.append("unsupported Angular source")
        if not any(
            p.get("projectType") == "application"
            for p in angular.get("projects", {}).values()
            if isinstance(p, dict)
        ):
            reasons.append("no Angular application")
    else:
        from automigrate.adapters.project_upgrade import ProjectUpgrade
        from automigrate.adapters.vue.upgrade import VueUpgrade

        paths = [ProjectUpgrade(framework).packages]
        if framework == "react":
            paths.append(ProjectUpgrade("react", target_major=18).packages)
        if framework == "vue":
            paths.append(VueUpgrade.packages)
        if not any(
            all(
                k in deps and packages.get("node_modules/" + k, {}).get("version") == v
                for k, v in path[min(path)].items()
            )
            for path in paths
        ):
            reasons.append("unsupported dependency tuple")
        if framework != "preact" and not any(
            f"src/{stem}.{suffix}" in files
            for stem in ("index", "main")
            for suffix in ("js", "jsx", "ts", "tsx")
        ):
            reasons.append("missing standard mount entry")
    return dict(locked=version, reasons=reasons)


def inspect(pin, data):
    if sha256(data).hexdigest() != pin["sha256"]:
        raise ValueError("Candidate archive checksum mismatch")
    docs, files = {}, set()
    with tarfile.open(fileobj=io.BytesIO(data), mode="r|gz") as archive:
        for item in archive:
            path = PurePosixPath(item.name)
            if (
                not item.isfile()
                or len(path.parts) < 2
                or "node_modules" in path.parts
                or path.is_absolute()
                or ".." in path.parts
            ):
                continue
            key = PurePosixPath(*path.parts[1:])
            files.add(str(key))
            if key.name not in ("angular.json", "package.json", "package-lock.json"):
                continue
            if item.size > 12_000_000:
                continue
            try:
                doc = json.loads(archive.extractfile(item).read())
            except ValueError:
                continue
            if isinstance(doc, dict):
                docs[key] = doc
    roots = {}
    framework = pin["framework"]
    dep = "@angular/core" if framework == "angular" else framework
    for path, pkg in docs.items():
        if path.name != "package.json" or pkg.get("workspaces"):
            continue
        if not any(dep in (pkg.get(k) or {}) for k in ("dependencies", "devDependencies")):
            continue
        folder = path.parent
        lock = docs.get(folder / "package-lock.json")
        scripts = pkg.get("scripts") or {}
        if not lock or not all(
            isinstance(scripts.get(k), str) and scripts[k].strip() for k in ("build", "test")
        ):
            continue
        roots[str(folder)] = assess(
            framework,
            pkg,
            lock,
            docs.get(folder / "angular.json", {}),
            {
                str(PurePosixPath(f).relative_to(folder))
                for f in files
                if PurePosixPath(f).is_relative_to(folder)
            },
        )
    return dict(
        **pin,
        roots=roots,
        status=(
            "review"
            if any(not r["reasons"] for r in roots.values())
            else "incompatible"
            if roots
            else "missing prerequisites"
        ),
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    development = [p for p in production_pins() if not p["held_out"]]
    screened = {
        p["repo"]: p for p in json.loads((HERE / "candidate-audit.json").read_bytes())["projects"]
    }
    rows = []
    groups = {
        f: json.loads((HERE / f).read_bytes())
        for f in ("release-candidates.json", "replacement-pins.json")
    }
    validate_independent(
        development, [dict(p, held_out=True) for pins in groups.values() for p in pins]
    )
    for file, pins in groups.items():
        for pin in pins:
            repo = pin["repo"]
            if file == "release-candidates.json":
                prior = screened[repo]
                if not pin.items() <= prior.items():
                    raise ValueError("Stale candidate audit")
                if not prior["locked_roots"]:
                    rows.append(dict(**pin, roots={}, status="missing prerequisites"))
                    continue
            commit = pin.get("commit")
            ref = commit or "refs/tags/" + pin["tag"]
            cached = (
                args.cache / (commit + ".pinned" if commit else pin["sha256"] + ".tgz")
                if args.cache
                else None
            )
            if cached and cached.is_file():
                data = cached.read_bytes()
            else:
                with urlopen(f"https://codeload.github.com/{repo}/tar.gz/{ref}", timeout=120) as r:
                    data = r.read(80_000_000)
            rows.append(inspect(pin, data))
    counts = Counter(r["status"] for r in rows)
    print(counts)
    (HERE / "selection.json").write_text(
        json.dumps(dict(counts=counts, projects=rows), indent=2) + "\n", encoding="utf8"
    )


if __name__ == "__main__":
    main()
