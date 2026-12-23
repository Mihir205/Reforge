"""Build disposable npm workspaces from the checksum-verified browser examples."""

import json
import shutil
from pathlib import Path

import browser


def prepare(work, case):
    root = work / case
    src = root / "src"
    shutil.copytree(work / "inputs" / case, src / "app")
    shutil.copy2(browser.HERE / "check.cjs", root)
    (src / "main.ts").write_text("""
import 'zone.js';
import {platformBrowserDynamic} from '@angular/platform-browser-dynamic';
import {AppModule} from './app/app.module';
platformBrowserDynamic().bootstrapModule(AppModule);
""")
    deps = {
        f"@angular/{name}": "16.2.12"
        for name in (
            "core",
            "common",
            "compiler",
            "forms",
            "platform-browser",
            "platform-browser-dynamic",
        )
    }
    deps.update({"rxjs": "7.8.2", "tslib": "2.8.1", "zone.js": "0.13.3"})
    dev = {
        "@angular/cli": "16.2.16",
        "@angular/compiler-cli": "16.2.12",
        "typescript": "5.1.6",
        "esbuild": "0.25.10",
        "playwright-core": "1.55.0",
    }
    (root / "package.json").write_text(
        json.dumps(
            dict(
                name=case,
                private=True,
                dependencies=deps,
                devDependencies=dev,
                scripts={"build": "ngc -p tsconfig.json", "test": "node check.cjs"},
            )
        )
    )
    (root / "tsconfig.json").write_text(
        json.dumps(
            dict(
                compilerOptions=dict(
                    target="ES2022",
                    module="esnext",
                    moduleResolution="node",
                    experimentalDecorators=True,
                    outDir="dist",
                    skipLibCheck=True,
                ),
                angularCompilerOptions=dict(strictTemplates=True),
                files=["src/main.ts"],
            )
        )
    )
    (root / "angular.json").write_text(
        json.dumps(
            {
                "version": 1,
                "projects": {
                    "app": {
                        "root": "",
                        "sourceRoot": "src",
                        "projectType": "application",
                        "architect": {
                            "build": {
                                "builder": "@angular-devkit/build-angular:browser",
                                "options": {"tsConfig": "tsconfig.json", "main": "src/main.ts"},
                            }
                        },
                    }
                },
            }
        )
    )
    browser.run(
        root,
        shutil.which("npm"),
        "install",
        "--package-lock-only",
        "--ignore-scripts",
        "--no-audit",
        "--no-fund",
    )
    return root


def verify(work, case, cli, node18):
    import os
    import subprocess

    root = prepare(work, case)
    output = work / (case + "-upgrade")
    args = [
        cli,
        "upgrade",
        str(root),
        "--output",
        str(output),
        "--target",
        "20",
        "--node18",
        str(node18),
        "--control-flow",
    ]
    if case == "forms":
        with (root / "check.cjs").open("a") as stream:
            stream.write(
                "\nif (process.env.REFORGE_FAIL17 && "
                "require('@angular/core/package.json').version.startsWith('17.')) "
                "process.exit(3);\n"
            )
        failure = subprocess.run(args, env=dict(os.environ, REFORGE_FAIL17="1"), timeout=1200)
        assert failure.returncode
        error = json.loads((output / "failure.json").read_bytes())
        assert (error["major"], error["stage"]) == (17, "test")
        subprocess.run([*args, "--resume"], check=True, timeout=1800)
    else:
        subprocess.run(args, check=True, timeout=1800)
    history = output / "upgrade.json"
    rows = json.loads(history.read_bytes())
    assert [row["major"] for row in rows] == list(range(16, 21))
    assert len({(Path(row["path"]) / "snapshot.json").read_bytes() for row in rows}) == 1
    assert all(len(row["migrations"]) >= 2 for row in rows[1:])
    if case == "forms":
        subprocess.run([*args, "--rollback-to", "19"], check=True, timeout=120)
        assert json.loads(history.read_bytes()) == rows[:-1]
        subprocess.run([*args, "--resume"], check=True, timeout=600)
        last = json.loads(history.read_bytes())[-1]
        assert last["major"] == 20 and last["path"] != rows[-1]["path"]
        assert (Path(last["path"]) / "snapshot.json").read_bytes() == (
            Path(rows[0]["path"]) / "snapshot.json"
        ).read_bytes()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--cli", default="automigrate")
    parser.add_argument("--node18", type=Path, required=True)
    args = parser.parse_args()
    args.work.mkdir(parents=True)
    browser.fetch(args.work)
    for case in browser.CASES:
        verify(args.work, case, args.cli, args.node18)
