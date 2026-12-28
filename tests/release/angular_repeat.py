"""Build, interact with and repeat the built-in Angular control-flow migration."""

import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from automigrate.adapters.angular.parser import analyze

from . import browser


def run(work):
    browser.fetch(work)
    browser.install(work, browser.MATRIX[-1:])
    version = browser.MATRIX[-1][0]
    results = {}
    for case in browser.CASES:
        root = browser.prepare(work, version, case)

        def render():
            browser.run(
                root,
                "node",
                "../node_modules/@angular/compiler-cli/bundles/src/bin/ngc.js",
                "-p",
                "tsconfig.json",
            )
            browser.run(root, "node", "check.cjs")
            return json.loads((root / "snapshot.json").read_text(encoding="utf8"))

        started = time.perf_counter()
        before = render()
        changed = []
        for file in sorted((root / "src").rglob("*.html")):
            source = file.read_text(encoding="utf8")
            output = analyze(source)["output"]
            if output != source:
                changed.append(file.relative_to(root).as_posix())
                file.write_bytes(output.encode())
        if not changed or render() != before:
            raise ValueError(f"Missing migration or changed browser behaviour in {case}")
        for file in (root / "src").rglob("*.html"):
            text = file.read_text(encoding="utf8")
            if analyze(text)["output"] != text:
                raise ValueError(f"Repeated edit in {file}")
        results[case] = dict(
            angular=version,
            changed=changed,
            chrome=before["chrome"],
            matching_browser_states=True,
            second_pass_changes=0,
            build_and_check_seconds=round(time.perf_counter() - started, 2),
        )
    return results


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        data = run(Path(folder))
    Path(__file__).with_name("angular-repeat.json").write_text(
        json.dumps(data, indent=2) + "\n", encoding="utf8"
    )
