"""
Angular Framework Adapter.

Encapsulates all Angular-specific knowledge for the Reforge migration pipeline:
- Supported migrations (control flow, standalone components, signals, …)
- File patterns, skip dirs
- Deterministic transform rules
- Migration documentation (for RAG context)
- LLM system prompts and few-shot examples
- Failure recovery hints
- Static validators (tsc, eslint)
- Test command (ng test)

Detection: looks for @angular/core in package.json dependencies.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Callable

from automigrate.adapters.base import FrameworkAdapter, MigrationDescriptor
from automigrate.transforms.base_rules import RuleRegistry

# ── Angular-specific rule registry (wraps existing rules.py) ──────────────────
from automigrate.transforms.angular_control_flow.rules import registry as _angular_registry


# ---------------------------------------------------------------------------
# Docs bundles (one Markdown string per migration type)
# ---------------------------------------------------------------------------

_DOCS_DIR = Path(__file__).parent / "docs"


def _load_doc(filename: str) -> str:
    """Load a bundled documentation file, returning empty string if missing."""
    path = _DOCS_DIR / filename
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


# ---------------------------------------------------------------------------
# Angular Adapter
# ---------------------------------------------------------------------------


class AngularAdapter(FrameworkAdapter):
    """Adapter for Angular framework migrations."""

    name = "angular"
    display_name = "Angular"

    # ── Detection ────────────────────────────────────────────────────────────

    @classmethod
    def detect(cls, project_path: str) -> bool:
        """True if this looks like an Angular project.

        Checks (in order):
          1. package.json has @angular/core dependency (full Angular app)
          2. angular.json exists (workspace config)
          3. .angular/ cache directory exists
          4. HTML files contain *ngIf / *ngFor directives (fixture directories)
        """
        root = Path(project_path)

        # 1. package.json with @angular/core
        pkg = cls._read_json(root / "package.json")
        if pkg is not None:
            all_deps = {
                **pkg.get("dependencies", {}),
                **pkg.get("devDependencies", {}),
            }
            if "@angular/core" in all_deps:
                return True

        # 2. angular.json workspace config
        if (root / "angular.json").exists():
            return True

        # 3. .angular cache dir
        if (root / ".angular").is_dir():
            return True

        # 4. HTML files containing Angular structural directives (fixture dirs)
        import os
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in {"node_modules", ".git", "dist"}]
            for fname in filenames:
                if fname.endswith(".html"):
                    try:
                        content = (Path(dirpath) / fname).read_text(encoding="utf-8", errors="ignore")
                        if any(p in content for p in ("*ngIf", "*ngFor", "*ngSwitch", "[(ngModel)]")):
                            return True
                    except OSError:
                        continue

        return False

    # ── Migrations catalogue ─────────────────────────────────────────────────

    def get_migrations(self) -> list[MigrationDescriptor]:
        return [
            MigrationDescriptor(
                id="control_flow",
                display_name="Control Flow Syntax",
                description=(
                    "Migrate *ngIf / *ngFor / *ngSwitch to the new "
                    "@if / @for / @switch syntax (Angular 17+)"
                ),
                default=True,
            ),
            MigrationDescriptor(
                id="modern_apis",
                display_name="Modern Angular APIs",
                description="Migrate signals, injection and standalone providers in Angular 20.3.0.",
            ),
            MigrationDescriptor(
                id="standalone_components",
                display_name="Standalone Components",
                description=(
                    "Convert NgModule-based components to standalone components "
                    "with explicit imports (Angular 15+)"
                ),
            ),
        ]

    # ── File scanning ─────────────────────────────────────────────────────────

    def get_file_patterns(self, migration_type: str) -> list[str]:
        if migration_type == "control_flow":
            return [".html", ".ts"]
        if migration_type == "standalone_components":
            return [".ts"]
        return [".html", ".ts"]

    def get_skip_dirs(self) -> set[str]:
        return {
            "node_modules",
            ".angular",
            "dist",
            ".git",
            "__pycache__",
            ".venv",
            "venv",
            "coverage",
            "e2e",
        }

    # ── Deterministic rules ───────────────────────────────────────────────────

    def apply_candidate(self, rule, source: str) -> str:
        """Execute only the reviewed, single-host conditional edit contract."""
        from automigrate.rules.learn import inspect_pairs
        from automigrate.rules.schema import Candidate
        from .parser import analyze

        checked = Candidate.model_validate(rule.model_dump())
        alias = "alias" in checked.captures
        match, = inspect_pairs([{"before": source, "after": "", "allowAlias": alias}])
        if not match.get("eligible") or checked.host not in ("*", match["host"]):
            return source
        if alias:
            if "alias" not in match:
                return source
            output = match["output"]
        else:
            parsed = analyze(source, "ngif_simple")
            if parsed["skipped"] or parsed["applied"] != ["ngif_simple"]:
                return source
            output = parsed["output"]
        proof, = inspect_pairs([{"before": source, "after": output, "allowAlias": alias}])
        if not proof.get("eligible") or proof["edits"] != checked.operations:
            raise ValueError("Generated edit did not preserve the matched element and condition")
        return output

    def discover_candidates(self, source: str, migration_type: str) -> list[dict]:
        if migration_type != "control_flow":
            return super().discover_candidates(source, migration_type)
        from .parser import analyze

        return analyze(source)["matches"]

    def get_rule_registry(self, migration_type: str) -> RuleRegistry:
        if migration_type == "control_flow":
            return _angular_registry
        # Other migrations don't have deterministic rules yet → all LLM
        return RuleRegistry(rules=[])

    # ── RAG docs ─────────────────────────────────────────────────────────────

    def get_migration_docs(self, migration_type: str) -> str:
        doc_map = {
            "control_flow": "control_flow.md",
            "standalone_components": "standalone_components.md",
        }
        filename = doc_map.get(migration_type, f"{migration_type}.md")
        doc = _load_doc(filename)
        if not doc:
            return f"# Angular {migration_type} Migration\n\nNo bundled docs found."
        return doc

    # ── LLM prompts ───────────────────────────────────────────────────────────

    def get_llm_system_prompt(self, migration_type: str) -> str:
        if migration_type == "control_flow":
            return (
                "You are an expert Angular developer. Migrate the provided Angular "
                "HTML template to the new Angular v17+ control flow syntax based on "
                "the provided documentation.\n\n"
                "CRITICAL RULES:\n"
                "1. NEVER put @if, @for, or @switch inside HTML tags as attributes.\n"
                "2. The control flow blocks MUST wrap HTML elements, not be inside them.\n"
                "3. Always include a `track` expression in @for blocks.\n"
                "4. Reply ONLY with the rewritten code. Do NOT wrap in markdown code fences.\n\n"
                "DOCS:\n{context}"
            )
        if migration_type == "standalone_components":
            return (
                "You are an expert Angular developer. Convert the provided Angular component "
                "from NgModule-based to standalone. Follow the Angular 15+ standalone API.\n\n"
                "CRITICAL RULES:\n"
                "1. Add `standalone: true` to the @Component decorator.\n"
                "2. Move all NgModule imports directly into the component's `imports` array.\n"
                "3. Remove NgModule references where the component is declared.\n"
                "4. Reply ONLY with the rewritten code. Do NOT wrap in markdown code fences.\n\n"
                "DOCS:\n{context}"
            )
        return (
            "You are an expert Angular developer. Apply the requested migration "
            "based on the provided documentation.\n\n"
            "Reply ONLY with the rewritten code.\n\n"
            "DOCS:\n{context}"
        )

    def get_llm_examples(self, migration_type: str) -> list[tuple[str, str]]:
        if migration_type == "control_flow":
            return [
                (
                    "Migrate this template:\n<div *ngIf=\"condition\">\n  <p>Hello</p>\n</div>",
                    "@if (condition) {\n  <div>\n    <p>Hello</p>\n  </div>\n}",
                ),
                (
                    (
                        "Migrate this template:\n<ul>\n"
                        "  <li *ngFor=\"let item of items; trackBy: trackItem\">\n"
                        "    {{item}}\n  </li>\n</ul>"
                    ),
                    (
                        "<ul>\n  @for (item of items; track trackItem($index, item)) {\n"
                        "    <li>\n      {{item}}\n    </li>\n  }\n</ul>"
                    ),
                ),
            ]
        return []

    # ── Failure recovery hints ────────────────────────────────────────────────

    def get_failure_hints(self, migration_type: str) -> dict[str, str]:
        if migration_type == "control_flow":
            return {
                "syntax_failure": (
                    "Ensure all @if / @for / @switch blocks have matching opening and "
                    "closing braces. Do not leave any *ngIf, *ngFor, or *ngSwitch "
                    "attributes in the output."
                ),
                "type_error": (
                    "Check that all variable bindings reference properties that exist on "
                    "the component class. Prefer using the `as` alias pattern inside @if "
                    "to ensure type narrowing."
                ),
                "lint_error": (
                    "Ensure consistent indentation (2 spaces), no trailing whitespace, "
                    "and no unused template variables."
                ),
                "secrets_detected": (
                    "STOP. Do not include any API keys, passwords, tokens, or placeholder "
                    "credentials in the output. Never reproduce secrets from context files."
                ),
                "test_failure": (
                    "The transformed template broke at least one behavioral test. "
                    "Carefully preserve all existing data bindings, event handlers, "
                    "and template variables."
                ),
                "unknown": (
                    "Review the full template carefully and ensure the migration is "
                    "complete and correct."
                ),
            }
        return {
            "syntax_failure": "Check syntax carefully after migration.",
            "test_failure": "Preserve all existing behavior and data bindings.",
            "unknown": "Review the full file carefully.",
        }

    # ── Testing ───────────────────────────────────────────────────────────────

    def get_test_command(self, project_path: str) -> list[str] | None:
        """Use the Angular CLI or a declared package test script."""
        if (Path(project_path) / "angular.json").exists():
            return ["npx", "ng", "test", "--watch=false"]
        package = Path(project_path) / "package.json"
        if package.is_file():
            scripts = json.loads(package.read_text(encoding="utf-8")).get("scripts", {})
            if scripts.get("test"):
                return ["npm", "test"]
        return None

    # ── Static validators ─────────────────────────────────────────────────────

    def get_static_validators(self, migration_type: str) -> list[Callable]:
        """Return TypeScript + ESLint validators for Angular projects."""
        validators = []

        def _tsc_validator(file_path: str, content: str, project_path: str):
            """Run tsc --noEmit for TypeScript type checking."""
            from automigrate.agent.state import ValidationResult

            tsconfig = Path(project_path) / "tsconfig.json"
            if not tsconfig.exists():
                return ValidationResult(
                    passed=False, skipped=True,
                    stage="TypeCheck",
                    errors=["[SKIPPED] No tsconfig.json found"],
                )
            try:
                res = subprocess.run(
                    [shutil.which("npx") or "npx", "tsc", "--noEmit"],
                    cwd=project_path,
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                passed = res.returncode == 0
                return ValidationResult(
                    passed=passed,
                    stage="TypeCheck",
                    errors=[res.stdout + "\n" + res.stderr] if not passed else [],
                )
            except Exception as e:
                return ValidationResult(passed=False, stage="TypeCheck", errors=[str(e)])

        def _eslint_validator(file_path: str, content: str, project_path: str):
            """Run eslint if config exists."""
            from automigrate.agent.state import ValidationResult

            eslint_config = Path(project_path) / ".eslintrc.json"
            if not eslint_config.exists():
                return ValidationResult(
                    passed=False, skipped=True,
                    stage="Lint",
                    errors=["[SKIPPED] No eslint config found"],
                )
            try:
                res = subprocess.run(
                    [shutil.which("npx") or "npx", "eslint", file_path],
                    cwd=project_path,
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                passed = res.returncode == 0
                return ValidationResult(
                    passed=passed,
                    stage="Lint",
                    errors=[res.stdout + "\n" + res.stderr] if not passed else [],
                )
            except Exception as e:
                return ValidationResult(passed=False, stage="Lint", errors=[str(e)])

        validators.extend([_tsc_validator, _eslint_validator])
        return validators
