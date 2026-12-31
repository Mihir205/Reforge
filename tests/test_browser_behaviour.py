import json
import os
from pathlib import Path

import pytest
from click.testing import CliRunner

from automigrate.adapters.behaviour import BrowserPlan, capture, compare
from automigrate.adapters.project_upgrade import ProjectUpgrade
from automigrate.cli import main
from automigrate.upgrades import checkpoint

FLOW = dict(
    ready="form",
    steps=[
        dict(action="fill", selector="input", value="hello"),
        dict(action="click", selector="a"),
        dict(action="wait", selector="#details"),
    ],
)


def test_application_evidence():
    folder = Path(__file__).parent / "release"
    builds = json.loads((folder / "application-builds.json").read_bytes())
    report = json.loads((folder / "application-behaviour.json").read_bytes())
    assert report["archive"] == builds["sha256"]
    assert report["production"] and report["placeholder_assets"]
    for app, run in zip(builds["apps"], report["apps"], strict=True):
        assert run["app"] == app["app"] and run["source_sha256"] == app["source_sha256"]
        assert run["original_unchanged"] and (run["rollback_to"], run["resumed_to"]) == (16, 18)
        states = run["matched"]["states"]
        assert len(states) == len(run["steps"]) + 1 > 1
        assert all(a != b for a, b in zip(states, states[1:]))
        assert all(len(state[k]) == 64 for state in states for k in ("page", "visual"))


def test_plan_guards(tmp_path):
    plan = BrowserPlan.model_validate(FLOW)
    for step in [
        dict(action="execute", selector="x"),
        dict(action="fill", selector="input"),
        dict(action="click", selector="a", value="extra"),
    ]:
        with pytest.raises(ValueError):
            BrowserPlan(ready="body", steps=[step])
    src = tmp_path / "app"
    src.mkdir()
    adapter = ProjectUpgrade("react")
    adapter.browser_plan = plan
    out = tmp_path / "out"
    checkpoint(src, out, 19, False, False, None, adapter)
    assert "hello" not in (out / "settings.json").read_text()
    adapter.browser_plan = BrowserPlan.model_validate(dict(FLOW, width=450))
    with pytest.raises(ValueError, match="settings changed"):
        checkpoint(src, out, 19, False, True, None, adapter)
    file = tmp_path / "invalid.json"
    file.write_text("{}")
    result = CliRunner().invoke(
        main,
        [
            "upgrade",
            str(src),
            "--framework",
            "react",
            "--target",
            "19",
            "--browser-check",
            str(file),
            "--dry-run",
        ],
    )
    assert result.exit_code and "BrowserPlan" in result.output


def test_state_mismatches():
    initial = dict(page="a", visual="b")
    baseline = dict(chrome="one", states=[initial])
    for key in initial:
        with pytest.raises(ValueError, match=key + " mismatch at step 0"):
            compare(baseline, dict(chrome="one", states=[dict(initial, **{key: "c"})]))
    with pytest.raises(ValueError, match="Chrome version"):
        compare(baseline, dict(baseline, chrome="two"))


@pytest.mark.skipif(os.getenv("REFORGE_BROWSER_TESTS") != "1", reason="Requires Chrome")
def test_navigation_and_errors(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    html = dist / "index.html"
    body = '<form><input></form><a href="#details">Go</a><div id="details">Details</div>'
    html.write_text(body)
    plan = BrowserPlan.model_validate(FLOW)
    baseline = capture(tmp_path, plan)
    assert len(set(s["page"] for s in baseline["states"])) == 3
    compare(baseline, capture(tmp_path, plan))
    html.write_text(body + "<script>throw Error('broken app')</script>")
    with pytest.raises(ValueError, match="broken app"):
        capture(tmp_path, plan)
