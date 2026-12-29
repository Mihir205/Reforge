import json

import pytest
from click.testing import CliRunner

from automigrate.cli import main
from automigrate.rules import discovery


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "app"
    for name in ("react", "react-dom"):
        directory = root / "node_modules" / name
        directory.mkdir(parents=True)
        (directory / "package.json").write_text(json.dumps(dict(name=name, version="18.3.1")))
    (root / "sample.d.ts").write_text(
        "import {act as local} from 'react-dom/test-utils'; export type X=typeof local;"
    )
    (root / "unsafe.d.ts").write_text("import {act} from 'react-dom/test-utils'; export {act};")
    return root


def test_discover_and_reuse(project, tmp_path, monkeypatch):
    prompts = []

    def model(name, prompt, *args, **kwargs):
        prompts.append(prompt)
        return discovery.EXPECTED.model_dump_json()

    monkeypatch.setattr(discovery.assisted, "request", model)
    path = tmp_path / "candidate.json"
    cli = CliRunner()
    args = ["rules", "discover-imports", "--framework", "react", "--project", str(project)]
    original = (project / "sample.d.ts").read_bytes()
    result = cli.invoke(main, [*args, "--model", "fake", "--save", str(path)])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert set(data["previews"]) == {"sample.d.ts"}
    assert list(data["review"]) == ["unsafe.d.ts"]
    assert "react.dev" in prompts[0] and "sample.d.ts" not in prompts[0]
    assert data["candidate"]["status"] == "inactive"
    replay = cli.invoke(main, [*args, "--candidate", str(path)])
    assert json.loads(replay.output) == data and len(prompts) == 1
    assert (project / "sample.d.ts").read_bytes() == original
    saved = json.loads(path.read_bytes())
    saved["rule"]["guard"] = "unrestricted"
    path.write_text(json.dumps(saved))
    assert not discovery.discover("react", project, candidate=path)["previews"]


def test_refusal(project, monkeypatch):
    monkeypatch.setattr(discovery.assisted, "request", lambda *a, **kw: "{}")
    result = discovery.discover("react", project, model="fake")
    assert "candidate" not in result and len(result["review"]) == 2
    (project / "sample.d.ts").unlink()
    monkeypatch.setattr(discovery.assisted, "request", lambda *a, **kw: pytest.fail("unsafe input"))
    assert not discovery.discover("react", project, model="fake")["previews"]
