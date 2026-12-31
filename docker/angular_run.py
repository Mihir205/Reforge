"""Container-only Angular rehearsal with optional checkpoint recovery."""

import argparse
import json
from pathlib import Path

from automigrate.adapters.angular.runner import run_upgrade


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("target", type=int, choices=range(17, 21))
    parser.add_argument("--retry-once", action="store_true")
    args = parser.parse_args()
    output = Path("/work/stages")
    params = (Path("/work/input"), output, args.target, Path("/opt/node18"))
    recovery = None
    try:
        stages = run_upgrade(*params)
    except ValueError:
        checkpoint = output / "upgrade.json"
        if not args.retry_once or not checkpoint.is_file():
            raise
        progress = json.loads((output / "progress.json").read_bytes())
        history = json.loads(checkpoint.read_bytes())
        if not history or progress["stage"] not in ("build", "test"):
            raise
        recovery = dict(resumed_from=history[-1]["major"], failed=progress)
        stages = run_upgrade(*params, resume=True)
    print(json.dumps(dict(stages=stages, recovery=recovery)))


if __name__ == "__main__":
    main()
