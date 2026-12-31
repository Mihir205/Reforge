"""Coordinate import moves and npm changes within a disposable stage."""

import difflib
import json
from pathlib import Path

from automigrate.adapters.npm_upgrade import NpmUpgrade, read
from automigrate.analysis.graph import build_graph, impact
from automigrate.analysis.index import SUFFIXES, inventory
from automigrate.rules.import_plan import MOVES, inspect_files
from automigrate.upgrades import SKIP


class ProjectUpgrade(NpmUpgrade):
    project_wide = True

    def __init__(self, name, *, entries=(), target_major=None):
        self.name = name
        self.entries = tuple(sorted(entries))
        if self.entries and name == "preact":
            raise ValueError("Mount entries apply only to React and Vue")
        self.move = move = MOVES[name]
        source = {name: move["source"], move["dependency"]: move["version"]}
        target = {name: move["target"]}
        if name == "react":
            target["react-dom"] = move["target"]
        self.packages = {
            int(move["source"].split(".")[0]): source,
            int(move["target"].split(".")[0]): target,
        }
        if name == "react" and target_major == 18:
            self.packages = {16: {"react": "16.14.0", "react-dom": "16.14.0"}, 18: source}

    def mounts(self, root, files):
        if not self.entries:
            return [self.entry(root)]
        paths = []
        for name in self.entries:
            relative = Path(name)
            path = root / relative
            if (
                relative.anchor
                or ".." in relative.parts
                or relative.as_posix() not in files
                or relative.suffix not in {".js", ".jsx", ".ts", ".tsx"}
                or not path.is_file()
                or path.resolve() != root.resolve() / relative
                or path in paths
            ):
                raise ValueError(f"Invalid or duplicate mount entry: {name}")
            paths.append(path)
        return paths

    def prepare(self, root, target):
        current = self.current_major(root, target)
        graph = build_graph(root, persist=False)
        for item in graph["unresolved"]:
            if item["reason"] == "dynamic module specifier":
                raise ValueError(f"Review dynamic dependency: {item}")
            ref = item["reference"].strip("'\"\x60")
            if ref.startswith(("./", "../")):
                asset = (root / item["source"]).parent / ref
                if (
                    asset.suffix in {".css", ".svg", ".png", ".jpg", ".jpeg", ".webp"}
                    and asset.resolve().is_relative_to(root.resolve())
                    and asset.is_file()
                ):
                    continue
                raise ValueError(f"Unresolved local dependency: {item}")
        host = self.move["host"]
        changes = {}
        migrations = []
        affected = set()

        def change(name, text, operation):
            migrations.append(dict(file=name, operation=operation))
            changes[name] = text
            if name in graph["files"]:
                affected.update(impact(graph, name)["affected"])

        if self.name != "preact":
            for entry in self.mounts(root, graph["files"]):
                path, _, mounted = self.edit(root, entry)
                change(path.relative_to(root).as_posix(), mounted, "mount")

        candidates = {}
        remaining = {}
        for path in inventory(root):
            relative = path.relative_to(root)
            if set(relative.parts) & (SKIP | self.excludes):
                continue
            name = relative.as_posix()
            if path.name in ("tsconfig.json", "jsconfig.json"):
                config = read(path)
                options = config.get("compilerOptions", {})
                if self.name == "react" and options.get("jsx") == "react":
                    if (
                        path.parent != root
                        or options.get("jsxFactory")
                        or options.get("jsxFragmentFactory")
                    ):
                        raise ValueError(f"Review custom JSX settings in {name}")
                    options["jsx"] = "react-jsx"
                    change(name, json.dumps(config, indent=2) + "\n", "jsx runtime")
                if host in json.dumps(config):
                    raise ValueError(f"Review legacy mapping in {name}")
            if path.suffix.lower() not in SUFFIXES:
                continue
            text = changes.get(name) or path.read_bytes().decode("utf8")
            if name not in changes and path.suffix.lower() not in (".html", ".vue"):
                if (self.name == "react" and "react-dom" in text and "render" in text) or (
                    self.name == "vue" and "$mount" in text
                ):
                    remaining[name] = text
            if host in text or "\\u" in text or "\\x" in text:
                if name not in graph["files"] or path.suffix.lower() in (".vue", ".html"):
                    if host in text:
                        raise ValueError(f"Review unsupported source in {name}")
                    continue
                candidates[name] = text

        if remaining:
            missing = self._mount_request(remaining=remaining)
            if missing:
                raise ValueError("Review unlisted mounts or add --entry for: " + ", ".join(missing))
        matched = False
        for name, result in inspect_files(self.name, candidates).items():
            if not result and host not in candidates[name]:
                continue
            if not result.get("output") or host in result["output"]:
                raise ValueError(f"Review {name}: {result.get('reason', 'unverified reference')}")
            change(name, result["output"], result["kind"])
            matched = True
        if not matched and self.name != "react":
            raise ValueError(f"No supported references to {host}")

        pkg = read(root / "package.json")
        for section in ("dependencies", "devDependencies"):
            deps = pkg.get(section, {})
            for package in self.packages[current]:
                if package in deps:
                    if package in self.packages[target]:
                        deps[package] = self.packages[target][package]
                    else:
                        del deps[package]
        if host in json.dumps(pkg):
            raise ValueError("Review legacy references in package.json")
        change("package.json", json.dumps(pkg, indent=2), "dependencies")
        return changes, dict(
            migrations=migrations, affected=sorted(affected), cycles=graph["cycles"]
        )

    def plan(self, root, target):
        changes, details = self.prepare(root, target)
        return dict(
            framework=self.name,
            source=self.packages[min(self.packages)],
            target=self.packages[target],
            checks=["npm run build", "npm run test"],
            diffs={
                name: "".join(
                    difflib.unified_diff(
                        (root / name).read_bytes().decode("utf8").splitlines(True),
                        text.splitlines(True),
                        fromfile=name,
                        tofile=name,
                    )
                )
                for name, text in changes.items()
            },
            **details,
        )

    def install(self, folder, major, initial, env):
        self.expected = {}
        self.details = {"migrations": []}
        if not initial:
            changes, self.details = self.prepare(folder, major)
            # Remove obsolete peer constraints while the staged manifest still
            # declares the compatible source version. Keep strict npm checks.
            removed = self.packages[min(self.packages)].keys() - self.packages[major].keys()
            if removed:
                self.npm(
                    folder,
                    env,
                    "uninstall",
                    *sorted(removed),
                    "--package-lock-only",
                    "--ignore-scripts",
                    "--no-audit",
                    "--no-fund",
                )
            for name, text in changes.items():
                self.expected[name] = text.encode("utf8")
                (folder / name).write_bytes(self.expected[name])
        versions = super().install(folder, major, initial, env)
        lock = read(folder / "package-lock.json")["packages"]
        if not initial:
            for package in removed:
                if "node_modules/" + package in lock:
                    raise ValueError(f"Legacy dependency remains in lockfile: {package}")
        for name, version in versions.items():
            if lock["node_modules/" + name]["version"] != version:
                raise ValueError(f"Lock mismatch for {name}")
        self.expected["package-lock.json"] = (folder / "package-lock.json").read_bytes()
        return versions

    def migrate(self, previous, folder, major, initial, env, extra, transform):
        return self.details

    def validate(self, folder, script, env):
        super().validate(folder, script, env)
        for name, text in self.expected.items():
            if (folder / name).read_bytes() != text:
                raise ValueError(f"Unexpected change to {name} during upgrade")
