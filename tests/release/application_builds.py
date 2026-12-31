"""Compile pinned application sources without executing upstream scripts or bundles."""

import argparse
import io
import json
import tarfile
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from automigrate.adapters.project_upgrade import ProjectUpgrade
from automigrate.upgrades import fingerprint, run_stages

REVISION = "181d6adf89c8c61c72a0b8c5c1a8ad6af15e6d19"
ARCHIVE = "5ebf3c677e3c488375c7c547befd4e3143b1562991c37a6362efaedbe1ed23bb"
URL = f"https://codeload.github.com/john-smilga/react-projects/tar.gz/{REVISION}"
APPS = (
    "01-birthday-reminder",
    "03-reviews",
    "04-accordion",
    "05-menu",
    "07-slider",
    "08-lorem-ipsum",
    "10-grocery-bud",
    "11-navbar",
    "12-sidebar-modal",
    "13-stripe-submenus",
)

HTML = """const fs=require('node:fs');
fs.cpSync('public','dist',{recursive:true});
const html=fs.readFileSync('public/index.html','utf8').replaceAll('%PUBLIC_URL%','.')
  .replace('</head>','<link rel="stylesheet" href="./index.css"></head>')
  .replace('</body>','<script src="./index.js"></script></body>');
fs.writeFileSync('dist/index.html',html);
"""

CHECK = """const fs=require('node:fs');
const assert=require('node:assert/strict');
const html=fs.readFileSync('dist/index.html','utf8');
for(const required of ['id="root"', 'src="./index.js"', 'href="./index.css"']) {
  assert(html.includes(required));
}
const meta=JSON.parse(fs.readFileSync('dist/meta.json','utf8'));
for(const file of ['dist/index.js','dist/index.css']) {
  assert(meta.outputs[file].bytes>0);
  assert.equal(fs.statSync(file).size,meta.outputs[file].bytes);
}
assert(meta.inputs['src/index.js'] && meta.inputs['src/App.js']);
assert(meta.inputs['src/index.css']);
assert.equal(meta.outputs['dist/index.js'].entryPoint,'src/index.js');
"""


class BuildUpgrade(ProjectUpgrade):
    def environment(self, major):
        return super().environment(major) | {"npm_config_ignore_scripts": "true"}


def prepare(data, work):
    if sha256(data).hexdigest() != ARCHIVE:
        raise ValueError("Unexpected source archive")
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member in archive:
            parts = PurePosixPath(member.name).parts
            if (
                len(parts) < 5
                or parts[1] not in APPS
                or parts[2] != "final"
                or parts[3] not in ("src", "public")
            ):
                continue
            if member.isdir():
                continue
            if (
                not member.isfile()
                or member.size > 2_000_000
                or any(p == ".." or "\\" in p or ":" in p for p in parts)
            ):
                raise ValueError("Unexpected archive entry")
            target = work / parts[1] / Path(*parts[3:])
            target.parent.mkdir(exist_ok=True, parents=True)
            with target.open("xb") as handle:
                handle.write(archive.extractfile(member).read())


def build(root, adapter=None, runner=run_stages, *, production=False):
    adapter = adapter or BuildUpgrade("react", target_major=18)
    deps = adapter.packages[16].copy()
    if root.name[:2] not in ("01", "05", "08"):
        deps["react-icons"] = "3.11.0"
    manifest = dict(
        name="app-" + root.name,
        private=True,
        dependencies=deps,
        devDependencies={"esbuild": "0.25.10"},
        scripts=dict(
            build="esbuild src/index.js --bundle --loader:.js=jsx --loader:.svg=file "
            "--outdir=dist --metafile=dist/meta.json && node html.cjs",
            test="node check.cjs",
        ),
    )
    if production:
        manifest["scripts"]["build"] = manifest["scripts"]["build"].replace(
            "--bundle", "--bundle --minify"
        )
    (root / "package.json").write_text(json.dumps(manifest))
    (root / "check.cjs").write_text(CHECK)
    (root / "html.cjs").write_text(HTML)
    (root / "tsconfig.json").write_text('{"compilerOptions":{"allowJs":true,"jsx":"react"}}')
    adapter.npm(
        root, adapter.environment(16), "install", "--package-lock-only", "--no-fund", "--no-audit"
    )
    original = fingerprint(root, set())
    plan = adapter.plan(root, 18)
    rows = runner(adapter, root, root.with_name(root.name + "-out"), 18)
    before, after = [Path(r["path"]) for r in rows]
    if fingerprint(root, set()) != original or [r["major"] for r in rows] != [16, 18]:
        raise ValueError("Unexpected stage history or modified original")
    changed = sorted(
        p.relative_to(root).as_posix()
        for p in root.rglob("*")
        if p.is_file() and p.read_bytes() != (after / p.relative_to(root)).read_bytes()
    )
    if (
        changed != sorted([*plan["diffs"], "package-lock.json"])
        or rows[-1]["migrations"] != plan["migrations"]
    ):
        raise ValueError(f"Plan mismatch for {root.name}: {changed}")
    if "createRoot(" not in (after / "src/index.js").read_text(encoding="utf8"):
        raise ValueError("Missing mount")
    print(root.name, "passed", flush=True)
    return dict(
        app=root.name,
        source_sha256=fingerprint(root / "src", set()),
        changed=changed,
        html_and_css_checked=True,
        original_unchanged=True,
        builds=[
            dict(
                version=row["libraries"]["react"],
                bundle_bytes=(folder / "dist/index.js").stat().st_size,
                lock_sha256=sha256((folder / "package-lock.json").read_bytes()).hexdigest(),
                bundle_check="passed",
            )
            for row, folder in zip(rows, [before, after], strict=True)
        ],
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    if args.archive:
        data = args.archive.read_bytes()
    else:
        with urlopen(URL, timeout=120) as response:
            data = response.read(20_000_000)
    with TemporaryDirectory() as temp:
        work = Path(temp)
        prepare(data, work)
        with ThreadPoolExecutor(3) as pool:
            results = list(pool.map(build, [work / app for app in APPS]))
    report = dict(
        url=URL,
        sha256=ARCHIVE,
        tooling="controlled esbuild 0.25.10",
        browser_verified=False,
        apps=results,
    )
    Path(__file__).with_name("application-builds.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf8"
    )


if __name__ == "__main__":
    main()
