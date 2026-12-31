"""Compare browser states before promoting a staged upgrade."""

import json
import subprocess
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

from automigrate.analysis.index import CompilerParser


class Exchange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"]
    path: str = Field(pattern=r"^/[^/#\s\\][^\s#\\]*$", max_length=500)
    body: dict[str, JsonValue] | None = None
    status: int = Field(default=200, ge=200, le=599)
    response: JsonValue

    @model_validator(mode="after")
    def check_exchange(self):
        if self.method == "GET" and self.body is not None:
            raise ValueError("GET requests cannot have a body")
        if self.status in (204, 205) or 300 <= self.status < 400:
            raise ValueError("Expected a JSON response without redirection")
        if len(self.model_dump_json().encode()) > 65536:
            raise ValueError("API exchange exceeds 64 KiB")
        return self


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["click", "fill", "hover", "wait"]
    selector: str = Field(min_length=1, max_length=300)
    value: str | None = Field(default=None, max_length=500)
    expect_text: str | None = Field(default=None, min_length=1, max_length=500)

    @model_validator(mode="after")
    def check_value(self):
        if (self.action == "fill") != (self.value is not None):
            raise ValueError("Only fill requires a value")
        if self.expect_text is not None and self.action != "wait":
            raise ValueError("Text assertions require a wait step")
        return self


class BrowserPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    ready: str = Field(min_length=1, max_length=300)
    placeholder_assets: bool = False
    width: int = Field(default=1000, ge=320, le=1920)
    steps: list[Step] = Field(min_length=1, max_length=25)
    api: list[Exchange] = Field(default_factory=list, max_length=50)

    def wire_json(self):
        # Preserve fingerprints of plans saved before API checks were available.
        if not self.api and all(step.expect_text is None for step in self.steps):
            return self.model_dump_json(
                exclude={"api": True, "steps": {"__all__": {"expect_text"}}}
            )
        return self.model_dump_json()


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
        input=plan.wire_json(),
        capture_output=True,
        encoding="utf8",
        timeout=180,
    )
    if result.returncode:
        raise ValueError("Browser verification failed: " + result.stderr[:800])
    data = json.loads(result.stdout)
    if len(data["states"]) != len(plan.steps) + 1:
        raise ValueError("Incomplete browser run")
    if data.get("api_checks", 0) != len(plan.api):
        raise ValueError("Incomplete API checks")
    return data


def compare(baseline, current):
    if baseline.get("api_checks", 0) != current.get("api_checks", 0):
        raise ValueError("API request count changed since baseline")
    if current["chrome"] != baseline["chrome"]:
        raise ValueError("Chrome version changed since baseline")
    for i, (before, after) in enumerate(zip(baseline["states"], current["states"], strict=True)):
        for key in ("page", "visual"):
            if before[key] != after[key]:
                raise ValueError(f"Browser {key} mismatch at step {i}")
