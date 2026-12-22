"""Commands for proposing, learning and inspecting inactive candidates."""

from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import subprocess

import click

from .learn import DEFAULTS, learn, paired_examples
from .registry import candidates, register, registry
from .schema import Evidence


@click.group()
@click.option("--db", type=click.Path(path_type=Path), default=".reforge/rules.sqlite3")
@click.pass_context
def rules(ctx, db):
    """Manage inactive migration rule candidates."""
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
                               status=stored.status, outcome=outcome)))


@rules.command("learn")
@click.option("--before", required=True, type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--after", required=True, type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--id", "rule_id", default="angular_ngif_to_if")
@click.pass_obj
def learn_rule(db, before, after, rule_id):
    """Infer a conditional wrapper from matching HTML training directories."""
    with opened(db) as conn:
        examples, evidence = paired_examples(before, after)
        save(conn, learn(rule_id, examples, evidence))


@rules.command("generate")
@click.option("--framework", type=click.Choice(["angular"]), default="angular")
@click.option("--migration", type=click.Choice(["control_flow"]), default="control_flow")
@click.option("--project", type=click.Path(exists=True, file_okay=False, path_type=Path), required=True)
@click.option("--docs-db", type=click.Path(path_type=Path), default=".reforge/knowledge.sqlite3",
              envvar="REFORGE_DOCS_DB")
@click.option("--model", envvar="OLLAMA_MODEL", default="qwen2.5-coder:7b")
@click.option("--id", "rule_id", default="angular_ngif_to_if")
@click.pass_obj
def generate(db, framework, migration, project, docs_db, model, rule_id):
    """Request an Ollama proposal grounded in examples, cached guides and project facts."""
    evidence = [Evidence(origin=f"bundled/{framework}/{migration}/example-{i}",
                         digest=sha256(example.model_dump_json().encode()).hexdigest(), line=1)
                for i, example in enumerate(DEFAULTS, 1)]
    with opened(db) as conn:
        save(conn, learn(rule_id, DEFAULTS, evidence, model=model, project=project, docs_db=docs_db))


@rules.command("list")
@click.pass_obj
def list_rules(db):
    """List all candidate versions."""
    with opened(db) as conn:
        click.echo(json.dumps([c.model_dump(include={"id", "version", "status", "host", "selector"})
                               for c in candidates(conn)], indent=2))


@rules.command("inspect")
@click.argument("rule_id")
@click.option("--version", type=click.IntRange(1))
@click.pass_obj
def inspect_rule(db, rule_id, version):
    """Print the latest or selected candidate as JSON."""
    with opened(db) as conn:
        for candidate in candidates(conn):
            if candidate.id == rule_id and (version is None or version == candidate.version):
                click.echo(candidate.model_dump_json(indent=2))
                return
        raise click.ClickException("Unknown candidate or version")
