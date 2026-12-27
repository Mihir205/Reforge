"""Closed payload for an imported API rename. No executable source operations."""

from typing import Literal

from packaging.version import Version
from pydantic import Field, model_validator

from .schema import Evidence, Example, StrictModel


class CallExample(Example):
    path: str = Field(min_length=1)
    language: Literal["javascript", "typescript", "tsx"]


class Argument(StrictModel):
    slot: int = Field(ge=0)
    kind: Literal["expression"] = "expression"
    observed_types: list[str] = Field(min_length=1)


class CallCandidate(StrictModel):
    schema_version: Literal[1] = 1
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,79}$")
    version: int = Field(ge=1)
    status: Literal["inactive"] = "inactive"
    migration: Literal["rename_call"] = "rename_call"
    framework: str = Field(pattern=r"^[a-z][a-z0-9_-]*$")
    source_version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    target_version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    host: str = Field(pattern=r"^(@[a-z0-9_-][a-z0-9_.-]*/)?[a-z0-9_-][a-z0-9_.-]*$")
    symbol: str = Field(pattern=r"^[A-Za-z_$][A-Za-z0-9_$]*$")
    replacement: str = Field(pattern=r"^[A-Za-z_$][A-Za-z0-9_$]*$")
    selector: str
    operations: Literal["rename_import_and_direct_calls"] = "rename_import_and_direct_calls"
    preconditions: Literal["unaliased_value_import_fixed_arity_no_collision"] = (
        "unaliased_value_import_fixed_arity_no_collision"
    )
    fallback: Literal["human_review"] = "human_review"
    arguments: list[Argument]
    confidence: float = Field(ge=0, le=1)
    occurrences: int = Field(ge=2)
    examples: list[CallExample] = Field(min_length=1)
    evidence: list[Evidence] = Field(min_length=2)

    @model_validator(mode="after")
    def scope(self):
        if self.symbol == self.replacement or Version(self.source_version) > Version(
            self.target_version
        ):
            raise ValueError("Invalid rename direction")
        if (
            self.selector
            != f"{self.framework}:{self.source_version}:{self.target_version}:{self.symbol}"
        ):
            raise ValueError("Invalid selector")
        if [a.slot for a in self.arguments] != list(range(len(self.arguments))):
            raise ValueError("Invalid argument positions")
        return self
