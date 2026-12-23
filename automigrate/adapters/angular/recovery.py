"""Keep validated stages immutable and advance the active history atomically."""

import json
import os
from hashlib import sha256
from pathlib import Path

import httpx

from automigrate.agent.files import replace_bytes

SKIP = {".git", "node_modules", "dist", "coverage", ".angular", ".reforge", ".venv", "reports"}


def fingerprint(root):
    if not root.is_dir():
        raise ValueError("Missing checkpoint")
    digest = sha256()
    for base, dirs, files in os.walk(root):
        dirs[:] = sorted(set(dirs) - SKIP)
        for name in sorted(set(files) - SKIP):
            path = Path(base) / name
            digest.update(path.relative_to(root).as_posix().encode() + b"\0")
            digest.update(sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def save(path, data):
    replace_bytes(path, json.dumps(data, indent=2).encode())


def checkpoint(root, output, target, transform, resume, rollback):
    settings = dict(root=str(root), source=fingerprint(root), target=target, transform=transform)
    config = output / "settings.json"
    history = output / "upgrade.json"
    if not resume and rollback is None:
        output.mkdir(parents=True, exist_ok=False)
        save(config, settings)
        save(history, [])
        return [], root
    if json.loads(config.read_bytes()) != settings:
        raise ValueError("Source or upgrade settings changed. Use a new output directory.")
    rows = json.loads(history.read_bytes())
    if rollback is not None:
        rows = [row for row in rows if row["major"] <= rollback]
        if not rows or rows[-1]["major"] != rollback:
            raise ValueError("No validated checkpoint for that version")
    previous = root
    if rows:
        previous = Path(rows[-1]["path"]).resolve()
        if previous.parent != output or fingerprint(previous) != rows[-1]["digest"]:
            raise ValueError("Changed checkpoint. Roll back to a verified earlier version.")
    if rollback is not None:
        save(history, rows)
    return rows, previous


def diagnose(output, major, stage, error, model):
    message = str(error).lower()
    if "eresolve" in message or "peer conflict" in message:
        stage = "peer"
    elif "timed out" in message:
        stage = "timeout"
    advice = {
        "peer": "Align incompatible libraries before retrying. Keep peer checks enabled.",
        "runtime": "Check Node versions and the --node18 directory.",
        "install": "Check npm connectivity, lockfile and package compatibility.",
        "migrate": "Review schematic errors and optional template conversion.",
        "build": "Review compiler errors in the failed workspace.",
        "test": "Reproduce the failing test in the failed workspace.",
        "timeout": "Check for interactive scripts or slow network access.",
    }
    data = dict(major=major, stage=stage, advice=advice.get(stage, "Check workspace permissions."))
    if model:
        try:
            response = httpx.post(
                "http://127.0.0.1:11434/api/generate",
                timeout=20,
                json=dict(
                    model=model,
                    stream=False,
                    prompt=f"Suggest safe checks for Angular {major} {stage} failure.",
                ),
            )
            response.raise_for_status()
            data["suggestion"] = response.json()["response"]
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            data["suggestion"] = "Local model unavailable"
    save(output / "failure.json", data)
