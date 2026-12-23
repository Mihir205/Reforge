"""Read-only JavaScript application discovery. A match does not imply migration support."""

import json
import os
import re
from pathlib import Path

PACKAGES = {"angular": "@angular/core", "react": "react", "vue": "vue"}
LOCKS = {
    "package-lock.json": "npm",
    "yarn.lock": "yarn",
    "pnpm-lock.yaml": "pnpm",
    "bun.lock": "bun",
    "bun.lockb": "bun",
}
IGNORE = {
    ".git",
    "node_modules",
    ".angular",
    ".next",
    ".nuxt",
    ".venv",
    ".reforge",
    "coverage",
    "dist",
    "build",
    "reports",
    "vendor",
    ".yarn",
}
LANG = {
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
}


def read_object(path, warnings):
    if not path.is_file() or path.is_symlink():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(value, dict):
            return value
    except (ValueError, OSError):
        pass
    warnings.append(f"Invalid {path.name}")
    return {}


def mapping(value):
    return value if isinstance(value, dict) else {}


def inspect_app(root, base, files, lock_cache):
    warnings = []
    manifest = read_object(base / "package.json", warnings)
    deps = {}
    for section in ("peerDependencies", "devDependencies", "dependencies"):
        deps.update(mapping(manifest.get(section)))
    evidence = {}
    languages = set()

    def record(name, reason):
        evidence.setdefault(name, {}).setdefault(reason.split(":")[0], reason)

    for name, package in PACKAGES.items():
        if package in deps:
            record(name, f"manifest: package.json {package} {deps[package]}")
    for path in files:
        rel = path.relative_to(base).as_posix()
        if rel in ("angular.json", ".angular"):
            record("angular", f"config: {rel}")
        if rel in ("vue.config.js", "vue.config.ts", "vue.config.cjs"):
            record("vue", f"config: {rel}")
        if rel == "tsconfig.json":
            languages.add("TypeScript")
        suffix = path.suffix.lower()
        if suffix in LANG:
            languages.add(LANG[suffix])
        elif suffix not in (".html", ".vue"):
            continue
        try:
            with path.open(encoding="utf8", errors="replace") as stream:
                text = stream.read(65536)
        except OSError:
            warnings.append(f"Unreadable {rel}")
            continue
        if suffix == ".vue":
            record("vue", f"component: {rel}")
            if re.search(r'<script\b[^>]*\blang=["\']tsx?["\']', text):
                languages.add("TypeScript")
            elif "<script" in text:
                languages.add("JavaScript")
        if suffix == ".html" and re.search(r"\*ng(?:If|For)\b", text):
            record("angular", f"directive: {rel}")
        if suffix in LANG or suffix == ".vue":
            for name, package in PACKAGES.items():
                if re.search(
                    r"""(?m)^\s*(?:import\s+(?:[^;\n]*?\s+from\s+)?|(?:const|let|var)\s+[^;\n]*?=\s*require\(\s*)['"]"""
                    + re.escape(package)
                    + r"""(?:/|['"])""",
                    text,
                ):
                    record(name, f"import: {rel}")
    managers = set()
    manager_evidence = []
    directory = base
    lock = {}
    while True:
        pkg = manifest if directory == base else read_object(directory / "package.json", warnings)
        if isinstance(pkg.get("packageManager"), str):
            managers.add(pkg["packageManager"].split("@")[0])
            manager_evidence.append(
                str((directory / "package.json").relative_to(root)) + " packageManager"
            )
        for filename, manager in LOCKS.items():
            path = directory / filename
            if not path.is_file() or path.is_symlink():
                continue
            managers.add(manager)
            manager_evidence.append(path.relative_to(root).as_posix())
            if manager == "npm":
                if path not in lock_cache:
                    lock_cache[path] = read_object(path, warnings)
                lock = lock_cache[path]
        if directory == root or any((directory / f).is_file() for f in LOCKS):
            break
        directory = directory.parent
    if len(managers) > 1:
        warnings.append("Conflicting package managers")
    packages = mapping(lock.get("packages"))
    workspace_key = base.relative_to(directory).as_posix() if base != directory else ""
    locked_manifest = mapping(packages.get(workspace_key))
    for name, package in PACKAGES.items():
        if package not in deps and any(
            package in mapping(locked_manifest.get(section))
            for section in ("dependencies", "devDependencies", "peerDependencies")
        ):
            record(name, f"direct: package-lock.json {package}")
    matches = []
    for name, reasons in sorted(evidence.items()):
        package = PACKAGES[name]
        version = None
        folder = base
        while True:
            key = (folder / "node_modules" / package).relative_to(directory).as_posix()
            version = mapping(packages.get(key)).get("version")
            if version or folder == directory:
                break
            folder = folder.parent
        if not version:
            version = mapping(mapping(lock.get("dependencies")).get(package)).get("version")
        if version:
            record(name, f"lock: package-lock.json {package} {version}")
        matches.append(
            dict(
                framework=name,
                declared=deps.get(package),
                version=version,
                evidence=list(reasons.values()),
            )
        )
    status = "unknown" if not matches else "ambiguous" if len(matches) > 1 else "detected"
    return dict(
        path=base.relative_to(root).as_posix(),
        status=status,
        matches=matches,
        languages=sorted(languages),
        package_managers=sorted(managers),
        manager_evidence=manager_evidence,
        warnings=warnings,
    )


def discover(project):
    root = Path(project).resolve()
    groups = {root: []}
    owners = {root: root}
    for current, dirs, files in os.walk(root):
        base = Path(current)
        if "package.json" in files or "angular.json" in files:
            groups.setdefault(base, [])
            owners[base] = base
        owner = owners[base]
        if ".angular" in dirs and base == owner:
            groups[owner].append(base / ".angular")
        dirs[:] = sorted(d for d in dirs if d not in IGNORE and not (base / d).is_symlink())
        owners.update({base / d: owner for d in dirs})
        groups[owner].extend(base / f for f in sorted(files) if not (base / f).is_symlink())
    cache = {}
    return [
        inspect_app(root, base, files, cache)
        for base, files in groups.items()
        if base != root
        or len(groups) == 1
        or (root / "package.json").exists()
        or (root / "angular.json").exists()
    ]
