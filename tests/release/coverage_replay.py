"""Compare development files with the frozen pre-Phase 2 source previews."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from .production_coverage import category
from .validation import HERE, scan


def replay(cache=None):
    baseline = json.loads((HERE / "coverage-baseline.json").read_bytes())
    projects = {}
    groups = Counter()
    totals = Counter()
    for old in baseline:
        pin = old["pin"]
        previous = set(old["changed_files"])
        digest = sha256()
        files = {}

        def observe(name, source, output):
            if name in previous:
                if output == source:
                    raise ValueError(f"Lost preview in {name}")
                digest.update(json.dumps([name, output]).encode())
            elif source != output:
                files[name] = "new preview"

        def review(name, reason):
            files[name] = category(pin["framework"], name, reason)

        row = scan(pin, cache, observe=observe, on_review=review)
        if (
            digest.hexdigest() != old["outputs_sha256"]
            or row["matched"] != old["matched"]
            or row["scanned"] != old["scanned"]
            or row["failures"]
            or row["repeat_edits"]
            or len(files) != old["matched"] - len(previous)
        ):
            raise ValueError(f"Regression or input drift in {pin['repo']}")
        groups.update(files.values())
        totals.update(
            previous=len(previous),
            previews=row["changed"],
            remaining=row["review"],
            exact_checks=row["exact_checks"],
            repeat_edits=row["repeat_edits"],
        )
        projects[pin["repo"]] = files
        print(pin["repo"], row["changed"] - len(previous), flush=True)
    return dict(totals=totals, groups=groups, projects=projects)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path)
    report = replay(parser.parse_args().cache)
    print(report["totals"], report["groups"])
    (HERE / "coverage-replay.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
