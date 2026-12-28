"""Explicit, fail-closed policy for automatic rule activation and reversal."""

import json
import subprocess
from hashlib import sha256

from .browser import HOSTS, compare_browser
from .registry import (
    approve,
    audit,
    candidates,
    check_conflicts,
    digest,
    get_candidate,
    lifecycle,
    transition,
)
from .schema import Candidate
from .validation import exercise

POLICY = "angular-single-host-v1"


def history(db, rule_id):
    return [
        dict(
            sequence=seq,
            utc=utc,
            version=version,
            digest=key,
            event=event,
            details=json.loads(details),
        )
        for seq, utc, version, key, event, details in db.execute(
            "SELECT seq,occurred,version,digest,event,details FROM rule_events "
            "WHERE id=? ORDER BY seq",
            (rule_id,),
        )
    ]


def eligible(rule):
    if isinstance(rule, Candidate) and "alias" in rule.captures:
        raise ValueError("Manual review required for conditional aliases")
    if not isinstance(rule, Candidate) or rule.host not in HOSTS or rule.model is not None:
        raise ValueError("Manual review required for this rule family, model or host")
    texts = [s for e in rule.examples for s in (e.before, e.after)]
    if len(texts) != len(rule.evidence) or any(
        sha256(text.encode()).hexdigest() != item.digest
        for text, item in zip(texts, rule.evidence, strict=True)
    ):
        raise ValueError("Missing or inconsistent example evidence")
    if len({e.origin for e in rule.evidence}) != len(texts):
        raise ValueError("Training paths must be distinct")


def run_checks(db, rule):
    checks = exercise(db, rule)
    if not (
        checks.get("schema")
        and checks.get("examples", 0) >= 2
        and checks.get("negatives", 0) >= 4
        and checks.get("held_out")
        and checks.get("compiled")
        and checks.get("idempotent")
        and checks.get("render_states") == 2
    ):
        raise ValueError("Incomplete regression checks")
    browser = compare_browser(rule)
    if (
        browser.get("browser_states") != 3
        or not browser.get("chrome")
        or not browser.get("snapshot")
    ):
        raise ValueError("Incomplete browser checks")
    return dict(checks, **browser, policy=POLICY)


def promote(db, rule):
    # Serialize lifecycle updates so a concurrent disable cannot be overwritten.
    db.execute("BEGIN IMMEDIATE")
    status, _ = lifecycle(db, rule)
    if status not in {"inactive", "tested"} or get_candidate(db, rule.id).version != rule.version:
        raise ValueError("Only the latest inactive or tested revision can be promoted")
    prior = next(
        (r for r in candidates(db) if r.id == rule.id and lifecycle(db, r)[0] == "active"), None
    )
    try:
        eligible(rule)
        if prior and prior.host != rule.host:
            raise ValueError("A scope change requires manual review")
        checks = run_checks(db, rule)
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        reason = str(exc)[:1000]
        transition(db, rule, "inactive", {"policy": POLICY, "reason": reason})
        audit(db, rule, "review", dict(policy=POLICY, reason=reason))
        return dict(status="human_review", reason=reason)
    previous = dict(version=prior.version, digest=digest(prior)) if prior else None
    transition(db, rule, "tested", checks)
    approve(db, rule)
    audit(db, rule, "promoted", dict(policy=POLICY, previous=previous))
    return dict(id=rule.id, version=rule.version, status="active", previous=previous, checks=checks)


def rollback(db, rule):
    db.execute("BEGIN IMMEDIATE")
    status, checks = lifecycle(db, rule)
    events = [e for e in history(db, rule.id) if e["event"] != "execution"]
    event = next((e for e in reversed(events) if e["version"] == rule.version), None)
    if (
        status != "active"
        or not event
        or event["event"] != "promoted"
        or event["digest"] != digest(rule)
    ):
        raise ValueError("Select the currently active automatic promotion")
    previous = event["details"]["previous"]
    if previous:
        prior = get_candidate(db, rule.id, previous["version"])
        old_status, old_checks = lifecycle(db, prior)
        if (
            old_status != "disabled"
            or digest(prior) != previous["digest"]
            or any(
                e["sequence"] > event["sequence"] and e["version"] == prior.version for e in events
            )
        ):
            raise ValueError("Previous approval changed. Review manually.")
        check_conflicts(db, prior)
    transition(db, rule, "disabled", checks)
    if previous:
        transition(db, prior, "active", old_checks)
    audit(db, rule, "rolled_back", dict(restored=previous))
    return dict(id=rule.id, disabled=rule.version, restored=previous)
