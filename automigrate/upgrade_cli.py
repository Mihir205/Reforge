import json
import subprocess
from pathlib import Path

import click

from automigrate.adapters.registry import upgrade_plugins
from automigrate.upgrades import run_stages


@click.command("upgrade")
@click.option(
    "--framework",
    type=click.Choice([*upgrade_plugins(), "preact"]),
    default="angular",
    show_default=True,
)
@click.argument("project", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--target", required=True, type=click.IntRange(1))
@click.option("--output", type=click.Path(path_type=Path))
@click.option("--node18", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--dry-run", is_flag=True)
@click.option(
    "--browser-check",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="Compare a JSON interaction plan in Chrome against dist/index.html.",
)
@click.option(
    "--entry",
    "entries",
    multiple=True,
    help="Project-relative React or Vue mount. Repeat for multiple entries.",
)
@click.option(
    "--project-wide", is_flag=True, help="Coordinate pinned React, Vue or Preact changes."
)
@click.option(
    "--control-flow",
    "transform",
    is_flag=True,
    help="Convert eligible templates on reaching Angular 20",
)
@click.option("--resume", is_flag=True)
@click.option("--rollback-to", "rollback", type=click.IntRange(1))
@click.option("--suggest", "model", help="Local Ollama model for failure guidance")
def upgrade(
    framework,
    project,
    target,
    output,
    node18,
    dry_run,
    transform,
    resume,
    rollback,
    model,
    project_wide,
    entries,
    browser_check,
):
    """Upgrade a trusted npm workspace in a separate output directory."""
    try:
        if sum((dry_run, resume, rollback is not None)) > 1:
            raise ValueError("Choose only one of dry-run, resume or rollback")
        if entries and not project_wide:
            raise ValueError("--entry requires --project-wide")
        if project_wide and framework not in ("react", "vue", "preact"):
            raise ValueError("Project-wide upgrades support React, Vue and Preact")
        if framework == "angular":
            if not 16 <= target <= 20:
                raise ValueError("Angular targets must be 16 through 20")
            adapter = upgrade_plugins()[framework](node18)
        else:
            if node18 or transform or model:
                raise ValueError("--node18, --control-flow and --suggest are Angular-only")
            if project_wide:
                from automigrate.adapters.project_upgrade import ProjectUpgrade

                adapter = ProjectUpgrade(framework, entries=entries, target_major=target)
            elif framework == "preact":
                raise ValueError("Preact requires --project-wide")
            else:
                adapter = upgrade_plugins()[framework]()
        if browser_check:
            from automigrate.adapters.behaviour import BrowserPlan

            adapter.browser_plan = BrowserPlan.model_validate_json(browser_check.read_bytes())
        if dry_run:
            result = adapter.plan(project, target)
            if browser_check:
                result["browser_steps"] = len(adapter.browser_plan.steps)
        else:
            result = run_stages(
                adapter,
                project,
                output or project.resolve().with_name(project.resolve().name + "-upgrade"),
                target,
                transform,
                resume,
                rollback,
                model,
            )
        click.echo(json.dumps(result, indent=2))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        raise click.ClickException(str(exc)) from exc
