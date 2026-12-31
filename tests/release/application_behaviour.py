"""Run the ten controlled builds through Chrome and a staged visual failure."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from automigrate.adapters.behaviour import BrowserPlan
from automigrate.upgrades import SKIP, fingerprint, run_stages

from .application_builds import APPS, ARCHIVE, URL, BuildUpgrade, build, prepare

FLOWS = {
    "01": ["button"],
    "03": [".next-btn", ".prev-btn"],
    "04": [".question button >> nth=0", ".question button >> nth=0"],
    "05": [".filter-btn >> nth=1", ".filter-btn >> nth=0"],
    "07": [".next", ".prev"],
    "08": [("input", "2"), ".lorem-form button"],
    "10": [(".grocery", "Apples"), ".submit-btn", ".clear-btn"],
    "11": [".nav-toggle", ".nav-toggle"],
    "12": [".sidebar-toggle", ".close-btn", ".btn", ".close-modal-btn"],
    "13": [".toggle-btn", ".close-btn"],
}


class Injected(BuildUpgrade):
    inject = True

    def validate(self, folder, script, env):
        super().validate(folder, script, env)
        if (
            script == "test"
            and self.inject
            and json.loads((folder / "package.json").read_bytes())["dependencies"]["react"]
            == "18.3.1"
        ):
            with (folder / "dist/index.css").open("a") as out:
                out.write(
                    "\nbody::before{content:'broken';position:fixed;inset:0;background:red;z-index:99999;pointer-events:none}"
                )


def exercise(adapter, root, output, target):
    try:
        run_stages(adapter, root, output, target)
    except ValueError as exc:
        if "Browser visual mismatch at step 0" not in str(exc):
            raise
    else:
        raise AssertionError("Injected visual regression accepted")
    history = json.loads((output / "upgrade.json").read_bytes())
    failure = json.loads((output / "failure.json").read_bytes())
    assert failure["stage"] == "browser" and failure["major"] == 18
    assert len(history) == 1 and history[0]["major"] == 16
    assert fingerprint(Path(history[0]["path"]), SKIP | adapter.excludes) == history[0]["digest"]
    adapter.inject = False
    rows = run_stages(adapter, root, output, target, resume=True)
    assert rows[:-1] == history and not (output / "failure.json").exists()
    assert rows[0]["browser"] == rows[1]["browser"]
    adapter.result = rows[0]["browser"]
    return rows


def verify(root):
    steps = [
        dict(action="click", selector=item)
        if isinstance(item, str)
        else dict(action="fill", selector=item[0], value=item[1])
        for item in FLOWS[root.name[:2]]
    ]
    adapter = Injected("react", target_major=18)
    adapter.browser_plan = BrowserPlan(
        ready=steps[0]["selector"], steps=steps, width=480, placeholder_assets=True
    )
    report = build(root, adapter, exercise, production=True)
    states = adapter.result["states"]
    if any(a == b for a, b in zip(states, states[1:])):
        raise ValueError(f"Interaction had no effect in {root.name}")
    return dict(
        app=root.name,
        source_sha256=report["source_sha256"],
        steps=steps,
        matched=adapter.result,
        rollback_to=16,
        resumed_to=18,
        original_unchanged=True,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    if args.archive:
        data = args.archive.read_bytes()
    else:
        with urlopen(URL, timeout=120) as response:
            data = response.read(20_000_000)
    with TemporaryDirectory() as temp:
        root = Path(temp)
        prepare(data, root)
        with ThreadPoolExecutor(3) as pool:
            jobs = {name: pool.submit(verify, root / name) for name in APPS}
            results = []
            for name, job in jobs.items():
                try:
                    results.append(job.result())
                except Exception as exc:
                    print(name, str(exc)[:400], flush=True)
            if len(results) != len(APPS):
                raise ValueError("Incomplete browser verification")
    Path(__file__).with_name("application-behaviour.json").write_text(
        json.dumps(
            dict(
                archive=ARCHIVE, width=480, production=True, placeholder_assets=True, apps=results
            ),
            indent=2,
        )
        + "\n",
        encoding="utf8",
    )


if __name__ == "__main__":
    main()
