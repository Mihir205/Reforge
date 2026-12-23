"""Run each candidate through a reversible validation attempt."""

from __future__ import annotations

import difflib
from pathlib import Path

from langgraph.graph import END, StateGraph

from automigrate.agent.files import save_backup, replace_bytes
from automigrate.agent.nodes.confidence_calculator import AUTO_APPROVE_THRESHOLD, calculate_confidence
from automigrate.agent.nodes.llm_transform import ModelUnavailable, llm_transform_node
from automigrate.agent.nodes.planner import planner_node, _classify_failure, _build_failure_context
from automigrate.agent.nodes.report_generator import report_generator_node
from automigrate.agent.state import MigrationState, ValidationResult, TestResult
from automigrate.mcp_server.tools.apply_ast_transform import apply_ast_transform
from automigrate.mcp_server.tools.run_test_suite import run_test_suite
from automigrate.mcp_server.tools.secrets_scan import run_secrets_scan
from automigrate.mcp_server.tools.static_validation import run_static_validation
from automigrate.mcp_server.tools.verification_agent import run_verification_agent


def propose(state, path):
    if state["current_file"].review_reason:
        return None
    if state["current_file"].strategy == "ambiguous":
        return llm_transform_node(state).get("transformed_content")
    result = apply_ast_transform(str(path), write=False)
    if not result.success:
        raise ValueError(result.error)
    return result.transformed_content


def encode_candidate(original, candidate):
    data = candidate.encode()
    if b"\r\n" in original:
        return data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    return data


def evaluate(state, path, original, candidate):
    name = state["current_file"].file_path
    root = state["project_path"]
    framework = state.get("framework", "angular")
    checks = {}
    test = TestResult(passed=False, skipped=True, total=0, failed=0, logs="Tests skipped")
    if not candidate or candidate == original.decode("utf-8").replace("\r\n", "\n"):
        checks["Transform"] = ValidationResult(
            passed=False, stage="Transform", errors=[state["current_file"].review_reason or "No migration produced"])
        return checks, test

    checks["SecretsScan"] = run_secrets_scan(name, candidate)
    if not checks["SecretsScan"].passed:
        return checks, test
    if (framework == "angular" and path.suffix == ".ts"
            and state["migration_type"] in {"control_flow", "angular_control_flow"}):
        from automigrate.adapters.angular.parser import analyze

        remaining = analyze(candidate, inline=True)["matches"]
        checks["VerificationAgent"] = ValidationResult(
            stage="VerificationAgent", passed=not remaining,
            errors=["Unresolved inline template directives"] if remaining else [])
    else:
        checks["VerificationAgent"] = run_verification_agent(name, candidate)
    if (state["current_file"].strategy == "ambiguous" and framework == "angular"
            and state["migration_type"] in {"control_flow", "angular_control_flow"}):
        from automigrate.adapters.angular.parser import analyze

        parsed = analyze(candidate)
        errors = list(parsed["parseErrors"])
        if parsed["matches"]:
            errors.append("Legacy control-flow directives remain in the proposal.")
        if not parsed["conditionalBlocks"] or "```" in candidate:
            errors.append("Expected an Angular @if block in a complete template.")
        if errors:
            checks["AST"] = ValidationResult(stage="AST", passed=False, errors=errors)
            return checks, test
    data = encode_candidate(original, candidate)
    if path.read_bytes() != original:
        raise RuntimeError(f"Source changed during migration: {name}")
    # Persist recovery information before exposing the candidate to external tools.
    recovery = save_backup(state, name, original, data)
    replace_bytes(path, data)
    try:
        checks.update(run_static_validation(
            name, root, framework=framework, migration_type=state["migration_type"]))
        if all(c.passed or c.skipped for c in checks.values()):
            test = run_test_suite(root, name, framework=framework)
    finally:
        if path.read_bytes() != data:
            raise RuntimeError(f"Concurrent edit during validation: {name}")
        replace_bytes(path, original)
        recovery.unlink()
        recovery.with_suffix(".bak").unlink()
    return checks, test


def attempt_node(state: MigrationState) -> dict:
    task = state["current_file"]
    name = task.file_path
    root = Path(state["project_path"]).resolve()
    path = (root / name).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Migration target outside project")
    original = path.read_bytes()
    history = list(state.get("attempts", {}).get(name, []))
    candidate = ""
    unavailable = False
    try:
        candidate = propose(state, path) or ""
    except Exception as exc:
        unavailable = isinstance(exc, ModelUnavailable)
        message = str(exc) if unavailable else f"Transformation failed: {type(exc).__name__}"
        checks = {"Transform": ValidationResult(
            stage="Transform", passed=False, errors=[message])}
        test = TestResult(passed=False, skipped=True, total=0, failed=0, logs="Tests skipped")
    else:
        checks, test = evaluate(state, path, original, candidate)

    failed = [c for c in checks.values() if not c.passed and not c.skipped]
    category = _classify_failure(checks, test)
    if unavailable:
        category = "model_unavailable"
    elif task.strategy == "ambiguous" and not failed and (test.passed or test.skipped):
        category = "model_review"
    secret = category == "secrets_detected"
    diff = ""
    if candidate and not secret and "Transform" not in checks:
        diff = "\n".join(difflib.unified_diff(
            original.decode().splitlines(), candidate.splitlines(), f"a/{name}", f"b/{name}", lineterm=""))
    score = 0 if secret or "Transform" in checks else calculate_confidence(task.strategy, checks, test.passed and not test.skipped)
    approved = task.strategy == "deterministic" and not failed and test.passed and not test.skipped and score >= AUTO_APPROVE_THRESHOLD
    retry = (not unavailable and not task.review_reason and not approved and not secret and len(history) < state.get("max_retries", 3)
             and (bool(failed) or (not test.passed and not test.skipped)))
    errors = [error for check in failed for error in check.errors]
    history.append({
        "strategy": task.strategy, "score": score, "diff": diff,
        "checks": {key: value.model_dump() for key, value in checks.items()},
        "tests": test.model_dump(), "failure_category": None if approved else category,
    })
    update = {
        "attempts": {name: history}, "retry_counts": {name: len(history) - 1},
        "confidence_scores": {name: score}, "validation_results": {name: checks},
        "test_results": {name: test}, "diff": diff,
    }
    if approved:
        data = encode_candidate(original, candidate)
        if path.read_bytes() != original:
            raise RuntimeError(f"Source changed before approval: {name}")
        save_backup(state, name, original, data)
        replace_bytes(path, data)
        update["completed_files"] = [name]
    elif retry:
        update["failure_context"] = {name: _build_failure_context(
            category, errors, test.logs, state.get("framework", "angular"), state["migration_type"])}
        update["file_queue"] = [task, *state["file_queue"]]
    else:
        update["failure_categories"] = {name: category}
        update["escalated_files"] = [name]
    return update


def record_dry_run_node(state):
    task = state["current_file"]
    return {"attempts": {task.file_path: []}, "completed_files": [task.file_path]}


def route(state):
    if not state["current_file"]:
        return "report_generator"
    return "record_dry_run" if state.get("dry_run") else "attempt"


def create_agent_graph():
    graph = StateGraph(MigrationState)
    graph.add_node("planner", planner_node)
    graph.add_node("attempt", attempt_node)
    graph.add_node("record_dry_run", record_dry_run_node)
    graph.add_node("report_generator", report_generator_node)
    graph.set_entry_point("planner")
    graph.add_conditional_edges("planner", route, ["attempt", "record_dry_run", "report_generator"])
    graph.add_edge("attempt", "planner")
    graph.add_edge("record_dry_run", "planner")
    graph.add_edge("report_generator", END)
    return graph.compile()
