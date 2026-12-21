"""Angular compiler bridge shared by discovery and transformation."""

import json
import os
import subprocess
from functools import lru_cache
from pathlib import Path

BRIDGE = Path(__file__).with_name("control_flow.mjs")


@lru_cache(maxsize=32)
def analyze(source: str, pattern: str | None = None) -> dict:
    compiler_root = os.getenv(
        "REFORGE_ANGULAR_ROOT", str(BRIDGE.parents[3] / "fixtures/angular-baseline")
    )
    result = subprocess.run(
        ["node", str(BRIDGE), compiler_root],
        input=json.dumps({"source": source, "pattern": pattern}),
        capture_output=True, encoding="utf-8", timeout=30,
    )
    if result.returncode:
        raise RuntimeError(
            "Angular parser failed. Run npm ci in fixtures/angular-baseline or set "
            "REFORGE_ANGULAR_ROOT to a directory containing @angular/compiler. "
            + result.stderr[:400]
        )
    return json.loads(result.stdout)
