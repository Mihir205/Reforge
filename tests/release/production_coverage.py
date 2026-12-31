"""Replay the frozen Phase 6 review queue without changing the historical benchmark."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from .real_world import HERE
from .validation import scan


def category(framework, name, reason):
    if reason == "unsafe_template" and name.startswith("demo/src/public/releases/"):
        return "archived"
    if reason == "no verified edit":
        return "unconfirmed text match"
    if reason in ("inline_review", "unsupported_binding", "ngif_async_pipe"):
        return "template scope or binding"
    if reason in ("parse error", "invalid_template"):
        return "parser review"
    if reason == "existing destination import" and framework == "vue":
        return "plugin setup"
    if reason in (
        "existing destination import",
        "duplicate source or existing destination",
        "binding collision",
    ):
        return "import conflict"
    return reason


def replay(cache):
    baseline = json.loads((HERE / "review-baseline.json").read_bytes())
    pins = json.loads((HERE / "validation-pins.json").read_bytes())
    projects = {}
    summary = {}
    if {pin["repo"] for pin in pins} != set(baseline):
        raise ValueError("Repository set changed")
    for pin in pins:
        repo = pin["repo"]
        framework = pin["framework"]
        old = baseline[repo]
        reasons = old["review"]
        if pin["sha256"] != old["sha256"]:
            raise ValueError(f"Baseline mismatch for {repo}")
        digest = sha256()
        seen = set()

        def observe(name, original, output):
            seen.add(name)
            if name not in reasons and output != original:
                digest.update(json.dumps([name, output]).encode())

        new = scan(pin, cache, observe=observe)
        if new["failures"] or new["matched"] != old["matched"] or new["scanned"] != old["scanned"]:
            raise ValueError(f"Unexpected edit, repeat or corpus drift in {repo}")
        previous = seen - reasons.keys()
        current = set(new["changed_files"])
        if (
            not reasons.keys() <= seen
            or not previous <= current
            or digest.hexdigest() != old["outputs_sha256"]
        ):
            raise ValueError(f"Changed file set regressed in {repo}")
        totals = summary.setdefault(framework, Counter())
        totals.update(
            previous=len(previous),
            reviewed=len(reasons),
            recovered=len(current - previous),
            remaining=new["review"],
            repeat_edits=new["repeat_edits"],
        )
        projects[repo] = {
            name: dict(
                group=category(framework, name, reason),
                status="preview" if name in current else "review",
            )
            for name, reason in reasons.items()
        }
        print(repo, len(current - previous), flush=True)
    return dict(
        summary=summary,
        groups=Counter(item["group"] for files in projects.values() for item in files.values()),
        projects=projects,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    data = replay(args.cache)
    print(data["summary"], data["groups"])
    (HERE / "production-coverage.json").write_text(
        json.dumps(data, indent=2) + "\n", encoding="utf8"
    )
