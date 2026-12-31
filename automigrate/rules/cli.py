"""Commands for learning, reviewing and applying versioned rules."""

from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import subprocess

import click

from automigrate.frameworks import PROFILES

from .learn import DEFAULTS, learn, paired_examples
from .registry import approve, candidates, get_candidate, lifecycle, register, registry, transition
from .schema import Evidence


@click.group()
@click.option("--db", type=click.Path(path_type=Path), default=".reforge/rules.sqlite3")
@click.pass_context
def rules(ctx, db):
    """Manage candidate validation, approval and execution."""
    ctx.obj = db


@contextmanager
def opened(path):
    try:
        with registry(path) as db:
            yield db
    except (ValueError, OSError, sqlite3.Error, subprocess.TimeoutExpired) as exc:
        raise click.ClickException(str(exc)) from exc


def save(db, candidate):
    stored, outcome = register(db, candidate)
    click.echo(json.dumps(dict(id=stored.id, version=stored.version,
                               status=lifecycle(db, stored)[0], outcome=outcome)))


@rules.command("learn")
@click.option("--before", required=True, type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--after", required=True, type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--migration", type=click.Choice(["control_flow", "signal_inputs"]), default="control_flow")
@click.option("--id", "rule_id")
@click.pass_obj
def learn_rule(db, before, after, rule_id, migration):
    """Learn a conditional or a paired signal-input edit from matching directories."""
    with opened(db) as conn:
        if migration == "signal_inputs":
            from .signal import learn as learn_signal
            return save(conn, learn_signal(rule_id or "angular_signal_input", before, after))
        examples, evidence = paired_examples(before, after)
        candidate = learn(rule_id or "angular_ngif_to_if", examples, evidence)
        if not rule_id and "alias" in candidate.captures:
            candidate = candidate.model_copy(update={"id": "angular_ngif_alias"})
        save(conn, candidate)


@rules.command("generate")
@click.option("--framework", type=click.Choice(["angular"]), default="angular")
@click.option("--migration", type=click.Choice(["control_flow", "signal_inputs"]), default="control_flow")
@click.option("--project", type=click.Path(exists=True, file_okay=False, path_type=Path), required=True)
@click.option("--docs-db", type=click.Path(path_type=Path), default=".reforge/knowledge.sqlite3",
              envvar="REFORGE_DOCS_DB")
@click.option("--model", envvar="OLLAMA_MODEL", default="qwen2.5-coder:7b")
@click.option("--id", "rule_id")
@click.pass_obj
def generate(db, framework, migration, project, docs_db, model, rule_id):
    """Generate control flow with Ollama or signal inputs with Angular's schematic."""
    if migration == "signal_inputs":
        from .signal import generate as generate_signal
        with opened(db) as conn:
            return save(conn, generate_signal(rule_id or "angular_signal_input", project))
    rule_id = rule_id or "angular_ngif_to_if"
    evidence = [Evidence(origin=f"bundled/{framework}/{migration}/example-{i}",
                         digest=sha256(example.model_dump_json().encode()).hexdigest(), line=1)
                for i, example in enumerate(DEFAULTS, 1)]
    with opened(db) as conn:
        save(conn, learn(rule_id, DEFAULTS, evidence, model=model, project=project, docs_db=docs_db))


@rules.command("derive")
@click.option("--fallback-model", help="Local Ollama model for unsupported import groups.")
@click.option("--retries", type=click.IntRange(0, 2), default=1, show_default=True)
@click.option("--framework", type=click.Choice(list(PROFILES)), required=True)
@click.option("--from-version", "source", required=True)
@click.option("--to-version", "target", required=True)
@click.option("--before", required=True, type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--after", required=True, type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--docs-db", type=click.Path(path_type=Path), default=".reforge/knowledge.sqlite3",
              envvar="REFORGE_DOCS_DB")
@click.option("--id", "rule_id", required=True)
@click.pass_obj
def derive_rule(db, **options):
    """Infer a named import move from paired examples and versioned guide/codemod evidence."""
    from .imports import derive

    with opened(db) as conn:
        candidate = derive(**options)
        if isinstance(candidate, dict):
            click.echo(json.dumps(candidate, indent=2))
            raise click.exceptions.Exit(2)
        save(conn, candidate)


@rules.command("infer")
@click.option("--framework", required=True)
@click.option("--from-version", "source", required=True)
@click.option("--to-version", "target", required=True)
@click.option("--before", required=True, type=click.Path(exists=True, path_type=Path))
@click.option("--after", required=True, type=click.Path(exists=True, path_type=Path))
@click.option("--id", "rule_id", required=True)
@click.pass_obj
def infer_rule(db, **options):
    """Infer a package API rename from paired JS/TS files or directories."""
    from .calls import derive

    with opened(db) as conn:
        save(conn, derive(**options))


@rules.command("assist")
@click.option("--framework", required=True)
@click.option("--from-version", "source", required=True)
@click.option("--to-version", "target", required=True)
@click.option("--before", required=True, type=click.Path(exists=True, path_type=Path))
@click.option("--after", required=True, type=click.Path(exists=True, path_type=Path))
@click.option("--project", required=True, type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--query", required=True)
@click.option("--docs-db", type=click.Path(path_type=Path), default=".reforge/knowledge.sqlite3",
              envvar="REFORGE_DOCS_DB")
@click.option("--model", default="qwen2.5-coder:3b", show_default=True)
@click.option("--retries", type=click.IntRange(0, 2), default=1)
@click.option("--cloud-url", help="HTTPS chat completions endpoint. Requires --allow-cloud.")
@click.option("--allow-cloud", is_flag=True, help="Send documentation and project facts externally.")
@click.option("--id", "rule_id", required=True)
@click.pass_obj
def assist_rule(db, **options):
    """Propose a tested inactive rule or emit structured human-review findings."""
    from .assisted import propose

    with opened(db) as conn:
        candidate = propose(**options)
        if isinstance(candidate, dict):
            click.echo(json.dumps(candidate, indent=2))
            raise click.exceptions.Exit(2)
        save(conn, candidate)


@rules.command("list")
@click.pass_obj
def list_rules(db):
    """List all candidate versions."""
    with opened(db) as conn:
        click.echo(json.dumps([c.model_dump(include={"id", "version", "host", "selector",
                                                     "framework", "migration"})
                               | {"status": lifecycle(conn, c)[0]}
                               for c in candidates(conn)], indent=2))


@rules.command("inspect")
@click.argument("rule_id")
@click.option("--version", type=click.IntRange(1))
@click.pass_obj
def inspect_rule(db, rule_id, version):
    """Print the latest or selected candidate as JSON."""
    with opened(db) as conn:
        candidate = get_candidate(conn, rule_id, version)
        status, checks = lifecycle(conn, candidate)
        click.echo(json.dumps(candidate.model_dump() | {"status": status, "checks": checks}, indent=2))


def versioned(command):
    command = click.option("--version", type=click.IntRange(1), required=True)(command)
    return click.argument("rule_id")(command)


@rules.command("preview")
@versioned
@click.option("--project", required=True, type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.pass_obj
def preview_rule(db, rule_id, version, project):
    """Preview an approved rule without writing project files."""

    with opened(db) as conn:
        rule = get_candidate(conn, rule_id, version)
        if lifecycle(conn, rule)[0] != "active":
            raise ValueError("Select an approved rule")
        if rule.migration == "rename_call":
            from .calls import preview
        elif rule.migration == "move_import":
            from .imports import preview
        elif rule.migration == "control_flow":
            from .template_preview import preview
        else:
            raise ValueError("Select an import move, conditional or call rename")
        click.echo(json.dumps(preview(rule, project), indent=2))


@rules.command("preview-imports")
@click.option("--framework", type=click.Choice(["react", "vue", "preact"]), required=True)
@click.option("--project", type=click.Path(exists=True, file_okay=False, path_type=Path), required=True)
def preview_imports(framework, project):
    """Preview pinned API moves across import forms without modifying application files."""
    from .import_plan import preview

    try:
        click.echo(json.dumps(preview(framework, project), indent=2))
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        raise click.ClickException(str(exc)) from exc


@rules.command("discover-imports")
@click.option("--pattern",type=click.Choice(["declaration","named"]),default=None)
@click.option("--framework", type=click.Choice(["react", "vue", "preact"]), required=True)
@click.option("--project", type=click.Path(exists=True, file_okay=False, path_type=Path), required=True)
@click.option("--model", help="Installed local Ollama model.")
@click.option("--candidate", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--save", type=click.Path(dir_okay=False, path_type=Path))
def discover_imports(framework, project, model, candidate, save, pattern):
    """Group skipped imports and preview restricted model-assisted rules."""
    from .discovery import discover
    from .named_discovery import discover_named

    if model and candidate:
        raise click.UsageError("Choose a model or a saved candidate")
    try:
        if save and save.resolve().is_relative_to(project.resolve()):
            raise ValueError("Save candidates outside the source project")
        if pattern == "declaration" and framework != "react":
            raise ValueError("Declaration discovery supports React only")
        named = pattern == "named" or framework != "react"
        handler = discover_named if named else discover
        result = handler(framework, project, model=model, candidate=candidate)
        if save and "candidate" in result:
            with save.open("x", encoding="utf8") as handle:
                json.dump(result["candidate"], handle, indent=2)
        click.echo(json.dumps(result, indent=2))
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        raise click.ClickException(str(exc)) from exc


@rules.command("coordinate")
@versioned
@click.option("--project", required=True, type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--output-dir", default="reports", type=click.Path(file_okay=False, path_type=Path))
@click.option("--apply-plan", help="Exact digest returned by the reviewed preview.")
@click.pass_obj
def coordinate_rule(db, rule_id, version, project, output_dir, apply_plan):
    """Check a target-version TypeScript project and coordinate named import moves."""
    from .coordinate import coordinate
    from .registry import audit
    from .validation import validate

    with opened(db) as conn:
        conn.execute("BEGIN IMMEDIATE")
        rule = get_candidate(conn, rule_id, version)
        if rule.migration != "move_import" or lifecycle(conn, rule)[0] != "active":
            raise ValueError("Select an approved import rule")
        validate(conn, rule)
        try:
            result = coordinate(project, rule, output_dir, apply_plan)
        except Exception as exc:
            if apply_plan is not None:
                audit(conn, rule, "execution", dict(error=type(exc).__name__))
                conn.commit()
            raise
        if apply_plan is not None:
            audit(conn, rule, "execution", result)
        click.echo(json.dumps(result, indent=2))


@rules.command("validate")
@versioned
@click.pass_obj
def validate_rule(db, rule_id, version):
    """Check the schema, evidence, match scope and conflicts."""
    from .validation import validate

    with opened(db) as conn:
        click.echo(json.dumps(validate(conn, get_candidate(conn, rule_id, version))))


@rules.command("test")
@versioned
@click.pass_obj
def test_rule(db, rule_id, version):
    """Test positive and negative cases, compile and render the held-out edit."""
    from .validation import exercise

    with opened(db) as conn:
        conn.execute("BEGIN IMMEDIATE")
        rule = get_candidate(conn, rule_id, version)
        transition(conn, rule, "inactive", {})
        conn.commit()
        try:
            checks = exercise(conn, rule)
        except Exception as exc:
            from .registry import audit
            audit(conn, rule, "test_failed", {"error": type(exc).__name__})
            conn.commit()
            raise
        conn.execute("BEGIN IMMEDIATE")
        if lifecycle(conn, rule)[0] != "inactive":
            raise ValueError("Rule status changed during testing")
        transition(conn, rule, "tested", checks)
        click.echo(json.dumps(checks))


@rules.command("promote")
@versioned
@click.pass_obj
def promote_rule(db, rule_id, version):
    """Test a low-risk revision and activate only after all policy checks pass."""
    from .promotion import promote

    with opened(db) as conn:
        result = promote(conn, get_candidate(conn, rule_id, version))
    click.echo(json.dumps(result, indent=2))
    if result["status"] != "active":
        raise click.exceptions.Exit(2)


@rules.command("rollback")
@versioned
@click.pass_obj
def rollback_promotion(db, rule_id, version):
    """Undo an automatic activation without editing project files."""
    from .promotion import rollback

    with opened(db) as conn:
        result = rollback(conn, get_candidate(conn, rule_id, version))
    click.echo(json.dumps(result, indent=2))


@rules.command("history")
@click.argument("rule_id")
@click.pass_obj
def rule_history(db, rule_id):
    """Show the rule's audit events and exact revision digests."""
    from .promotion import history

    with opened(db) as conn:
        click.echo(json.dumps(history(conn, rule_id), indent=2))


@rules.command("approve")
@versioned
@click.pass_obj
def approve_rule(db, rule_id, version):
    """Explicitly activate one successfully tested version."""
    with opened(db) as conn:
        conn.execute("BEGIN IMMEDIATE")
        approve(conn, get_candidate(conn, rule_id, version))
    click.echo(f"Approved {rule_id} v{version}")


@rules.command("disable")
@versioned
@click.pass_obj
def disable_rule(db, rule_id, version):
    """Block further use until retested and approved."""
    with opened(db) as conn:
        conn.execute("BEGIN IMMEDIATE")
        rule = get_candidate(conn, rule_id, version)
        transition(conn, rule, "disabled", lifecycle(conn, rule)[1])
    click.echo(f"Disabled {rule_id} v{version}")


@rules.command("dry-run")
@click.argument("project", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--docs-db", type=click.Path(path_type=Path), default=".reforge/knowledge.sqlite3",
              envvar="REFORGE_DOCS_DB")
@click.pass_obj
def dry_run(db, project, docs_db):
    """Preview Angular template impacts and missing rules without editing sources."""
    from .workflow import planning

    try:
        result = planning.invoke(dict(root=project.resolve(), db=db, docs=docs_db))
    except (ValueError, OSError, sqlite3.Error, subprocess.TimeoutExpired) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps(result, indent=2))


@rules.command("apply")
@versioned
@click.option("--template-plan", help="Reviewed multi-site Angular preview digest.")
@click.option("--project", required=True, type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--output-dir", default="reports", type=click.Path(path_type=Path))
@click.pass_obj
def apply_version(db, rule_id, version, project, output_dir, template_plan):
    """Apply an approved rule as one reversible project change."""
    from .workflow import execution

    try:
        result = execution.invoke(dict(db=db, rule_id=rule_id, version=version,
                                       root=project, output=output_dir, template_plan=template_plan))
    except (ValueError, OSError, sqlite3.Error, subprocess.TimeoutExpired) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps(result))
    if result["status"] not in {"applied", "no_matches"}:
        raise click.exceptions.Exit(1)

@rules.command("refresh")
@click.option("--framework", multiple=True, type=click.Choice(list(PROFILES)))
@click.pass_obj
def refresh_rules(db, framework):
    """Record npm releases and identify revisions requiring review."""
    import httpx
    from .learning import refresh

    with opened(db) as conn, httpx.Client(timeout=15) as client:
        click.echo(json.dumps(refresh(conn, client, framework or PROFILES)))


@rules.command("retire")
@versioned
@click.option("--reason", required=True)
@click.pass_obj
def retire_rule(db, rule_id, version, reason):
    """Permanently retire one revision and keep its evidence."""
    with opened(db) as conn:
        if not reason.strip():
            raise ValueError("A reason is required")
        conn.execute("BEGIN IMMEDIATE")
        rule = get_candidate(conn, rule_id, version)
        transition(conn, rule, "retired", dict(reason=reason))
        click.echo(json.dumps(dict(id=rule.id, version=version, status="retired")))


@rules.command("correct")
@versioned
@click.option("--before", required=True, type=click.Path(exists=True, path_type=Path))
@click.option("--after", required=True, type=click.Path(exists=True, path_type=Path))
@click.option("--docs-db", type=click.Path(path_type=Path), default=".reforge/knowledge.sqlite3",
              envvar="REFORGE_DOCS_DB")
@click.option("--reviewer", required=True)
@click.option("--reason", required=True)
@click.pass_obj
def correct_rule(db, rule_id, version, **options):
    """Learn an inactive revision from reviewed replacement examples."""
    from .learning import correct

    with opened(db) as conn:
        rule = correct(conn, get_candidate(conn, rule_id, version), **options)
        click.echo(json.dumps(dict(id=rule.id, version=rule.version, status="inactive")))
