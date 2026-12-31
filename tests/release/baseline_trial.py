"""Run one pinned application's original build in an offline Docker container."""

import argparse
import io
import json
import re
import subprocess
import tarfile
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from uuid import uuid4

from automigrate.isolation import IMAGE

from .selection import HERE, inspect


def inputs(pin, data):
    row = inspect(pin, data)
    files = {}
    size = 0
    with tarfile.open(fileobj=io.BytesIO(data), mode="r|gz") as archive:
        for item in archive:
            path = PurePosixPath(item.name)
            if path.is_absolute() or ".." in path.parts or "\\" in item.name:
                raise ValueError("Invalid source path")
            parts = path.parts[1:]
            if not parts or item.isdir() or any(p.startswith(".") for p in parts):
                continue
            name = "/".join(parts)
            size += item.size
            if (
                not item.isfile()
                or name in files
                or "node_modules" in parts
                or size > 64 * 1024**2
                or len(files) >= 10000
            ):
                raise ValueError("Unsupported archive entry")
            files[name] = archive.extractfile(item).read()
    if "." not in row["roots"] or row["roots"]["."]["reasons"]:
        raise ValueError("Incompatible project")
    pkg = json.loads(files["package.json"])
    if pkg["scripts"]["build"] not in ("ng build", "react-scripts build"):
        raise ValueError("Build needs manual review")
    lock = json.loads(files["package-lock.json"])
    for key, entry in lock["packages"].items():
        if not key:
            continue
        if (
            not key.startswith("node_modules/")
            or ".." in key
            or "\\" in key
            or not entry.get("integrity")
            or entry.get("link")
            or not entry.get("resolved", "").startswith("https://registry.npmjs.org/")
        ):
            raise ValueError("Requires registry-only locked dependencies")
    return files


def trial(pin, data):
    files = inputs(pin, data)
    label = "reforge-baseline-" + uuid4().hex
    with TemporaryDirectory() as folder:
        root = Path(folder)
        for name in ("package.json", "package-lock.json"):
            (root / name).write_bytes(files.pop(name))
        # Only package metadata is visible during the networked dependency step.
        (root / "Dockerfile").write_text(
            f"FROM {IMAGE}\nWORKDIR /home/node/app\n"
            "COPY --chown=node:node package*.json ./\n"
            "RUN chown node:node .\nUSER node\n"
            "RUN npm ci --ignore-scripts --no-audit --no-fund --registry=https://registry.npmjs.org/\n"
        )
        subprocess.run(
            ["docker", "build", "--progress=plain", "-t", label, folder],
            check=True,
            timeout=600,
        )
    try:
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w") as tar:
            for name, content in files.items():
                info = tarfile.TarInfo(name)
                info.size = len(content)
                tar.addfile(info, io.BytesIO(content))
        cmd = [
            "docker",
            "run",
            "--rm",
            "--name",
            label,
            "-i",
            "--network=none",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--pids-limit=128",
            "--memory=2g",
            "--cpus=2",
            "--log-driver=none",
            "-e",
            "NG_CLI_ANALYTICS=false",
            "-e",
            "npm_config_offline=true",
            "-e",
            "npm_config_ignore_scripts=true",
            label,
            "sh",
            "-ec",
            "tar -xf - && npm run build && "
            "find dist build -name index.html 2>/dev/null | grep -q .",
        ]
        try:
            subprocess.run(cmd, input=stream.getvalue(), check=True, timeout=300)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            subprocess.run(["docker", "rm", "-f", label], timeout=15)
            raise
    finally:
        subprocess.run(["docker", "image", "rm", label], timeout=30, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("repo")
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    pins = json.loads((HERE / "replacement-pins.json").read_bytes())
    pin = next((p for p in pins if p["repo"] == args.repo), None)
    if not pin:
        parser.error("Choose a repository listed in replacement-pins.json")
    commit = pin["commit"]
    if not re.fullmatch("[a-f0-9]{40}", commit):
        raise ValueError("Invalid commit")
    if args.cache:
        data = (args.cache / (commit + ".pinned")).read_bytes()
    else:
        with urlopen(f"https://codeload.github.com/{pin['repo']}/tar.gz/{commit}", timeout=90) as r:
            data = r.read(8_000_000)
    trial(pin, data)
    print(pin["repo"], commit, "baseline build passed")
