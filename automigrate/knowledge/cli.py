"""Explicit network sync and offline migration knowledge commands."""

from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3

import click
import httpx

from .catalog import CATALOG
from .search import MODES, search
from .store import bundled, database, ingest, sync


@click.group()
@click.option("--db", type=click.Path(path_type=Path), default=".reforge/knowledge.sqlite3",
              envvar="REFORGE_DOCS_DB", show_default=True)
@click.pass_context
def docs(ctx, db):
    """Manage versioned migration sources and search cached passages."""
    ctx.obj = db


@contextmanager
def opened(path):
    try:
        with database(path) as db:
            yield db
    except ImportError as exc:
        raise click.ClickException("Install the knowledge extra for model-backed search.") from exc
    except (OSError, ValueError, RuntimeError, sqlite3.Error, httpx.HTTPError) as exc:
        raise click.ClickException(str(exc)) from exc


@docs.command("ingest")
@click.argument("path", required=False, type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--framework", default="angular")
@click.option("--migration", default="general")
@click.option("--kind", type=click.Choice(["guide", "release", "deprecation", "codemod", "example", "user"]),
              default="user")
@click.option("--source-range", default="", help="Source specifier, e.g. >=16,<18")
@click.option("--target-range", default="", help="Target specifier, e.g. ==20.3.0")
@click.pass_obj
def add_source(db, path, framework, migration, kind, source_range, target_range):
    """Load bundled guides, or index one local text file as data."""
    with opened(db) as conn:
        if path is None:
            if framework not in {"angular", "react"}:
                raise click.UsageError("Provide a file for frameworks without bundled guides.")
            if source_range or target_range or migration != "general" or kind != "user":
                raise click.UsageError("Provide a file when specifying custom metadata.")
            bundled(conn, framework)
        else:
            ingest(conn, path.read_text(encoding="utf-8-sig"), framework=framework,
                   migration=migration, kind=kind, origin=str(path.resolve()),
                   source_range=source_range, target_range=target_range)
    click.echo(f"Indexed {path or framework} in {db}")


@docs.command("sync")
@click.option("--framework", type=click.Choice(["angular", *CATALOG, "all"]), default="angular")
@click.pass_obj
def sync_sources(db, framework):
    """Refresh reviewed migration sources from GitHub in one transaction."""
    with opened(db) as conn:
        sync(conn, framework)
    click.echo(f"Synced {framework} sources in {db}")


@docs.command("list")
@click.pass_obj
def list_sources(db):
    """Show cached source metadata as JSON."""
    with opened(db) as conn:
        rows = conn.execute("SELECT * FROM sources ORDER BY framework,migration,origin")
        click.echo(json.dumps([dict(row) for row in rows], indent=2))


@docs.command("search")
@click.argument("query")
@click.option("--framework", default="angular")
@click.option("--migration")
@click.option("--from-version", "source")
@click.option("--to-version", "target")
@click.option("--limit", type=click.IntRange(1, 50), default=3)
@click.option("--mode", type=click.Choice(MODES), default="bm25")
@click.option("--backend", type=click.Choice(["sqlite", "chroma"]), default="sqlite")
@click.pass_obj
def find_passages(db, query, **kwargs):
    """Search offline and return ranked passages, source locations and metadata."""
    if kwargs["backend"] == "chroma" and kwargs["mode"] not in ("hybrid", "rerank"):
        raise click.UsageError("Chroma requires hybrid or rerank mode.")
    with opened(db) as conn:
        click.echo(json.dumps(search(conn, query, **kwargs), indent=2))
