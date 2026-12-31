"""Offline, disposable validation for self-contained Node projects."""

import json
import os
import re
import shutil
import stat
import subprocess
import tarfile
from pathlib import Path
from tempfile import TemporaryFile
from threading import Thread
from uuid import uuid4

import click

IMAGE = "node@sha256:752ea8a2f758c34002a0461bd9f1cee4f9a3c36d48494586f60ffce1fc708e0e"
EXTENSIONS = {
    ".js",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".jsx",
    ".json",
    ".css",
    ".html",
    ".vue",
    ".svg",
}
SKIP = {"node_modules", "coverage", "dist", "build", "reports", "out"}
LIMIT = 128 * 1024 * 1024
UPGRADE_IMAGE = "reforge-upgrade:local"
ANGULAR_IMAGE = "reforge-angular:local"
TARGETS = {"react": (18, 19), "vue": (3,), "preact": (10,), "angular": (17, 18, 19, 20)}
COMMAND = re.compile(
    r"node (?:--test )?"
    r"((?:[A-Za-z0-9_][A-Za-z0-9_.-]*/)*[A-Za-z0-9_][A-Za-z0-9_.-]*\.[cm]?js)"
)


def prepare(root, stream, checks):
    if checks not in (("test",), ("build", "test")):
        raise ValueError("Expected test or build and test")
    root = root.resolve(strict=True)
    paths = set()
    total = 0
    with tarfile.open(fileobj=stream, mode="w") as archive:
        for directory, dirs, files in os.walk(root, onerror=raise_walk_error):
            base = Path(directory)
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in SKIP)
            for name in dirs + sorted(files):
                path = base / name
                if name.startswith("."):
                    continue
                meta = path.lstat()
                if stat.S_ISLNK(meta.st_mode) or getattr(meta, "st_file_attributes", 0) & 0x400:
                    raise ValueError("Linked project entries are unsupported")
                if stat.S_ISDIR(meta.st_mode) or path.suffix.lower() not in EXTENSIONS:
                    continue
                if not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1:
                    raise ValueError("Expected regular, unlinked source files")
                relative = path.relative_to(root).as_posix()
                if "\\" in relative or len(relative) > 512 or any(ord(c) < 32 for c in relative):
                    raise ValueError("Invalid project filename")
                total += meta.st_size
                if total > LIMIT or len(paths) >= 25000:
                    raise ValueError("Project exceeds 128 MiB or 25,000 files")
                info = tarfile.TarInfo(relative)
                info.size = meta.st_size
                info.mode = 0o600
                with path.open("rb") as source:
                    if relative == "package.json":
                        if meta.st_size > 1024 * 1024:
                            raise ValueError("Manifest too large")
                        manifest = json.loads(source.read())
                        source.seek(0)
                    archive.addfile(info, source)
                paths.add(relative)
    if "package.json" not in paths or not isinstance(manifest, dict):
        raise ValueError("Expected a package.json object")
    scripts = manifest.get("scripts")
    commands = []
    for check in checks:
        command = scripts.get(check) if isinstance(scripts, dict) else None
        match = COMMAND.fullmatch(command) if isinstance(command, str) else None
        if command != "node --test" and (not match or match[1] not in paths):
            raise ValueError(f"Unsupported {check} command. Use node FILE.js or node --test")
        commands.append(command.split())
    stream.seek(0)
    return commands, len(paths)


def raise_walk_error(error):
    raise error


def run(root, checks=("build", "test"), *, timeout=120, upgrade=None, retry_once=False):
    angular = upgrade is not None and upgrade[0] == "angular"
    if retry_once and not angular:
        raise ValueError("--retry-once requires an Angular upgrade")
    if upgrade is not None:
        framework, target = upgrade
        if target not in TARGETS.get(framework, ()) or checks != ("build", "test"):
            raise ValueError("Unsupported isolated upgrade")
        if not (root / "package-lock.json").is_file():
            raise ValueError("Isolated upgrades require package-lock.json")
        if angular and not (root / "angular.json").is_file():
            raise ValueError("Isolated Angular upgrades require angular.json")
    with TemporaryFile() as stream:
        commands, count = prepare(root, stream, checks)
        docker = shutil.which("docker")
        if not docker:
            raise ValueError(
                "Docker is required for isolated verification. Install Docker "
                "with Linux containers and start the engine."
            )
        name = "reforge-" + uuid4().hex
        # Only fixed shell syntax. Project arguments are passed as positional parameters.
        script = "tar --no-same-owner -xf - && "
        args = []
        calls = []
        for command in commands:
            start = len(args) + 1
            args.extend(command[1:])
            calls.append("node " + " ".join(f'"${{{i}}}"' for i in range(start, len(args) + 1)))
        image = IMAGE
        if upgrade is not None:
            image = ANGULAR_IMAGE if angular else UPGRADE_IMAGE
            cache = "/opt/angular-cache" if angular else "/opt/cache"
            script = (
                "mkdir /work/input && tar --no-same-owner -xf - -C /work/input && "
                f"cp -R {cache} /tmp/npm && "
                "export npm_config_ignore_scripts=true npm_config_offline=true && "
            )
            if angular:
                script += 'exec python /opt/angular_run.py "$2"'
                if retry_once:
                    script += " --retry-once"
            else:
                script += (
                    'exec automigrate upgrade /work/input --framework "$1" --target "$2" '
                    "--project-wide --output /work/stages"
                )
            args = [framework, str(target)]
            calls = []
            checks = ("upgrade", "build", "test")
        cmd = [
            docker,
            "run",
            "--rm",
            "--interactive",
            "--pull=never",
            "--name",
            name,
            "--network=none",
            "--read-only",
            "--user=1000:1000",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--pids-limit=64",
            "--memory=5g" if angular else "--memory=2g" if upgrade else "--memory=512m",
            "--cpus=1",
            "--log-driver=none",
            "--workdir=/work",
            "--tmpfs=/work:rw,noexec,nosuid,nodev,size="
            + ("2700m" if angular else "1024m" if upgrade else "256m")
            + ",uid=1000,gid=1000",
            "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size="
            + ("1024m" if angular else "512m" if upgrade else "32m")
            + ",mode=1777",
            "--entrypoint=/bin/sh",
            image,
            "-ec",
            script + " && ".join(calls),
            "reforge",
            *args,
        ]
        tail = bytearray()
        with subprocess.Popen(
            cmd, stdin=stream, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
        ) as proc:

            def drain():
                while chunk := proc.stdout.read(8192):
                    tail.extend(chunk)
                    del tail[:-8192]

            reader = Thread(target=drain, daemon=True)
            reader.start()
            try:
                status = proc.wait(timeout=timeout)
            except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
                proc.kill()
                subprocess.run([docker, "rm", "-f", name], timeout=15, capture_output=True)
                if isinstance(exc, KeyboardInterrupt):
                    raise
                raise ValueError(f"Isolated verification timed out after {timeout}s") from exc
            reader.join(timeout=5)
        return dict(
            passed=status == 0,
            exit_code=status,
            checks=list(checks),
            files=count,
            image=image,
            logs=tail.decode("utf8", "replace"),
        )


@click.command("upgrade-isolated")
@click.argument("project", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--framework", type=click.Choice(sorted(TARGETS)), required=True)
@click.option("--target", type=click.INT, required=True)
@click.option("--retry-once", is_flag=True, help="Resume one failed Angular build or test.")
def upgrade_isolated(project, framework, target, retry_once):
    """Rehearse an offline project-wide npm upgrade without exporting files."""
    try:
        result = run(project, timeout=600, upgrade=(framework, target), retry_once=retry_once)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps(result, indent=2))
    if not result["passed"]:
        raise click.ClickException(
            f"Isolated upgrade failed (exit {result['exit_code']}). "
            "Check the local upgrade image and offline dependencies."
        )


@click.command("verify-isolated")
@click.argument("project", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--test-only", is_flag=True)
def verify_isolated(project, test_only):
    """Run self-contained Node checks in a local, offline Docker container."""
    try:
        result = run(project, ("test",) if test_only else ("build", "test"))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps(result, indent=2))
    if result["exit_code"] == 125:
        raise click.ClickException(
            f"Docker returned 125. Check the engine and image with docker pull {IMAGE}"
        )
    if not result["passed"]:
        raise click.ClickException(f"Isolated verification failed (exit {result['exit_code']})")
