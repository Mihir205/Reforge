"""Persistent, inactive candidates. Compare match scopes before registration."""

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from .schema import Candidate


@contextmanager
def registry(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=30)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS candidates(
            id TEXT, version INTEGER, payload TEXT NOT NULL, PRIMARY KEY(id, version))""")
        yield db


def candidates(db):
    for (payload,) in db.execute("SELECT payload FROM candidates ORDER BY id, version DESC"):
        yield Candidate.model_validate_json(payload)


def register(db, candidate):
    db.execute("BEGIN IMMEDIATE")
    version = 1
    seen = set()
    for prior in candidates(db):
        if prior.id in seen:
            continue
        seen.add(prior.id)
        if prior.id == candidate.id:
            if prior.model_dump(exclude={"version"}) == candidate.model_dump(exclude={"version"}):
                return prior, "duplicate"
            version = prior.version + 1
        elif prior.selector == candidate.selector:
            if prior.host == candidate.host:
                raise ValueError(f"Duplicate rule scope already registered as {prior.id}")
            if "*" in {prior.host, candidate.host}:
                raise ValueError(f"Conflicting selector overlaps {prior.id}")
    stored = candidate.model_copy(update={"version": version})
    db.execute("INSERT INTO candidates VALUES (?, ?, ?)",
               (stored.id, stored.version, stored.model_dump_json()))
    return stored, "created"
