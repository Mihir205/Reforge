"""Atomic replacement and run-scoped rollback records."""

import json
import os
import shutil
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile


def replace_bytes(path: Path, data: bytes):
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
    try:
        temp.write_bytes(data)
        if path.exists():
            shutil.copymode(path, temp)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def save_backup(state, name, original, migrated):
    directory = Path(state.get("output_dir", "reports")) / state["run_id"] / "backups"
    directory.mkdir(parents=True, exist_ok=True)
    key = sha256(name.encode()).hexdigest()
    record = {
        "project": str(Path(state["project_path"]).resolve()),
        "file": name,
        "original": sha256(original).hexdigest(),
        "migrated": sha256(migrated).hexdigest() if migrated is not None else None,
    }
    with (directory / f"{key}.bak").open("xb") as stream:
        stream.write(original)
    record_path = directory / f"{key}.json"
    replace_bytes(record_path, json.dumps(record).encode())
    return record_path


def rollback_run(root: Path, directory: Path):
    pending = []
    for record in (directory / "backups").glob("*.json"):
        meta = json.loads(record.read_text(encoding="utf-8"))
        if Path(meta["project"]) != root:
            raise ValueError("Backup belongs to a different project")
        target = root / meta["file"]
        if not target.resolve().is_relative_to(root) or target.is_symlink():
            raise ValueError("Backup target outside project")
        current = sha256(target.read_bytes()).hexdigest() if target.exists() else None
        if current == meta["original"]:
            continue
        data = record.with_suffix(".bak").read_bytes()
        if current != meta["migrated"] or sha256(data).hexdigest() != meta["original"]:
            raise ValueError(f"File or backup changed since migration: {target}")
        pending.append((target, data))
    for target, data in pending:
        replace_bytes(target, data)
    return len(pending)
