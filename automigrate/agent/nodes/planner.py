from __future__ import annotations

from automigrate.agent.state import FailureCategory, MigrationState

def _classify_failure(
    checks: dict, test,
) -> FailureCategory:
    val = next((v for v in checks.values() if not v.passed and not v.skipped), None)
    if val:
        stage = val.stage.lower()
        if stage == "ast":
            return "syntax_failure"
        if stage == "typecheck":
            return "type_error"
        if stage == "lint":
            return "lint_error"
        if stage == "secretsscan":
            return "secrets_detected"
        if stage == "verificationagent":
            return "syntax_failure"

    if test and not test.skipped and not test.passed:
        return "test_failure"

    return "unknown"


def _build_failure_context(
    category: FailureCategory,
    val_errors: list[str],
    test_logs: str,
    framework: str,
    migration_type: str,
) -> str:
    """Build a targeted natural-language description of the failure for the retry prompt."""
    lines = [f"Previous attempt failed with category: {category}."]

    if val_errors:
        lines.append("Validation errors:")
        lines.extend(f"  - {e}" for e in val_errors)

    if category == "test_failure" and test_logs:
        last_lines = test_logs.strip().splitlines()[-30:]
        lines.append("Test failure output:")
        lines.extend(f"  {l}" for l in last_lines)

    # Load framework-specific hints from the adapter
    try:
        from automigrate.adapters.registry import get_adapter
        adapter = get_adapter(framework)
        category_hints = adapter.get_failure_hints(migration_type)
    except Exception:
        category_hints = {
            "unknown": "Review the full file carefully and ensure the migration is complete.",
        }

    hint = category_hints.get(category, category_hints.get("unknown", "Review carefully."))
    lines.append(f"Correction guidance: {hint}")
    return "\n".join(lines)



def planner_node(state: MigrationState) -> dict:
    queue = list(state.get("file_queue", []))
    if not queue:
        return {"current_file": None}
    task = queue.pop(0)
    if not task.strategy:
        task.strategy = "deterministic"
    return {"current_file": task, "file_queue": queue}

