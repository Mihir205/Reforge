"""Release observations and explicit, evidence-backed corrections."""

from urllib.parse import quote

import httpx
from semantic_version import Version

from automigrate.frameworks import PROFILES

from . import calls, imports, signal
from .learn import learn, paired_examples
from .registry import audit, candidates, digest, lifecycle, register


def refresh(db, client, frameworks):
    observations = {}
    for name in frameworks:
        profile = PROFILES[name]
        package = quote(profile.package, safe="@")
        try:
            response = client.get(f"https://registry.npmjs.org/{package}/latest")
            response.raise_for_status()
            data = response.json()
        except httpx.HTTPError as exc:
            raise ValueError(f"Release check failed for {name}: {exc}") from exc
        if (
            not isinstance(data, dict)
            or data.get("name") != profile.package
            or not isinstance(data.get("version"), str)
        ):
            raise ValueError(f"Invalid npm metadata for {name}")
        latest = Version(data["version"])
        if latest.prerelease:
            raise ValueError("Expected a stable release")
        observations[name] = latest

    db.execute("BEGIN IMMEDIATE")
    db.execute("""CREATE TABLE IF NOT EXISTS release_history(
        seq INTEGER PRIMARY KEY, framework TEXT, package TEXT, version TEXT,
        checked TEXT DEFAULT CURRENT_TIMESTAMP)""")
    report = {}
    rules = list(candidates(db))
    for name, latest in observations.items():
        profile = PROFILES[name]
        prior = db.execute(
            "SELECT version FROM release_history WHERE framework=? AND package=? "
            "ORDER BY seq DESC LIMIT 1",
            (name, profile.package),
        ).fetchone()
        previous = prior[0] if prior else profile.target
        db.execute(
            "INSERT INTO release_history(framework,package,version) VALUES(?,?,?)",
            (name, profile.package, str(latest)),
        )
        review = [
            dict(id=r.id, version=r.version, target=r.target_version)
            for r in rules
            if r.framework == name
            and Version(r.target_version) < latest
            and lifecycle(db, r)[0] != "retired"
        ]
        report[name] = dict(
            package=profile.package,
            previous=previous,
            latest=str(latest),
            changed=str(latest) != previous,
            newer_than_target=latest > Version(profile.target),
            review=review,
        )
    return report


def correct(db, base, before, after, docs_db, reviewer, reason):
    if not reviewer.strip() or not reason.strip():
        raise ValueError("Reviewer and reason are required")
    scope = (base.framework, base.source_version, base.target_version, base.id)
    if base.migration == "rename_call":
        revision = calls.derive(before, after, *scope)
    elif base.migration == "move_import":
        revision = imports.derive(before, after, docs_db, *scope)
    elif base.migration == "signal_inputs":
        revision = signal.learn(base.id, before, after)
    else:
        revision = learn(base.id, *paired_examples(before, after))
    if revision.host != base.host:
        raise ValueError("A correction must preserve the host")
    stored, outcome = register(db, revision, expected_version=base.version)
    if outcome != "created":
        raise ValueError("Correction duplicates the current revision")
    audit(
        db,
        stored,
        "corrected",
        dict(base_version=base.version, base_digest=digest(base), reviewer=reviewer, reason=reason),
    )
    return stored
