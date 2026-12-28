"""Angular compiler bridge shared by discovery and transformation."""

import json
import os
import subprocess
from functools import lru_cache
from pathlib import Path

BRIDGE = Path(__file__).with_name("control_flow.mjs")


@lru_cache(maxsize=32)
def analyze(source: str, pattern: str | None = None, *, inline=False) -> dict:
    return _request({"source": source, "pattern": pattern, "inline": inline})


def scan_inline(sources: list[str]) -> list[dict]:
    return _request({"batch": sources})


def conditional_preview(rule, source, *, inline=False):
    """Apply one conditional selector at matching sites for a read-only preview."""
    from automigrate.rules.schema import Candidate

    checked = Candidate.model_validate(rule.model_dump())
    scope = {"host": checked.host, "alias": "alias" in checked.captures}
    result = _request({"source": source, "inline": inline, "conditional": scope})
    if result["output"] != source:
        repeat = _request({"source": result["output"], "inline": inline, "conditional": scope})
        if repeat["output"] != result["output"] or repeat["skipped"]:
            raise ValueError("Conditional preview did not stabilize")
    return result


def _request(payload):
    compiler_root = os.getenv(
        "REFORGE_ANGULAR_ROOT", str(BRIDGE.parents[3] / "fixtures/angular-baseline")
    )
    result = subprocess.run(
        ["node", str(BRIDGE), compiler_root],
        input=json.dumps(payload),
        capture_output=True, encoding="utf-8", timeout=30,
    )
    if result.returncode:
        raise RuntimeError(
            "Angular parser failed. Run npm ci in fixtures/angular-baseline or set "
            "REFORGE_ANGULAR_ROOT to a directory containing @angular/compiler. "
            + result.stderr[:400]
        )
    return json.loads(result.stdout)
