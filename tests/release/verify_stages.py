"""Shared end-to-end acceptance checks and portable release evidence."""

import json
import os
import subprocess
from hashlib import sha256
from pathlib import Path


def source_hashes(root):
    return {
        p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest()
        for p in root.rglob("*")
        if p.is_file()
    }


def verify_stages(
    framework,
    root,
    output,
    args,
    first,
    target,
    fail_at=None,
    *,
    direct=False,
    browser_failure=False,
):
    majors = [first, target] if direct else list(range(first, target + 1))
    original = source_hashes(root)
    history = output / "upgrade.json"
    failure = output / "failure.json"
    env = dict(os.environ)
    env.pop("REFORGE_FAIL_MAJOR", None)
    env.pop("REFORGE_FAIL_BROWSER", None)
    flag = "REFORGE_FAIL_BROWSER" if browser_failure else "REFORGE_FAIL_MAJOR"

    def run(*flags, fail=False):
        result = subprocess.run(
            [*args, *flags],
            timeout=1800,
            env=env | ({flag: str(fail_at)} if fail else {}),
            stderr=subprocess.PIPE if fail and browser_failure else None,
        )
        assert source_hashes(root) == original, "Input project changed"
        if not fail:
            result.check_returncode()
        else:
            assert result.returncode, "Injected test failure was ignored"
            if browser_failure:
                assert b"API request 1: body mismatch" in result.stderr, result.stderr

    run("--dry-run")
    assert not output.exists()
    if fail_at:
        run(fail=True)
        error = json.loads(failure.read_bytes())
        assert (error["major"], error["stage"]) == (
            fail_at,
            "browser" if browser_failure else "test",
        )
        prior = json.loads(history.read_bytes())
        assert [r["major"] for r in prior] == majors[: majors.index(fail_at)]
        run("--resume")
    else:
        prior = []
        run()
    rows = json.loads(history.read_bytes())
    assert rows[: len(prior)] == prior and not failure.exists()
    assert [r["major"] for r in rows] == majors
    assert all(r["migrations"] for r in rows[1:])
    snapshots = [(Path(r["path"]) / "snapshot.json").read_bytes() for r in rows]
    assert len(set(snapshots)) == 1, "Browser output changed"
    report = dict(
        framework=framework,
        sample=root.name,
        input_unchanged=True,
        stages=[
            dict(
                major=r["major"],
                seconds=r["seconds"],
                migrations=len(r["migrations"]),
                build="passed",
                test="passed",
            )
            for r in rows
        ],
        browser_sha256=sha256(snapshots[0]).hexdigest(),
        browser_match=True,
        injected_failure=fail_at,
        resumed_from=prior[-1]["major"] if prior else None,
        rollback_to=None,
    )
    if fail_at:
        run("--rollback-to", str(majors[-2]))
        assert json.loads(history.read_bytes()) == rows[:-1]
        run("--resume")
        replay = json.loads(history.read_bytes())
        assert replay[:-1] == rows[:-1] and replay[-1]["major"] == target
        assert replay[-1]["path"] != rows[-1]["path"]
        assert (Path(replay[-1]["path"]) / "snapshot.json").read_bytes() == snapshots[0]
        if browser_failure:
            assert rows[0]["browser"] == rows[-1]["browser"] == replay[-1]["browser"]
            report.update(browser=rows[0]["browser"], failure_stage="browser")
        assert not failure.exists()
        report.update(rollback_to=majors[-2], replay_browser_match=True)
    path = root.parent / (root.name + "-report.json")
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    return report
