"""Compare browser states before promoting a staged upgrade."""

import json
import subprocess
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from automigrate.analysis.index import CompilerParser


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["click", "fill", "hover", "wait"]
    selector: str = Field(min_length=1, max_length=300)
    value: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def check_value(self):
        if (self.action == "fill") != (self.value is not None):
            raise ValueError("Only fill requires a value")
        return self


class BrowserPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    ready: str = Field(min_length=1, max_length=300)
    placeholder_assets: bool = False
    width: int = Field(default=1000, ge=320, le=1920)
    steps: list[Step] = Field(min_length=1, max_length=25)


def capture(folder, plan):
    if not (folder / "dist/index.html").is_file() or (folder / "dist").is_symlink():
        raise ValueError("Browser check requires a local dist/index.html")
    result = subprocess.run(
        [
            "node",
            Path(__file__).with_suffix(".mjs"),
            CompilerParser().root.resolve(),
            folder / "dist",
        ],
        input=plan.model_dump_json(),
        capture_output=True,
        encoding="utf8",
        timeout=180,
    )
    if result.returncode:
        raise ValueError("Browser verification failed: " + result.stderr[:800])
    data = json.loads(result.stdout)
    if len(data["states"]) != len(plan.steps) + 1:
        raise ValueError("Incomplete browser run")
    return data


def compare(baseline, current):
    if current["chrome"] != baseline["chrome"]:
        raise ValueError("Chrome version changed since baseline")
    for i, (before, after) in enumerate(zip(baseline["states"], current["states"], strict=True)):
        for key in ("page", "visual"):
            if before[key] != after[key]:
                raise ValueError(f"Browser {key} mismatch at step {i}")
