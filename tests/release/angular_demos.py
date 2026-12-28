"""Build and compare self-contained demo components in offline Chrome."""

import json
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from automigrate.adapters.angular.parser import conditional_preview

from .angular_sites import wildcard
from .real_world import HERE
from .upstream_coverage import sources

DEPS = [
    "@angular/core@20.3.0",
    "@angular/compiler@20.3.0",
    "@angular/compiler-cli@20.3.0",
    "@angular/common@20.3.0",
    "@angular/platform-browser@20.3.0",
    "@angular/forms@20.3.0",
    "@angular/localize@20.3.0",
    "@ng-bootstrap/ng-bootstrap@19.0.1",
    "@popperjs/core@2.11.8",
    "rxjs@7.8.2",
    "tslib@2.8.1",
    "typescript@5.9.2",
    "zone.js@0.15.1",
    "esbuild@0.25.10",
    "playwright-core@1.55.0",
]


def check(root, files):
    rule = wildcard()
    baseline = json.loads((HERE / "real-world.json").read_text())["baseline"]["angular"]
    demos = {}
    for path, row in baseline["files"].items():
        if row["status"] == "excluded" or "/demos/" not in path:
            continue
        source = files[path[:-5] + ".ts"]
        if re.search(r"from ['\"]\.", source):
            continue
        original = files[path]
        result = conditional_preview(rule, original)
        if not result["applied"]:
            raise ValueError(f"No edit in {path}")
        selector = re.search(r"selector: '([\w-]+)'", source)[1]
        component = re.findall(r"export class (\w+)", source)[-1]
        demos[Path(path).stem] = (source, original, result["output"], component, selector)
    for i, side in enumerate(("before", "after"), 1):
        folder = root / side
        folder.mkdir(exist_ok=True)
        imports = [
            "import 'zone.js';",
            "import '@angular/localize/init';",
            "import {bootstrapApplication} from '@angular/platform-browser';",
            "import {provideHttpClient} from '@angular/common/http';",
        ]
        classes = []
        for stem, demo in demos.items():
            (folder / (stem + ".ts")).write_bytes(demo[0].encode())
            (folder / (stem + ".html")).write_bytes(demo[i].encode())
            imports.append(f"import {{ {demo[3]} }} from './{stem}';")
            classes.append(demo[3])
        imports.append(
            "Promise.all(["
            + ",".join(classes)
            + "].map((c:any)=>bootstrapApplication(c,{providers:[provideHttpClient()]})))"
            + ".then(()=>(window as any).ready=true);"
        )
        (folder / "main.ts").write_text("\n".join(imports), encoding="utf8")
        config = dict(
            compilerOptions=dict(
                target="ES2022",
                module="esnext",
                moduleResolution="node",
                strict=True,
                experimentalDecorators=True,
                skipLibCheck=True,
                outDir="out",
                useDefineForClassFields=False,
                strictPropertyInitialization=False,
                strictFunctionTypes=False,
            ),
            angularCompilerOptions=dict(strictTemplates=True),
            files=["main.ts"],
        )
        (folder / "tsconfig.json").write_text(json.dumps(config))
        subprocess.run(
            [
                "node",
                "../node_modules/@angular/compiler-cli/bundles/src/bin/ngc.js",
                "-p",
                "tsconfig.json",
            ],
            cwd=folder,
            check=True,
            timeout=120,
        )
    (root / "selectors.json").write_text(json.dumps([d[4] for d in demos.values()]))
    shutil.copyfile(HERE / "demo_browser.cjs", root / "demo_browser.cjs")
    result = subprocess.check_output(["node", "demo_browser.cjs"], cwd=root, timeout=90)
    return dict(archive=baseline["sha256"], dependencies=DEPS, **json.loads(result))


def save(data):
    (HERE / "angular-demos.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        root = Path(temp)
        subprocess.run(
            [
                shutil.which("npm"),
                "install",
                "--prefix",
                root,
                "--ignore-scripts",
                "--strict-peer-deps",
                "--no-fund",
                "--no-audit",
                *DEPS,
            ],
            check=True,
            timeout=240,
        )
        save(check(root, dict(sources("angular", suffixes=(".html", ".ts")))))
