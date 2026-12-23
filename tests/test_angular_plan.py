import json

import pytest
from click.testing import CliRunner

from automigrate.cli import main
from automigrate.adapters.angular import upgrade


def invoke(root, target=20):
    return CliRunner().invoke(main, ["angular-plan", str(root), "--target", str(target)])


def test_steps(tmp_path, monkeypatch):
    monkeypatch.setattr(upgrade.subprocess, "check_output", lambda *a, **kw: "v18.19.1")
    pkg = {"dependencies": {"@angular/core": "^16", "rxjs": "7.4.0"},
           "devDependencies": {"typescript": "5.1.6", "@angular/cli": "16.2.1"},
           "scripts": {"build": "ng build", "test": "ng test"}}
    (tmp_path / "package.json").write_text(json.dumps(pkg))
    (tmp_path / "package-lock.json").write_text(json.dumps({
        "packages": {"node_modules/@angular/core": {"version": "16.2.0"}}}))
    snapshot = {p: p.read_bytes() for p in tmp_path.iterdir()}
    result = invoke(tmp_path)
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    steps = data["steps"]
    assert [s["target"] for s in steps] == [17, 18, 19, 20]
    assert steps[0]["incompatible_with_snapshot"] == ["typescript"]
    assert steps[-1]["incompatible_with_snapshot"] == ["node", "typescript"]
    assert steps[-1]["command"] == "npx ng update @angular/cli@^20 @angular/core@^20"
    assert steps[-1]["verify"] == ["npm run build", "npm run test"]
    assert snapshot == {p: p.read_bytes() for p in tmp_path.iterdir()}
    path = tmp_path / "node_modules/@angular/core/package.json"
    path.parent.mkdir(parents=True)
    path.write_text('{"version":"20.0.1"}')
    data = json.loads(invoke(tmp_path).output)
    assert not data["steps"]
    assert any("differs from lock" in w for w in data["warnings"])
    assert any("CLI major" in w for w in data["warnings"])
    assert invoke(tmp_path, 19).exit_code != 0


@pytest.mark.parametrize("version", ["^16.0.0", "15.0.0", "20.9.0", "17.0.0-beta.1", None])
def test_unresolved_or_unsupported(tmp_path, version):
    (tmp_path / "package.json").write_text(json.dumps({"dependencies": {"@angular/core": version}}))
    assert invoke(tmp_path).exit_code != 0


def test_minor_boundaries():
    versions = {k: {"version": v} for k, v in
                dict(node="22.12.0", typescript="5.9.0", rxjs="6.5.3").items()}
    assert upgrade.mismatches(versions, upgrade.requirements(20, 1)) == ["typescript"]
    assert not upgrade.mismatches(versions, upgrade.requirements(20, 2))
