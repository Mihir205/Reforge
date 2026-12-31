"""Inventory npm applications and cache file-local compiler facts in SQLite."""

import hashlib
import json
import os
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, Field

from automigrate.frameworks import PROFILES

BRIDGE = Path(__file__).with_name("parse.mjs")
IGNORE = {".git", ".angular", ".next", ".nuxt", ".venv", ".reforge", "node_modules",
          "dist", "build", "out", "coverage", "__pycache__", ".turbo", ".cache"}
SUFFIXES = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts", ".html", ".vue"}
PACKAGES = {p.package: name for name, p in PROFILES.items()} | {"next": "next"}


class SourceFacts(BaseModel):
    elements: list[dict] = Field(default_factory=list)
    references: list[dict] = Field(default_factory=list)
    uses: list[dict] = Field(default_factory=list)
    symbols: list[dict] = Field(default_factory=list)
    imports: list[dict] = Field(default_factory=list)
    exports: list[str] = Field(default_factory=list)
    components: list[dict] = Field(default_factory=list)
    directives: list[dict] = Field(default_factory=list)
    diagnostics: list[str] = Field(default_factory=list)


class ProjectIndex(BaseModel):
    root: str
    applications: list[dict]
    files: dict[str, SourceFacts]
    diagnostics: list[str]
    reused: int = 0


class Parser(Protocol):
    def fingerprint(self) -> bytes: ...
    def parse(self, sources: dict[str, str]) -> list[SourceFacts]: ...


class CompilerParser:
    def __init__(self):
        self.root = Path(os.getenv("REFORGE_ANGULAR_ROOT", BRIDGE.parents[2] / "fixtures/angular-baseline"))

    def fingerprint(self):
        digest = hashlib.sha256(BRIDGE.read_bytes())
        digest.update(BRIDGE.with_name("vue.mjs").read_bytes())
        for package in ("typescript", "@angular/compiler", "@vue/compiler-sfc"):
            manifest = self.root / "node_modules" / package / "package.json"
            if manifest.is_file():
                digest.update(manifest.read_bytes())
        return digest.digest()

    def parse(self, sources):
        batch = [{"path": path, "source": text} for path, text in sources.items()]
        result = subprocess.run(
            ["node", str(BRIDGE), str(self.root.resolve())], input=json.dumps(batch),
            capture_output=True, encoding="utf-8", timeout=120,
        )
        if result.returncode:
            raise ValueError("Indexing requires Node, TypeScript and @angular/compiler. "
                             "Run npm ci --prefix fixtures/angular-baseline or configure "
                             "REFORGE_ANGULAR_ROOT. " + result.stderr[:400])
        return [SourceFacts.model_validate(item) for item in json.loads(result.stdout)]


def inventory(root):
    for directory, dirs, files in os.walk(root):
        base = Path(directory)
        dirs[:] = sorted(d for d in dirs if d not in IGNORE and not (base / d).is_symlink())
        for name in sorted(files):
            path = base / name
            if not path.is_symlink() and path.is_file():
                yield path


def applications(root, paths, diagnostics):
    def read(path):
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict):
                return data
            diagnostics.append(f"{path}: expected JSON object")
        except (ValueError, OSError) as exc:
            diagnostics.append(f"{path}: {exc}")
        return {}

    apps = []
    locks = {p.parent: read(p) for p in paths if p.name == "package-lock.json"}
    for path in paths:
        if path.name not in {"package.json", "angular.json"}:
            continue
        base = path.parent
        data = read(path)
        if path.name == "angular.json":
            for name, config in data.get("projects", {}).items():
                if not isinstance(config, dict):
                    continue
                targets = config.get("architect", config.get("targets", {}))
                options = targets.get("build", {}).get("options", {})
                apps.append({"kind": "angular-project", "name": name,
                             "root": (base / config.get("root", "")).relative_to(root).as_posix(),
                             "source": config.get("sourceRoot"),
                             "entry": options.get("browser", options.get("main"))})
            continue

        frameworks = {}
        for package, framework in PACKAGES.items():
            declared = next((data[k][package] for k in ("dependencies", "devDependencies",
                             "peerDependencies") if package in data.get(k, {})), None)
            if not declared:
                continue
            installed = locked = None
            current = base
            while current.is_relative_to(root):
                manifest = current / "node_modules" / package / "package.json"
                if not installed and manifest.is_file():
                    installed = read(manifest).get("version")
                if not locked:
                    for parent in (current, *current.parents):
                        if parent not in locks:
                            continue
                        lock = locks[parent]
                        key = manifest.parent.relative_to(parent).as_posix()
                        locked = lock.get("packages", {}).get(key, {}).get("version")
                        if current == parent and not locked:
                            locked = lock.get("dependencies", {}).get(package, {}).get("version")
                        if locked:
                            break
                if current == root:
                    break
                current = current.parent
            frameworks[framework] = dict(declared=declared, installed=installed, locked=locked)
        apps.append({"kind": "package", "root": base.relative_to(root).as_posix(),
                     "name": data.get("name", base.name), "frameworks": frameworks,
                     "workspaces": data.get("workspaces", []),
                     "source": "src" if (base / "src").is_dir() else ".",
                     "entry": data.get("main") or data.get("module") or next(
                         (s for s in ("src/main.ts", "src/main.tsx", "src/index.js", "src/index.tsx")
                          if (base / s).is_file()), None)})
    return apps


def build_index(root: Path, *, persist=False, parser: Parser | None = None) -> ProjectIndex:
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Expected a project directory")
    parser = parser or CompilerParser()
    paths = list(inventory(root))
    diagnostics = []
    apps = applications(root, paths, diagnostics)
    database = ":memory:"
    if persist:
        cache = root / ".reforge"
        if cache.is_symlink() or cache.resolve() != cache:
            raise ValueError("Refusing redirected analysis cache")
        cache.mkdir(exist_ok=True)
        database = cache / "index.sqlite3"
        for suffix in ("", "-wal", "-shm", "-journal"):
            file = Path(str(database) + suffix)
            if file.is_symlink() or (file.exists() and file.stat().st_nlink != 1):
                raise ValueError("Refusing linked analysis database")
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, digest TEXT, facts TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS project(snapshot TEXT)")
        prior = dict(db.execute("SELECT path,digest FROM files"))
        facts = {}
        pending = {}
        hashes = {}
        fingerprint = parser.fingerprint()
        reused = 0
        pending_bytes = 0

        def flush():
            for name, parsed in zip(pending, parser.parse(pending), strict=True):
                facts[name] = parsed
                db.execute("INSERT OR REPLACE INTO files VALUES (?, ?, ?)",
                           (name, hashes[name], parsed.model_dump_json()))
            pending.clear()
            hashes.clear()

        for path in paths:
            if path.suffix.lower() not in SUFFIXES or path.name.endswith((".min.js", ".generated.ts")):
                continue
            name = path.relative_to(root).as_posix()
            try:
                raw = path.read_bytes()
                digest = hashlib.sha256(fingerprint + raw).hexdigest()
                if prior.get(name) == digest:
                    row = db.execute("SELECT facts FROM files WHERE path=?", (name,)).fetchone()
                    facts[name] = SourceFacts.model_validate_json(row[0])
                    reused += 1
                else:
                    pending[name] = raw.decode("utf-8-sig")
                    hashes[name] = digest
                    pending_bytes += len(raw)
            except (UnicodeError, OSError) as exc:
                diagnostics.append(f"{name}: {exc}")
            if len(pending) >= 4096 or pending_bytes >= 4 * 1024 * 1024:
                flush()
                pending_bytes = 0
        if pending:
            flush()
        db.executemany("DELETE FROM files WHERE path=?", [(p,) for p in prior.keys() - facts.keys()])

        # Recompute ownership after cache lookup so deleted templates are detected.
        for name, record in facts.items():
            for component in record.components:
                if "templateUrl" in component:
                    target = (root / name).parent.joinpath(component["templateUrl"]).resolve()
                    relative = target.relative_to(root).as_posix() if target.is_relative_to(root) else None
                    if relative in facts:
                        component["template_path"] = relative
                    else:
                        diagnostics.append(f"{name}: unresolved template {component['templateUrl']}")
        index = ProjectIndex(root=str(root), applications=apps, files=dict(sorted(facts.items())),
                             diagnostics=diagnostics, reused=reused)
        if persist:
            db.execute("DELETE FROM project")
            db.execute("INSERT INTO project VALUES (?)", (index.model_dump_json(),))
        return index


def load_index(root: Path) -> ProjectIndex:
    with closing(sqlite3.connect((root / ".reforge/index.sqlite3").resolve().as_uri() + "?mode=ro",
                                 uri=True)) as db:
        snapshot, = db.execute("SELECT snapshot FROM project").fetchone()
        return ProjectIndex.model_validate_json(snapshot)
