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


def test_api_guards_and_legacy_plan():
    old = BrowserPlan.model_validate(FLOW)
    assert json.loads(old.wire_json()) == {
        **FLOW,
        "width": 1000,
        "placeholder_assets": False,
        "steps": [dict(value=None) | s for s in FLOW["steps"]],
    }
    get = dict(method="GET", path="/api/items", response=[])
    for override in (
        {"method": "TRACE"},
        {"body": {}},
        {"path": "//remote"},
        {"path": "/api#x"},
        {"status": 302},
        {"status": 204},
        {"response": "x" * 65536},
    ):
        with pytest.raises(ValueError):
            BrowserPlan(**FLOW, api=[get | override])
    with pytest.raises(ValueError, match="Text assertions"):
        BrowserPlan(ready="body", steps=[dict(action="click", selector="a", expect_text="ok")])
    with pytest.raises(ValueError, match="API request count"):
        compare({"api_checks": 2}, {"api_checks": 1})


def test_api_recovery_report():
    path = Path(__file__).parent / "release/examples/react-api-report.json"
    report = json.loads(path.read_bytes())
    assert report["failure_stage"] == "browser" and report["injected_failure"] == 19
    assert report["resumed_from"] == report["rollback_to"] == 18
    assert report["input_unchanged"] and report["replay_browser_match"]
    assert report["browser"]["api_checks"] == 1
    states = report["browser"]["states"]
    assert len(states) == 4 and states[0] != states[1] and states[1] != states[-1]
    assert "Apples" not in json.dumps(report)


@pytest.mark.skipif(os.getenv("REFORGE_BROWSER_TESTS") != "1", reason="Requires Chrome")
def test_offline_api_sequence(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    html = dist / "index.html"
    html.write_text("""<button>Load</button><output>Idle</output><script>
      document.querySelector('button').onclick = async () => {
        const data = await fetch('/api/list?q=1').then(r => r.json());
        const saved = await fetch('/api/save', {method:'POST',
          headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
        document.querySelector('output').innerText = (await saved.json()).text;
      };
    </script>""")
    get = dict(method="GET", path="/api/list?q=1", response={"x": 1, "y": 2})
    post = dict(method="POST", path="/api/save", body={"y": 2, "x": 1}, response={"text": "Done"})
    steps = [
        dict(action="click", selector="button"),
        dict(action="wait", selector="output", expect_text="Done"),
    ]

    def run(api):
        return capture(tmp_path, BrowserPlan(ready="button", steps=steps, api=api))

    assert run([get, post])["api_checks"] == 2
    for expected, message in (
        ([post, get], "method or path mismatch"),
        ([get], "unexpected extra request"),
        ([get, post, get], "Missing API request 3"),
        ([get, post | {"body": {"x": 3}}], "body mismatch"),
    ):
        with pytest.raises(ValueError, match=message):
            run(expected)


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
