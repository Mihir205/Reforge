"""Seed only reviewed Angular coordinates, never a downloaded app's manifest."""

import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from automigrate.adapters.angular.dependencies import TARGETS


def seed():
    for major, (core, cli, ts, zone) in TARGETS.items():
        deps = {
            f"@angular/{name}": core
            for name in (
                "core", "common", "compiler", "forms", "router", "animations",
                "platform-browser", "platform-browser-dynamic",
            )
        }
        deps.update({"rxjs": "7.8.2", "tslib": "2.8.1", "zone.js": zone})
        pkg = dict(
            name="isolated-angular",
            private=True,
            dependencies=deps,
            devDependencies={"@angular/cli": cli, "@angular/compiler-cli": core, "typescript": ts},
            scripts={"build": "node build.cjs", "test": "node test.cjs"},
        )
        dest = Path("/opt/angular") / str(major)
        dest.mkdir(parents=True)
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "package.json").write_text(json.dumps(pkg))
            subprocess.run(
                ["npm", "install", "--ignore-scripts", "--no-audit", "--no-fund",
                 "--strict-peer-deps", "--prefer-offline"],
                cwd=folder, check=True, timeout=600,
            )
            for name in ("package.json", "package-lock.json"):
                (dest / name).write_bytes((folder / name).read_bytes())


if __name__ == "__main__":
    seed()
