"""Closed schemas for learned Angular control-flow and signal-input rules."""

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


class RuleVersion(StrictModel):
    schema_version: Literal[1] = 1
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,79}$")
    version: int = Field(ge=1)
    status: Literal["inactive"] = "inactive"
    framework: Literal["angular"] = "angular"
    source_version: Literal["20.3.0"] = "20.3.0"
    target_version: Literal["20.3.0"] = "20.3.0"
    host: str = Field(pattern=r"^(\*|[A-Za-z][\w.:-]*)$")
    fallback: Literal["human_review"] = "human_review"
    evidence: list[Evidence] = Field(min_length=1)


class SignalPair(StrictModel):
    template: str = Field(min_length=1, max_length=255)
    typescript: Example
    html: Example


class SignalCandidate(RuleVersion):
    migration: Literal["signal_inputs"] = "signal_inputs"
    selector: Literal["Component.Input"] = "Component.Input"
    operations: Literal["signal_input_and_template_call"] = "signal_input_and_template_call"
    preconditions: Literal["single_string_input_direct_interpolation"] = "single_string_input_direct_interpolation"
    dependencies: Literal["exclusive_external_template"] = "exclusive_external_template"
    examples: list[SignalPair] = Field(min_length=2)


class Candidate(StrictModel):
    # Preserve the serialized field order used by existing approval digests.
    schema_version: Literal[1] = 1
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,79}$")
    version: int = Field(ge=1)
    status: Literal["inactive"] = "inactive"
    framework: Literal["angular"] = "angular"
    migration: Literal["control_flow"] = "control_flow"
    source_version: Literal["20.3.0"] = "20.3.0"
    target_version: Literal["20.3.0"] = "20.3.0"
    selector: Literal["StructuralDirective.ngIf", "StructuralDirective.ngIfAlias"] = "StructuralDirective.ngIf"
    host: str = Field(pattern=r"^(\*|[A-Za-z][\w.:-]*)$")
    captures: list[Literal["condition", "element", "alias"]]
    preconditions: list[Literal["single_binding", "no_alias", "one_alias", "no_async", "explicit_boundary"]]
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
        contract = ALIAS_CONTRACT if self.selector == ALIAS_CONTRACT["selector"] else CONTRACT
        for key, value in contract.items():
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


ALIAS_CONTRACT = {
    **CONTRACT,
    "selector": "StructuralDirective.ngIfAlias",
    "captures": ["condition", "element", "alias"],
    "preconditions": ["single_binding", "one_alias", "no_async", "explicit_boundary"],
}


class ImportEvidence(Evidence):
    kind: Literal["guide", "codemod", "before", "after"]
    source_range: str = ""
    target_range: str = ""


class ImportCandidate(StrictModel):
    """One versioned, single-binding module move. Never stores executable edits."""

    schema_version: Literal[1] = 1
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,79}$")
    version: int = Field(ge=1)
    status: Literal["inactive"] = "inactive"
    migration: Literal["move_import"] = "move_import"
    framework: str
    source_version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    target_version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    host: str = Field(pattern=r"^(@[\w-]+/)?[\w-]+(/[\w-]+)*$")
    destination: str
    symbol: str = Field(pattern=r"^[A-Za-z_$][A-Za-z0-9_$]*$")
    selector: str
    operations: Literal["replace_module_literal"] = "replace_module_literal"
    preconditions: Literal["single_named_value_preserve_alias"] = "single_named_value_preserve_alias"
    fallback: Literal["human_review"] = "human_review"
    evidence: list[ImportEvidence] = Field(min_length=6)
    examples: list[Example] = Field(min_length=2)
    negatives: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def check_scope(self):
        from packaging.version import Version

        from automigrate.frameworks import PROFILES
        if self.framework not in PROFILES or self.destination != PROFILES[self.framework].destination:
            raise ValueError("Destination must match the selected framework")
        if self.host == self.destination or Version(self.source_version) > Version(self.target_version):
            raise ValueError("Invalid import migration direction")
        expected = f"{self.framework}:{self.source_version}:{self.target_version}:{self.symbol}"
        if isinstance(self, GroupImportCandidate):
            expected += ":group"
        if self.selector != expected:
            raise ValueError("Invalid import selector")
        if {e.kind for e in self.evidence} != {"guide", "codemod", "before", "after"}:
            raise ValueError("Missing evidence for this rule")
        return self


class GroupImportCandidate(ImportCandidate):
    """A separate preview-only contract for evidenced groups of named bindings."""

    symbols: list[str] = Field(min_length=1)
    retained: list[str]
    operations: Literal["move_named_group"] = "move_named_group"
    preconditions: Literal["verified_group_preserve_alias"] = "verified_group_preserve_alias"

    @model_validator(mode="after")
    def group_scope(self):
        import re

        names = self.symbols + self.retained
        if (self.symbol != self.symbols[0] or len(set(names)) != len(names)
                or not all(re.fullmatch(r"[A-Za-z_$][A-Za-z0-9_$]*", s) for s in names)):
            raise ValueError("Invalid grouped import names")
        return self


class RecoveredGroup(GroupImportCandidate):
    fallback_model: str = Field(min_length=1)
    corrections: list[str] = Field(max_length=2)
