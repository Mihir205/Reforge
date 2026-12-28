"""Immutable candidate payloads and separate version-specific lifecycle records."""

from hashlib import sha256
import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from .call_schema import CallCandidate
from .schema import Candidate, GroupImportCandidate, ImportCandidate, RecoveredGroup, SignalCandidate


@contextmanager
def registry(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=30)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS candidates(
            id TEXT, version INTEGER, payload TEXT NOT NULL, PRIMARY KEY(id, version))""")
        db.execute("""CREATE TABLE IF NOT EXISTS lifecycle(
            id TEXT, version INTEGER, digest TEXT, status TEXT, checks TEXT,
            PRIMARY KEY(id,version))""")
        db.execute("""CREATE TABLE IF NOT EXISTS rule_events(
            seq INTEGER PRIMARY KEY, occurred TEXT DEFAULT CURRENT_TIMESTAMP,
            id TEXT, version INTEGER, digest TEXT, event TEXT, details TEXT)""")
        yield db


def candidates(db):
    for (payload,) in db.execute("SELECT payload FROM candidates ORDER BY id, version DESC"):
        metadata = json.loads(payload)
        model = {"signal_inputs": SignalCandidate, "move_import": ImportCandidate,
                 "rename_call": CallCandidate}.get(
            metadata.get("migration"), Candidate
        )
        if model is CallCandidate and "proposal" in metadata:
            from .assisted import AssistedCall
            model = AssistedCall
        if model is ImportCandidate and "symbols" in metadata:
            model = RecoveredGroup if "fallback_model" in metadata else GroupImportCandidate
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


def audit(db, candidate, event, details):
    db.execute("INSERT INTO rule_events(id,version,digest,event,details) VALUES(?,?,?,?,?)",
               (candidate.id, candidate.version, digest(candidate), event, json.dumps(details)))


def transition(db, candidate, status, checks):
    if lifecycle(db, candidate)[0] == "retired":
        raise ValueError("A retired revision cannot change status")
    db.execute("INSERT OR REPLACE INTO lifecycle VALUES(?,?,?,?,?)",
               (candidate.id, candidate.version, digest(candidate), status, json.dumps(checks)))
    audit(db, candidate, status, checks)


def overlapping_calls(left, right):
    """Two rules cannot consume or produce the same API in one package upgrade."""
    if not isinstance(left, CallCandidate) or not isinstance(right, CallCandidate):
        return False
    return (
        left.host == right.host
        and left.source_version == right.source_version
        and left.target_version == right.target_version
        and bool({left.symbol, left.replacement} & {right.symbol, right.replacement})
    )


def check_conflicts(db, candidate):
    for other in candidates(db):
        if lifecycle(db, other)[0] != "active" or other.id == candidate.id:
            continue
        if overlapping_calls(other, candidate) or (
            other.selector == candidate.selector and (
                other.host == candidate.host or "*" in (candidate.host, other.host)
            )
        ):
            raise ValueError(f"Conflicts with active rule {other.id} v{other.version}")


def approve(db, candidate):
    status, checks = lifecycle(db, candidate)
    if status != "tested":
        raise ValueError("Run rules test successfully on this exact version before approval")
    check_conflicts(db, candidate)
    for prior in candidates(db):
        if prior.id == candidate.id and lifecycle(db, prior)[0] == "active":
            transition(db, prior, "disabled", lifecycle(db, prior)[1])
    transition(db, candidate, "active", checks)


def register(db, candidate, *, expected_version=None):
    db.execute("BEGIN IMMEDIATE")
    if expected_version is not None and get_candidate(db, candidate.id).version != expected_version:
        raise ValueError("Correct the latest revision")
    version = 1
    seen = set()
    for prior in candidates(db):
        if (prior.id != candidate.id and prior.id in seen and overlapping_calls(prior, candidate)
                and lifecycle(db, prior)[0] == "active"):
            raise ValueError(f"Conflicting API rename overlaps active {prior.id}")
        if prior.id in seen:
            continue
        seen.add(prior.id)
        if prior.id == candidate.id:
            if prior.selector != candidate.selector or prior.migration != candidate.migration:
                raise ValueError("Choose a different ID for a different rule family")
            if prior.model_dump(exclude={"version"}) == candidate.model_dump(exclude={"version"}):
                return prior, "duplicate"
            version = prior.version + 1
        elif overlapping_calls(prior, candidate) and prior.selector != candidate.selector:
            raise ValueError(f"Conflicting API rename overlaps {prior.id}")
        elif prior.selector == candidate.selector:
            if prior.host == candidate.host:
                if prior.migration != candidate.migration or (
                    isinstance(candidate, CallCandidate) and prior.replacement != candidate.replacement
                ):
                    raise ValueError(f"Conflicting operation overlaps {prior.id}")
                raise ValueError(f"Duplicate rule scope already registered as {prior.id}")
            if "*" in {prior.host, candidate.host}:
                raise ValueError(f"Conflicting selector overlaps {prior.id}")
    stored = candidate.model_copy(update={"version": version})
    db.execute("INSERT INTO candidates VALUES (?, ?, ?)",
               (stored.id, stored.version, stored.model_dump_json()))
    return stored, "created"
