"""Immutable candidate payloads and separate version-specific lifecycle records."""

from hashlib import sha256
import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from .schema import Candidate, ImportCandidate, SignalCandidate


@contextmanager
def registry(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=30)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS candidates(
            id TEXT, version INTEGER, payload TEXT NOT NULL, PRIMARY KEY(id, version))""")
        db.execute("""CREATE TABLE IF NOT EXISTS lifecycle(
            id TEXT, version INTEGER, digest TEXT, status TEXT, checks TEXT,
            PRIMARY KEY(id,version))""")
        yield db


def candidates(db):
    for (payload,) in db.execute("SELECT payload FROM candidates ORDER BY id, version DESC"):
        model = {"signal_inputs": SignalCandidate, "move_import": ImportCandidate}.get(
            json.loads(payload).get("migration"), Candidate
        )
        yield model.model_validate_json(payload)


def get_candidate(db, rule_id, version=None):
    for candidate in candidates(db):
        if candidate.id == rule_id and version in (None, candidate.version):
            return candidate
    raise ValueError("Unknown candidate or version")


def digest(candidate):
    return sha256(candidate.model_dump_json().encode()).hexdigest()


def lifecycle(db, candidate):
    row = db.execute("SELECT status,checks FROM lifecycle WHERE id=? AND version=? AND digest=?",
                     (candidate.id, candidate.version, digest(candidate))).fetchone()
    return (row[0], json.loads(row[1])) if row else ("inactive", {})


def transition(db, candidate, status, checks):
    db.execute("INSERT OR REPLACE INTO lifecycle VALUES(?,?,?,?,?)",
               (candidate.id, candidate.version, digest(candidate), status, json.dumps(checks)))


def check_conflicts(db, candidate):
    for other in candidates(db):
        if lifecycle(db, other)[0] != "active" or other.id == candidate.id:
            continue
        if other.selector == candidate.selector and (
                other.host == candidate.host or "*" in (candidate.host, other.host)):
            raise ValueError(f"Conflicts with active rule {other.id} v{other.version}")


def approve(db, candidate):
    status, checks = lifecycle(db, candidate)
    if status != "tested":
        raise ValueError("Run rules test successfully on this exact version before approval")
    check_conflicts(db, candidate)
    db.execute("UPDATE lifecycle SET status='disabled' WHERE id=? AND status='active'",
               (candidate.id,))
    transition(db, candidate, "active", checks)


def register(db, candidate):
    db.execute("BEGIN IMMEDIATE")
    version = 1
    seen = set()
    for prior in candidates(db):
        if prior.id in seen:
            continue
        seen.add(prior.id)
        if prior.id == candidate.id:
            if prior.selector != candidate.selector:
                raise ValueError("Choose a different ID for a different rule family")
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
