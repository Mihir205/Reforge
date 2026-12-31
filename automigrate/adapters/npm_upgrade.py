"""Shared npm operations for single-entry browser application upgrades."""

import difflib
import json
import os
import shutil
import subprocess
from pathlib import Path

from automigrate.analysis.index import CompilerParser
from automigrate.upgrades import save


def read(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected object in {path}")
    return data


class NpmUpgrade:
    legacy_settings = False
    excludes = {"build", ".vite", ".cache", ".next", ".nuxt"}
    packages: dict
    name: str
    operation: str

    def entry(self, root):
        paths = [
            root / "src" / (stem + suffix)
            for stem in ("index", "main")
            for suffix in (".js", ".jsx", ".ts", ".tsx")
        ]
        matches = [p for p in paths if p.is_file()]
        if len(matches) != 1 or matches[0].is_symlink() or matches[0].parent.is_symlink():
            raise ValueError("Expected one src/main or src/index JS, JSX, TS or TSX entry")
        return matches[0]

    def current_major(self, root, target):
        source, dest = self.packages
        if target != dest:
            raise ValueError(f"Supported {self.name} path is {source} to {dest}")
        pkg = read(root / "package.json")
        if pkg.get("workspaces") or not (root / "package-lock.json").is_file():
            raise ValueError("Expected one npm application with a package-lock.json")
        if not all(pkg.get("scripts", {}).get(k) for k in ("test", "build")):
            raise ValueError("Noninteractive build and test scripts required")
        deps = pkg.get("dependencies", {}) | pkg.get("devDependencies", {})
        frameworks = {"@angular/core", "vue", "react"}
        if getattr(self, "project_wide", False):
            frameworks.add("preact")
        if frameworks.intersection(deps) != {self.name}:
            raise ValueError("Expected one matching framework")
        lock = read(root / "package-lock.json").get("packages", {})
        for name, version in self.packages[source].items():
            if name not in deps or lock.get("node_modules/" + name, {}).get("version") != version:
                raise ValueError(f"Requires directly declared {name} locked at {version}")
        return source

    def _mount_request(self, **payload):
        result = subprocess.run(
            [
                "node",
                str(Path(__file__).with_name("mount.mjs")),
                str(CompilerParser().root.resolve()),
            ],
            input=json.dumps(dict(framework=self.name, **payload)),
            encoding="utf8",
            capture_output=True,
            timeout=60,
        )
        if result.returncode:
            if "Unsupported or ambiguous" in result.stderr:
                raise ValueError(
                    f"Unsupported or ambiguous mount in {payload['file']}. Review manually."
                )
            raise ValueError(
                "Cannot parse mount. Check compiler installation. " + result.stderr[:300]
            )
        return json.loads(result.stdout)

    def edit(self, root, path=None):
        path = path or self.entry(root)
        source = path.read_bytes().decode("utf8")
        return path, source, self._mount_request(file=path.name, source=source)

    def plan(self, root, target):
        current = self.current_major(root, target)
        path, source, changed = self.edit(root)
        name = path.relative_to(root).as_posix()
        return dict(
            framework=self.name,
            source=self.packages[current],
            target=self.packages[target],
            migration=self.operation,
            file=name,
            checks=["npm run build", "npm run test"],
            diff="".join(
                difflib.unified_diff(
                    source.splitlines(True), changed.splitlines(True), fromfile=name, tofile=name
                )
            ),
        )

    def environment(self, major):
        return dict(
            os.environ,
            CI="true",
            npm_config_force="false",
            npm_config_strict_peer_deps="true",
            npm_config_legacy_peer_deps="false",
        )

    def npm(self, folder, env, *args):
        npm = shutil.which("npm")
        if not npm:
            raise ValueError("npm required")
        result = subprocess.run(
            [npm, *args],
            cwd=folder,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=600,
            encoding="utf8",
            errors="replace",
        )
        if result.returncode:
            raise ValueError(
                f"npm {' '.join(args)} failed: " + (result.stdout + result.stderr)[-2000:]
            )

    def install(self, folder, major, initial, env):
        versions = self.packages[major]
        manifest = folder / "package.json"
        pkg = read(manifest)
        if not initial:
            for section in ("dependencies", "devDependencies"):
                for name in pkg.get(section, {}):
                    if name in versions:
                        pkg[section][name] = versions[name]
            save(manifest, pkg)
        self.npm(folder, env, "ci" if initial else "install", "--no-audit", "--no-fund")
        for name, version in versions.items():
            if read(folder / "node_modules" / name / "package.json")["version"] != version:
                raise ValueError(f"Installed {name} differs from {version}")
        return versions

    def migrate(self, previous, folder, major, initial, env, extra, transform):
        if initial:
            return {"migrations": []}
        path, _, changed = self.edit(folder)
        path.write_bytes(changed.encode("utf8"))
        return {
            "migrations": [dict(operation=self.operation, file=path.relative_to(folder).as_posix())]
        }

    def validate(self, folder, script, env):
        self.npm(folder, env, "run", script)

    def diagnose(self, output, major, stage, error, model):
        save(
            output / "failure.json",
            dict(
                framework=self.name,
                major=major,
                stage=stage,
                advice="Review the failing stage in the copy before retrying with --resume.",
            ),
        )
