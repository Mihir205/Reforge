"""Coordinate import moves and npm changes within a disposable stage."""

import difflib
import json

from automigrate.adapters.npm_upgrade import NpmUpgrade, read
from automigrate.analysis.graph import build_graph, impact
from automigrate.analysis.index import SUFFIXES, inventory
from automigrate.rules.import_plan import MOVES, inspect_files
from automigrate.upgrades import SKIP


class ProjectUpgrade(NpmUpgrade):
    project_wide = True

    def __init__(self, name):
        self.name = name
        self.move = move = MOVES[name]
        source = {name: move["source"], move["dependency"]: move["version"]}
        target = {name: move["target"]}
        if name == "react":
            target["react-dom"] = move["target"]
        self.packages = {
            int(move["source"].split(".")[0]): source,
            int(move["target"].split(".")[0]): target,
        }

    def prepare(self, root, target):
        current = self.current_major(root, target)
        graph = build_graph(root, persist=False)
        for item in graph["unresolved"]:
            if item["reason"] == "dynamic module specifier":
                raise ValueError(f"Review dynamic dependency: {item}")
            if item["reference"].strip("'\"\x60").startswith(("./", "../")):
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
            path, _, mounted = self.edit(root)
            change(path.relative_to(root).as_posix(), mounted, "mount")

        candidates = {}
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
            if host in text or "\\u" in text or "\\x" in text:
                if name not in graph["files"] or path.suffix.lower() in (".vue", ".html"):
                    if host in text:
                        raise ValueError(f"Review unsupported source in {name}")
                    continue
                candidates[name] = text

        matched = False
        for name, result in inspect_files(self.name, candidates).items():
            if not result and host not in candidates[name]:
                continue
            if not result.get("output") or host in result["output"]:
                raise ValueError(f"Review {name}: {result.get('reason', 'unverified reference')}")
            change(name, result["output"], result["kind"])
            matched = True
        if not matched:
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
            for name, text in changes.items():
                self.expected[name] = text.encode("utf8")
                (folder / name).write_bytes(self.expected[name])
        versions = super().install(folder, major, initial, env)
        lock = read(folder / "package-lock.json")["packages"]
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
