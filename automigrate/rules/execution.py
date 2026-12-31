"""Apply one approved rule version to a coordinated set of Angular templates."""

from collections import Counter
import difflib
import json
from pathlib import Path
from uuid import uuid4

from automigrate.adapters.registry import get_adapter
from automigrate.agent.files import replace_bytes, rollback_run, save_backup
from automigrate.agent.graph import encode_candidate
from automigrate.agent.nodes.confidence_calculator import AUTO_APPROVE_THRESHOLD, calculate_confidence
from automigrate.agent.nodes.report_generator import report_generator_node
from automigrate.agent.state import TestResult
from automigrate.analysis.graph import build_graph, impact
from automigrate.mcp_server.tools.run_test_suite import run_test_suite
from automigrate.mcp_server.tools.secrets_scan import run_secrets_scan
from automigrate.mcp_server.tools.static_validation import run_static_validation
from automigrate.mcp_server.tools.verification_agent import run_verification_agent
from .registry import digest, lifecycle, check_conflicts


def plan(root, rule, impacts=None):
    manifest = root / "node_modules/@angular/core/package.json"
    if not manifest.is_file() or json.loads(manifest.read_text())["version"] != rule.target_version:
        raise ValueError(f"Rule requires installed Angular {rule.target_version}")
    graph = build_graph(root)
    owners = Counter(edge["target"] for edge in graph["edges"] if edge["kind"] == "USES_TEMPLATE")
    transform = get_adapter(rule.framework).apply_candidate
    edits = {}
    for unit in graph["migration_units"]:
        for name in unit:
            if owners[name] != 1 or not name.endswith(".html"):
                continue
            path = root / name
            if not path.resolve().is_relative_to(root):
                raise ValueError("Template outside project")
            original = path.read_bytes()
            source = original.decode("utf-8").replace("\r\n", "\n")
            if "*ngIf" not in source:
                continue
            output = transform(rule, source)
            if output == source:
                continue
            if transform(rule, output) != output:
                raise ValueError(f"Non-idempotent rule on {name}")
            if not run_secrets_scan(name, output).passed:
                raise ValueError(f"Secrets check blocked {name}")
            edits[name] = (original, encode_candidate(original, output))
            if impacts is not None:
                impacts[name] = impact(graph, name)["affected"]
    return edits


def apply_rule(db, rule, project: Path, output: Path, *, template_plan=None):
    from .schema import Candidate, SignalCandidate

    if rule.migration not in {"control_flow", "signal_inputs", "move_import", "rename_call"}:
        raise ValueError("Unsupported rule operation")
    if rule.migration in {"control_flow", "signal_inputs"}:
        model = Candidate if rule.migration == "control_flow" else SignalCandidate
        rule = model.model_validate_json(rule.model_dump_json())
    if template_plan is not None and rule.migration != "control_flow":
        raise ValueError("A template plan requires an Angular conditional rule")
    if rule.migration in {"move_import", "rename_call"}:
        raise ValueError("Import and call rules are preview-only. Use rules preview.")
    if lifecycle(db, rule)[0] != "active":
        raise ValueError("Only an approved, active version can be applied")
    check_conflicts(db, rule)
    if rule.migration == "signal_inputs":
        from automigrate.adapters.angular.standalone import run
        report = run(project, output, False, rule.migration, rule)
        return dict(status="applied" if report["files"] else "no_matches",
                    changed=len(report["files"]), rule=report["rule"],
                    run_dir=str(output / report["run_id"]))
    root = project.resolve()
    impacts = {}
    if template_plan is None:
        edits = plan(root, rule, impacts)
    else:
        from .template_preview import prepare, verify
        preview, edits = prepare(rule, root)
        if preview["plan"] != template_plan:
            raise ValueError("Stale or mismatched template plan. Preview again")
        impacts = {name: row["affected"] for name, row in preview["changes"].items()}
    if not edits:
        return {"changed": 0, "status": "no_matches"}
    run_id = "run_" + uuid4().hex
    folder = output / run_id
    state = dict(project_path=str(root), framework=rule.framework, migration_type=rule.migration,
                 output_dir=str(output), run_id=run_id, attempts={}, confidence_scores={}, impacts=impacts,
                 rule={"id": rule.id, "version": rule.version, "digest": digest(rule)})
    checks = {}
    tests = TestResult(passed=False, skipped=True, failed=0, total=0, logs="Skipped")
    failure = None
    staged = []
    try:
        for name, (original, migrated) in edits.items():
            save_backup(state, name, original, migrated)
        for name, (original, migrated) in edits.items():
            path = root / name
            if path.read_bytes() != original:
                raise ValueError(f"Concurrent edit to {name}")
            staged.append(name)
            replace_bytes(path, migrated)
        for name, (original, data) in edits.items():
            text = data.decode()
            verification = (run_verification_agent(name, text) if template_plan is None
                            else verify(rule, name, original, (root / name).read_bytes()))
            checks[name] = {
                "SecretsScan": run_secrets_scan(name, text),
                "VerificationAgent": verification,
                **run_static_validation(name, str(root), framework=rule.framework,
                                        migration_type=rule.migration),
            }
        if any(not c.passed and not c.skipped for group in checks.values() for c in group.values()):
            failure = "validation_failure"
        else:
            tests = run_test_suite(str(root), framework=rule.framework)
            if tests.skipped or not tests.passed:
                failure = "tests_skipped" if tests.skipped else "test_failure"
        for name, (original, migrated) in edits.items():
            if (root / name).read_bytes() != migrated:
                raise ValueError(f"Template changed during validation: {name}")
            score = calculate_confidence("deterministic", checks[name], tests.passed and not tests.skipped)
            if score < AUTO_APPROVE_THRESHOLD and not failure:
                failure = "insufficient_confidence"
            state["confidence_scores"][name] = score
            diff = "\n".join(difflib.unified_diff(
                original.decode().splitlines(), migrated.decode().splitlines(),
                f"a/{name}", f"b/{name}", lineterm=""))
            state["attempts"][name] = [dict(
                strategy="deterministic", rule=state["rule"], diff=diff, score=score,
                checks={key: value.model_dump() for key, value in checks[name].items()},
                tests=tests.model_dump(),
            )]
        for attempts in state["attempts"].values():
            attempts[0]["failure_category"] = failure
        state["escalated_files" if failure else "completed_files"] = list(edits)
        if failure:
            rollback_run(root, folder)
        report_generator_node(state)
    except BaseException:
        conflicts = []
        for name in reversed(staged):
            path = root / name
            original, migrated = edits[name]
            try:
                current = path.read_bytes()
                if current == migrated:
                    replace_bytes(path, original)
                elif current != original:
                    conflicts.append(name)
            except OSError:
                conflicts.append(name)
        if conflicts:
            raise ValueError(f"Manual recovery required for {', '.join(conflicts)}. Backups in {folder}")
        raise
    return {"status": failure or "applied", "changed": 0 if failure else len(edits),
            "run_dir": str(folder), "rule": state["rule"]}
