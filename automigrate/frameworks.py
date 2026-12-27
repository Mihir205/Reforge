"""Reviewed npm profiles for discovery, import rules and release checks."""

from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    package: str = Field(pattern=r"^(@[a-z0-9_-]+/)?[a-z0-9_-][a-z0-9_.-]*$")
    target: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    destination: str = Field(pattern=r"^(@[a-z0-9_-]+/)?[a-z0-9_-][a-z0-9_.-]*(/[a-z0-9_-]+)*$")


Name = Annotated[str, Field(pattern="^[a-z][a-z0-9_-]*$")]
PROFILES = TypeAdapter(dict[Name, Profile]).validate_json(
    Path(__file__).with_name("frameworks.json").read_bytes()
)
PACKAGES = {name: p.package for name, p in PROFILES.items()}
