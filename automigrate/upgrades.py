"""Keep validated stages immutable and advance the active history atomically."""

import json
import os
import re
import shutil
import time
from hashlib import sha256
from pathlib import Path
from typing import Protocol
from uuid import uuid4

from automigrate.agent.files import replace_bytes

SKIP = {".git", "node_modules", "dist", "coverage", ".reforge", ".venv", "reports"}


def fingerprint(root, skip):
    if not root.is_dir():
        raise ValueError("Missing checkpoint")
    digest = sha256()
    for base, dirs, files in os.walk(root):
        dirs[:] = sorted(set(dirs) - skip)
        for name in sorted(set(files) - skip):
            path = Path(base) / name
            digest.update(path.relative_to(root).as_posix().encode() + b"\0")
            digest.update(sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def save(path, data):
    replace_bytes(path, json.dumps(data, indent=2).encode())


def checkpoint(root, output, target, transform, resume, rollback, adapter):
    skip = SKIP | adapter.excludes
    settings = dict(
        root=str(root), source=fingerprint(root, skip), target=target, transform=transform
    )
    if not adapter.legacy_settings:
        settings["framework"] = adapter.name
    if getattr(adapter, "browser_plan", None):
        settings["browser_plan_sha256"] = sha256(
            adapter.browser_plan.wire_json().encode()
        ).hexdigest()
    if getattr(adapter, "project_wide", False):
        settings["project_wide"] = True
        if adapter.entries:
            settings["entries"] = list(adapter.entries)
    config = output / "settings.json"
    history = output / "upgrade.json"
    if not resume and rollback is None:
        output.mkdir(parents=True, exist_ok=False)
        save(config, settings)
        save(history, [])
        return [], root
    if config.is_symlink() or history.is_symlink():
        raise ValueError("Refusing linked checkpoint metadata")
    try:
        saved = json.loads(config.read_bytes())
        rows = json.loads(history.read_bytes())
    except (OSError, ValueError) as exc:
        raise ValueError(
            "Missing or corrupt checkpoint metadata. Use a new output directory."
        ) from exc
    if saved != settings:
        raise ValueError("Source or upgrade settings changed. Use a new output directory.")
    if not isinstance(rows, list):
        raise ValueError("Invalid upgrade history")
    last = 0
    for row in rows:
        if (
            not isinstance(row, dict)
            or type(row.get("major")) is not int
            or not last < row["major"] <= target
            or not isinstance(row.get("path"), str)
            or not isinstance(row.get("digest"), str)
        ):
            raise ValueError("Invalid upgrade history")
        last = row["major"]
    if rollback is not None:
        rows = [row for row in rows if row["major"] <= rollback]
        if not rows or rows[-1]["major"] != rollback:
            raise ValueError("No validated checkpoint for that version")
    previous = root
    if rows:
        previous = Path(rows[-1]["path"]).resolve()
        if previous.parent != output or fingerprint(previous, skip) != rows[-1]["digest"]:
            raise ValueError("Changed checkpoint. Roll back to a verified earlier version.")
    if rollback is not None:
        save(history, rows)
    (output / "progress.json").unlink(missing_ok=True)
    return rows, previous


def copy_project(source, dest, excludes=()):
    skip = SKIP | set(excludes)

    def ignore(directory, names):
        for name in set(names) - skip:
            if (Path(directory) / name).is_symlink():
                raise ValueError(f"Unsupported symlink: {name}")
        return skip

    shutil.copytree(source, dest, ignore=ignore)


class UpgradeAdapter(Protocol):
    """Framework operations for sequential major upgrades."""

    name: str
    excludes: set[str]
    legacy_settings: bool

    def current_major(self, root: Path, target: int) -> int: ...
    def environment(self, major: int) -> dict: ...
    def install(self, folder: Path, major: int, initial: bool, env: dict) -> dict: ...
    def migrate(
        self,
        previous: Path,
        folder: Path,
        major: int,
        initial: bool,
        env: dict,
        extra: dict,
        transform: bool,
    ) -> dict: ...
    def validate(self, folder: Path, script: str, env: dict) -> None: ...
    def diagnose(
        self, output: Path, major: int, stage: str, error: Exception, model: str | None
    ) -> None: ...


def run_stages(
    adapter: UpgradeAdapter,
    root: Path,
    output: Path,
    target: int,
    transform=False,
    resume=False,
    rollback=None,
    model=None,
):
    root, output = root.resolve(), output.resolve()
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", adapter.name):
        raise ValueError("Invalid adapter name")
    if output.is_relative_to(root):
        raise ValueError("Choose an output directory outside the source project")
    current = adapter.current_major(root, target)
    if current > target:
        raise ValueError("Downgrades are unsupported")
    report, previous = checkpoint(root, output, target, transform, resume, rollback, adapter)
    if rollback is not None:
        return report
    for major in range(report[-1]["major"] + 1 if report else current, target + 1):
        if getattr(adapter, "project_wide", False) and major not in adapter.packages:
            continue
        stage = "runtime"

        def record_stage(label):
            nonlocal stage
            stage = label
            save(output / "progress.json", dict(framework=adapter.name, major=major, stage=stage))

        try:
            record_stage("runtime")
            start = time.monotonic()
            env = adapter.environment(major)
            folder = output / f"{adapter.name}-{major}"
            record_stage("copy")
            if folder.exists():
                folder = output / f"{adapter.name}-{major}-{uuid4().hex[:8]}"
            copy_project(previous, folder, adapter.excludes)
            record_stage("install")
            extra = adapter.install(folder, major, major == current, env)
            record_stage("migrate")
            details = adapter.migrate(
                previous, folder, major, major == current, env, extra, transform
            )
            for script in ("build", "test"):
                record_stage(script)
                adapter.validate(folder, script, env)
            if getattr(adapter, "browser_plan", None):
                from automigrate.adapters.behaviour import capture, compare

                record_stage("browser")
                details["browser"] = capture(folder, adapter.browser_plan)
                if report:
                    compare(report[0]["browser"], details["browser"])
            report.append(
                dict(
                    major=major,
                    path=str(folder),
                    digest=fingerprint(folder, SKIP | adapter.excludes),
                    libraries=extra,
                    **details,
                    seconds=round(time.monotonic() - start, 2),
                )
            )
            save(output / "upgrade.json", report)
            (output / "progress.json").unlink(missing_ok=True)
            (output / "failure.json").unlink(missing_ok=True)
            previous = folder
        except Exception as exc:
            adapter.diagnose(output, major, stage, exc, model)
            raise
    return report
