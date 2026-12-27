"""Keep source metadata and its current passages together in a SQLite transaction."""

from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import re
import sqlite3

import httpx
from packaging.specifiers import SpecifierSet
from packaging.version import Version

from .catalog import CATALOG, download

GUIDES = Path(__file__).resolve().parents[1] / "adapters"
BASE = "https://raw.githubusercontent.com/angular/angular/20.3.0/"
OFFICIAL = [
    ("control_flow", "guide", "adev/src/content/reference/migrations/control-flow.md"),
    ("standalone_components", "guide", "adev/src/content/reference/migrations/standalone.md"),
    ("control_flow", "codemod", "packages/core/schematics/migrations/control-flow-migration/index.ts"),
    ("control_flow", "deprecation", "packages/common/src/directives/ng_if.ts"),
    ("general", "release", "CHANGELOG.md"),
]
BUNDLED = [
    ("angular", "control_flow", ">=17,<21"),
    ("angular", "standalone_components", ">=15,<21"),
    ("react", "class_to_hooks", ">=16.8,<20"),
]


@contextmanager
def database(path):
    path = Path(path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS sources(
                id INTEGER PRIMARY KEY, framework TEXT, migration TEXT, kind TEXT,
                source_range TEXT, target_range TEXT, origin TEXT, retrieved TEXT, digest TEXT,
                UNIQUE(framework, migration, origin, source_range, target_range)
            );
            CREATE TABLE IF NOT EXISTS passages(
                id INTEGER PRIMARY KEY, source_id INTEGER REFERENCES sources ON DELETE CASCADE,
                heading TEXT, line INTEGER, body TEXT, embedding BLOB, model TEXT
            );
        """)
        with db:
            yield db
    finally:
        db.close()


def chunks(text):
    heading, lines, start, fence = "Overview", [], 1, None
    for number, line in enumerate(text.splitlines(), 1):
        marker = re.match(r"^\s*(```|~~~)", line)
        topic = None if fence else re.match(r"^(?:#{1,6}\s+|(?:export )?(?:function|class) )(.+)", line)
        if topic or sum(map(len, lines)) + len(line) > 1200:
            if any(s.strip() for s in lines):
                yield heading, start, "\n".join(lines)
            lines, start = [], number
            if topic:
                heading = topic.group(1).strip()
        if marker:
            fence = None if marker[1] == fence else fence or marker[1]
        lines.append(line)
    if any(s.strip() for s in lines):
        yield heading, start, "\n".join(lines)


def ingest(db, text, *, framework, migration, kind, origin, source_range="", target_range=""):
    if not text.strip():
        raise ValueError(f"Empty source: {origin}")
    identity = (framework.lower(), migration, origin, str(SpecifierSet(source_range)),
                str(SpecifierSet(target_range)))
    digest = sha256(text.encode()).hexdigest()
    now = datetime.now(timezone.utc).isoformat()
    row = db.execute("""SELECT id,digest FROM sources WHERE framework=? AND migration=?
                        AND origin=? AND source_range=? AND target_range=?""", identity).fetchone()
    if row:
        key = row["id"]
        db.execute("UPDATE sources SET retrieved=?,digest=?,kind=? WHERE id=?", (now,digest,kind,key))
        if row["digest"] == digest:
            return
        db.execute("DELETE FROM passages WHERE source_id=?", (key,))
    else:
        key = db.execute("""INSERT INTO sources(framework,migration,origin,source_range,target_range,
                            kind,retrieved,digest) VALUES(?,?,?,?,?,?,?,?)""",
                         (*identity, kind, now, digest)).lastrowid
    db.executemany("INSERT INTO passages(source_id,heading,line,body) VALUES(?,?,?,?)",
                   ((key, *part) for part in chunks(text)))


def bundled(db, framework):
    for name, migration, versions in BUNDLED:
        if name == framework:
            path = GUIDES / name / "docs" / f"{migration}.md"
            ingest(db, path.read_text(encoding="utf-8"), framework=name, migration=migration,
                   origin=f"bundled/{name}/{path.name}", kind="guide", target_range=versions)


def sync(db, framework="angular"):
    """Refresh selected collections in the caller's database transaction."""
    names = ("angular", *CATALOG) if framework == "all" else (framework,)
    with httpx.Client(timeout=30) as client:
        for name in names:
            if name == "angular":
                sync_angular(db, client)
                continue
            collection = CATALOG[name]
            for item in collection.sources:
                text = download(client, item, collection.target)
                ingest(db, text, framework=name, migration=item.migration, origin=item.url,
                       kind=item.kind, source_range="==" + collection.source,
                       target_range="==" + collection.target)


def sync_angular(db, client):
    for migration, kind, path in OFFICIAL:
        url = BASE + path
        text = client.get(url).raise_for_status().text
        if kind == "release":
            # The tagged changelog also includes older releases.
            headings = list(re.finditer(r"(?m)^#{1,2} \[?(\d+\.\d+\.\d+)\b", text))
            if len(headings) < 2 or headings[0][1] != "20.3.0":
                raise ValueError("Unrecognized Angular changelog layout")
            text = text[:headings[1].start()]
        ingest(db, text, framework="angular", migration=migration, origin=url,
               kind=kind, target_range="==20.3.0")


def passages(db, framework, migration=None, source=None, target=None):
    versions = [Version(v) if v else None for v in (source, target)]
    rows = db.execute("""SELECT s.*,p.id AS passage_id,p.heading,p.line,p.body
                         FROM passages p JOIN sources s ON s.id=p.source_id
                         WHERE s.framework=? ORDER BY p.id""", (framework.lower(),))
    for row in rows:
        if migration and row["migration"] not in (migration, "general"):
            continue
        if all(v is None or v in SpecifierSet(row[key]) for v, key in
               zip(versions, ("source_range", "target_range"))):
            yield dict(row)
