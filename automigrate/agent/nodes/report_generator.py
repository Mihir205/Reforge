"""
Report Generator Node.

Generates the final migration report for the run:
  - reports/run_<id>/report.json   (canonical, machine-readable)
  - reports/run_<id>/report.md     (human-readable rendering)
  - reports/run_<id>/review/       (per-file review tickets for escalated files)
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from automigrate.agent.state import MigrationState, MigrationReport
from automigrate.agent.nodes.confidence_calculator import AUTO_APPROVE_THRESHOLD
from automigrate.mcp_server.tools.create_review_ticket import create_review_ticket


def _generate_md(report_dict: dict, run_dir: Path) -> str:
    """Render report.json into a human-readable markdown string."""
    s = report_dict["summary"]
    files = report_dict["files"]
    ts = report_dict["timestamp"]

    lines = [
        f"# AutoMigrate Report — `{report_dict['run_id']}`",
        f"",
        f"**Timestamp:** {ts}  ",
        f"**Project:** `{report_dict['project']}`  ",
        f"**Migration:** `{report_dict['migration_type']}`",
        f"",
        f"## Summary",
        f"",
        f"| Metric | Value |",
        f"|---|---|",
        f"| Total files | {s['total_files']} |",
        f"| Auto-approved (≥{AUTO_APPROVE_THRESHOLD:.0f}) | {s['auto_approved']} |",
        f"| Flagged for review | {s['flagged_for_review']} |",
        f"| Avg confidence | {s['avg_confidence']:.1f} |",
        f"| Estimated time saved | {s['time_saved_estimate_hours']:.1f} h |",
        f"",
        f"## File Details",
        f"",
        f"| File | Strategy | Confidence | Retries | Status |",
        f"|---|---|---|---|---|",
    ]

    if report_dict.get("rule"):
        rule = report_dict["rule"]
        lines.insert(5, f"**Rule:** `{rule['id']}` v{rule['version']}")

    for f in files:
        status = "✅ Auto-approved" if not f["human_review_required"] else "⚠️ Review required"
        if report_dict.get("dry_run"):
            status = "Planned"
        lines.append(
            f"| `{f['file']}` | {f['strategy']} | {f['confidence_score']} | {f['retry_count']} | {status} |"
        )

    if any(f["human_review_required"] for f in files):
        lines += [
            f"",
            f"## Review Required",
            f"",
            f"The following files need human review (see `{run_dir}/review/`):",
            f"",
        ]
        for f in files:
            if f["human_review_required"]:
                lines.append(f"- `{f['file']}` (confidence {f['confidence_score']}, {f.get('failure_category', 'n/a')})")

    return "\n".join(lines)


def report_generator_node(state: MigrationState) -> dict:
    """Terminal node that generates the final migration report."""
    completed = state.get("completed_files", [])
    escalated = state.get("escalated_files", [])
    total = len(completed) + len(escalated)
    approved = 0 if state.get("dry_run") else len(completed)
    run_id = state.get("run_id", f"run_{datetime.now().strftime('%Y_%m_%d_%H%M')}")

    output_dir = state.get("output_dir", "reports")
    # Build per-run output directory
    run_dir = Path(output_dir) / run_id
    review_dir = run_dir / "review"
    run_dir.mkdir(parents=True, exist_ok=True)

    file_records = []
    all_scores = state.get("confidence_scores", {})
    avg_confidence = sum(all_scores.values()) / len(all_scores) if all_scores else 0
    for fp in completed + escalated:
        history = state["attempts"][fp]
        last = history[-1] if history else {}
        checks = last.get("checks", {})
        tests = last.get("tests", {})
        validation = {}
        for stage, key in (("VerificationAgent", "verification"), ("AST", "ast"),
                           ("TypeCheck", "type_check"), ("Lint", "lint"),
                           ("SecretsScan", "secrets_scan"), ("tests", "tests")):
            check = tests if stage == "tests" else checks.get(stage)
            status = "skip"
            if check and not check["skipped"]:
                status = "pass" if check["passed"] else "fail"
            validation[key] = status
        score = all_scores.get(fp, 0)
        strategy = last.get("strategy", "planned")
        category = last.get("failure_category")
        file_records.append({
            **({"rule": state["rule"]} if state.get("rule") else {}),
            "file": fp, "strategy": strategy, "confidence_score": score,
            "validation": validation, "attempts": history,
            "retry_count": state.get("retry_counts", {}).get(fp, 0),
            "failure_category": category, "human_review_required": fp in escalated,
            "trace_url": None,
        })
        if fp in escalated:
            errors = [msg for result in checks.values() for msg in result["errors"]]
            create_review_ticket(
                file_path=fp, confidence_score=score, strategy=strategy,
                diff=last["diff"], validation_errors=errors,
                test_logs=tests["logs"], run_id=run_id, output_dir=str(review_dir),
                retry_count=len(history) - 1, category=category,
            )

    report_dict = {
        **({"rule": state["rule"]} if state.get("rule") else {}),
        "run_id": run_id,
        **({"impacts": state["impacts"]} if state.get("impacts") else {}),
        "framework": state.get("framework", "angular"),
        "dry_run": state.get("dry_run", False),
        "timestamp": datetime.now().isoformat(),
        "project": state.get("project_path"),
        "migration_type": state.get("migration_type"),
        "files": file_records,
        "summary": {
            "total_files": total,
            "auto_approved": approved,
            "flagged_for_review": len(escalated),
            "avg_confidence": round(avg_confidence, 1),
            "time_saved_estimate_hours": round(approved * 15 / 60, 2),
        },
    }

    # 4. Write report.json (canonical)
    json_path = run_dir / "report.json"
    json_path.write_text(json.dumps(report_dict, indent=2), encoding="utf-8")

    # 5. Write report.md (derived, never maintained separately)
    md_content = _generate_md(report_dict, run_dir)
    md_path = run_dir / "report.md"
    md_path.write_text(md_content, encoding="utf-8")

    report = MigrationReport(
        total_files=total,
        successful_files=approved,
        escalated_files=len(escalated),
        estimated_time_saved_minutes=approved * 15,
    )

    return {"report": report}

