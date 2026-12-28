"""Opt-in browser release checks using pinned upstream Angular example sources."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

BASE = "https://raw.githubusercontent.com/angular/angular/16.2.12/aio/content/examples"
MATRIX = [
    ("16.2.12", "5.1.6", "0.13.3"),
    ("17.3.12", "5.4.5", "0.14.10"),
    ("18.2.14", "5.5.4", "0.14.10"),
    ("19.2.15", "5.8.3", "0.15.1"),
    ("20.3.0", "5.9.2", "0.15.1"),
]
CASES = {"toh-pt2": "heroes", "forms": "hero-form"}
HERE = Path(__file__).parent.resolve()


def run(root, *cmd, capture=False):
    result = subprocess.run(
        cmd,
        cwd=root,
        timeout=240,
        check=True,
        stdout=subprocess.PIPE if capture else None,
        encoding="utf-8",
    )
    return result.stdout


def install(work, matrix=MATRIX):
    for version, ts, zone in matrix:
        root = work / version
        root.mkdir(exist_ok=True)
        packages = [
            "compiler",
            "compiler-cli",
            "common",
            "core",
            "forms",
            "platform-browser",
            "platform-browser-dynamic",
        ]
        deps = {"@angular/" + name: version for name in packages}
        deps.update(
            {
                "typescript": ts,
                "zone.js": zone,
                "rxjs": "7.8.2",
                "tslib": "2.8.1",
                "playwright-core": "1.55.0",
                "esbuild": "0.25.10",
            }
        )
        if version.startswith(("16.", "17.")):
            deps["node-win-x64"] = "18.20.8"
        (root / "package.json").write_text(json.dumps({"private": True, "dependencies": deps}))
        run(root, shutil.which("npm"), "install", "--ignore-scripts", "--no-audit", "--no-fund")
        print("Installed", version, flush=True)


def fetch(work):
    hashes = {}
    for case, component in CASES.items():
        paths = ["app.module.ts", "hero.ts"]
        if case == "toh-pt2":
            paths.append("mock-heroes.ts")
        for stem in ("app", f"{component}/{component}"):
            paths.extend(f"{stem}.component.{suffix}" for suffix in ("ts", "html", "css"))
        for path in paths:
            dest = work / "inputs" / case / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists():
                with urlopen(f"{BASE}/{case}/src/app/{path}", timeout=40) as response:
                    dest.write_bytes(response.read())
            hashes[case + "/" + path] = hashlib.sha256(dest.read_bytes()).hexdigest()
    manifest = HERE / "sources.json"
    if hashes != json.loads(manifest.read_text()):
        raise ValueError("Upstream sources differ from the reviewed snapshot")
    (work / "sources.json").write_text(json.dumps(hashes, indent=2))


def prepare(work, version, case):
    root = Path(tempfile.mkdtemp(prefix=case + "-", dir=work / version))
    src = root / "src"
    shutil.copytree(work / "inputs" / case, src / "app")
    if int(version[:2]) >= 19:
        for path in src.rglob("*.component.ts"):
            path.write_text(
                path.read_text().replace("@Component({", "@Component({standalone: false,")
            )
    (src / "main.ts").write_text("""
import 'zone.js';
import {platformBrowserDynamic} from '@angular/platform-browser-dynamic';
import {AppModule} from './app/app.module';
platformBrowserDynamic().bootstrapModule(AppModule);
""")
    shutil.copy2(HERE / "check.cjs", root)
    (root / "tsconfig.json").write_text(
        json.dumps(
            {
                "compilerOptions": {
                    "target": "ES2022",
                    "module": "esnext",
                    "moduleResolution": "node",
                    "experimentalDecorators": True,
                    "outDir": "dist",
                    "skipLibCheck": True,
                },
                "angularCompilerOptions": {"strictTemplates": True},
                "files": ["src/main.ts"],
            }
        )
    )
    dependencies = json.loads((root.parent / "package.json").read_text())["dependencies"]
    (root / "package.json").write_text(
        json.dumps(
            {
                "name": case,
                "private": True,
                "dependencies": dependencies,
                "scripts": {
                    "test": (
                        "node ../node_modules/@angular/compiler-cli/bundles/src/bin/ngc.js "
                        "-p tsconfig.json && node check.cjs"
                    )
                },
            }
        )
    )
    return root


def verify_plan(root, cli, version, node):
    env = os.environ.copy()
    if isinstance(node, Path):
        env["PATH"] = str(node.parent) + os.pathsep + env["PATH"]
    plan = json.loads(
        subprocess.check_output(
            [cli, "angular-plan", str(root), "--target", "20"], cwd=root, env=env, timeout=60
        )
    )
    assert plan["versions"]["@angular/core"]["version"] == version
    assert [s["target"] for s in plan["steps"]] == list(range(int(version[:2]) + 1, 21))
    return len(plan["steps"])


def check(work, version, case, cli):
    root = prepare(work, version, case)
    modules = root.parent / "node_modules"
    node = modules / "node-win-x64/bin/node.exe" if version[:2] in ("16", "17") else "node"
    start = time.perf_counter()
    run(root, node, modules / "@angular/compiler-cli/bundles/src/bin/ngc.js", "-p", "tsconfig.json")
    run(root, node, "check.cjs")
    snapshot = (root / "snapshot.json").read_bytes()
    record = dict(
        case=case,
        angular=version,
        browser=json.loads(snapshot)["chrome"],
        build_browser_s=round(time.perf_counter() - start, 2),
    )
    record["planned_steps"] = verify_plan(root, cli, version, node)
    if version == "20.3.0":
        originals = {p: p.read_bytes() for p in (root / "src").rglob("*") if p.is_file()}
        (root / "snapshot.json").unlink()
        output = root / "reports"
        start = time.perf_counter()
        run(root, cli, "migrate", root, "--output-dir", output, "--max-retries", "0")
        (folder,) = output.glob("run_*")
        report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
        record["migration_s"] = round(time.perf_counter() - start, 2)
        assert report["summary"]["auto_approved"] == 1, report["summary"]
        assert (root / "snapshot.json").read_bytes() == snapshot
        scan = json.loads(run(root, cli, "scan", root, "-j", capture=True))
        assert scan["total_patterns_found"] == 0
        run(root, cli, "rollback", root, "--run-dir", folder)
        assert all(p.read_bytes() == content for p, content in originals.items())
        record["rollback"] = True
        # Exercise the installed CLI's recovery path with a deliberate test failure.
        manifest = root / "package.json"
        original = manifest.read_bytes()
        broken = json.loads(original)
        broken["scripts"]["test"] = 'node -e "process.exit(1)"'
        rejected = root / "failed"
        try:
            manifest.write_text(json.dumps(broken))
            run(root, cli, "migrate", root, "--output-dir", rejected, "--max-retries", "0")
        finally:
            manifest.write_bytes(original)
        (report_path,) = rejected.glob("run_*/report.json")
        rejected_report = json.loads(report_path.read_text(encoding="utf-8"))
        assert rejected_report["summary"]["flagged_for_review"] == 1
        assert rejected_report["files"][0]["validation"]["tests"] == "fail"
        assert all(p.read_bytes() == content for p, content in originals.items())
        record["failure_recovery"] = True
    print(json.dumps(record), flush=True)
    return record


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("work", type=Path)
    parser.add_argument(
        "--cli", default=shutil.which("automigrate"), required=not shutil.which("automigrate")
    )
    parser.add_argument(
        "--prepared", action="store_true", help="Reuse already installed toolchains"
    )
    args = parser.parse_args()
    work = args.work.resolve()
    work.mkdir(exist_ok=True, parents=True)
    fetch(work)
    if not args.prepared:
        install(work)
    os.environ["REFORGE_ANGULAR_ROOT"] = str(work / "20.3.0")
    results = []
    for version, _, _ in MATRIX:
        for case in CASES:
            results.append(check(work, version, case, args.cli))
            (work / "results.json").write_text(json.dumps(results, indent=2))
