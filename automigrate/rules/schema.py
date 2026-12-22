"""Closed schema for learned Angular control-flow rules."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Example(StrictModel):
    before: str = Field(min_length=1, max_length=16384)
    after: str = Field(min_length=1, max_length=16384)


class Proposal(StrictModel):
    operation: Literal["wrap_if"]
    directive: Literal["ngIf"]
    positive: Example
    negative: str = Field(min_length=1, max_length=16384)


class Evidence(StrictModel):
    origin: str
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    line: int = Field(ge=1)


class Candidate(StrictModel):
    schema_version: Literal[1] = 1
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,79}$")
    version: int = Field(ge=1)
    status: Literal["inactive"] = "inactive"
    framework: Literal["angular"] = "angular"
    migration: Literal["control_flow"] = "control_flow"
    source_version: Literal["20.3.0"] = "20.3.0"
    target_version: Literal["20.3.0"] = "20.3.0"
    selector: Literal["StructuralDirective.ngIf"] = "StructuralDirective.ngIf"
    host: str = Field(pattern=r"^(\*|[A-Za-z][\w.:-]*)$")
    captures: list[Literal["condition", "element"]]
    preconditions: list[Literal["single_binding", "no_alias", "no_async", "explicit_boundary"]]
    dependencies: list[Literal["no_template_reference"]]
    operations: list[Literal["remove_ngIf", "wrap_if"]]
    validation: list[Literal["reparse", "preserve_host", "preserve_condition", "idempotence"]]
    fallback: Literal["human_review"] = "human_review"
    evidence: list[Evidence] = Field(min_length=1)
    examples: list[Example] = Field(min_length=2)
    negatives: list[str] = Field(min_length=1)
    model: str | None = None
    graph_digest: str | None = None

    @model_validator(mode="after")
    def enforce_contract(self):
        for key, value in CONTRACT.items():
            if getattr(self, key) != value:
                raise ValueError(f"Invalid rule contract for {key}")
        return self


CONTRACT = {
    "captures": ["condition", "element"],
    "preconditions": ["single_binding", "no_alias", "no_async", "explicit_boundary"],
    "dependencies": ["no_template_reference"],
    "operations": ["remove_ngIf", "wrap_if"],
    "validation": ["reparse", "preserve_host", "preserve_condition", "idempotence"],
}
