"""Read-only import previews for pinned framework transitions."""

import difflib
import json
import subprocess
from pathlib import Path

from automigrate.analysis.index import CompilerParser, inventory
from automigrate.frameworks import PROFILES

MOVES = {
    "react": dict(
        source="18.3.1",
        target="19.2.4",
        host="react-dom/test-utils",
        dependency="react-dom",
        version="18.3.1",
        values=["act"],
        types=[],
    ),
    "vue": dict(
        source="2.6.14",
        target="3.5.22",
        host="@vue/composition-api",
        dependency="@vue/composition-api",
        version="1.7.2",
        types=["Ref"],
        values=[
            "ref",
            "computed",
            "isRef",
            "inject",
            "provide",
            "onBeforeUnmount",
            "onUnmounted",
            "onServerPrefetch",
            "watch",
            "reactive",
            "getCurrentInstance",
        ],
    ),
    "preact": dict(
        source="8.5.3",
        target="10.26.4",
        host="preact-compat",
        dependency="preact-compat",
        version="3.19.0",
        allow_default=True,
        types=[],
        values=["Component", "createElement", "isValidElement", "unmountComponentAtNode"],
    ),
}


def inspect_files(framework, files, *, declaration_rule=False, named_symbols=()):
    profile = dict(MOVES[framework], destination=PROFILES[framework].destination)
    if named_symbols:
        profile["namedSymbols"] = sorted(named_symbols)
        profile["values"] = sorted(set(profile["values"]).union(named_symbols))
    profile["declarationRule"] = declaration_rule and framework == "react"
    result = subprocess.run(
        ["node", Path(__file__).with_suffix(".mjs"), CompilerParser().root.resolve()],
        input=json.dumps(dict(profile=profile, files=files)),
        capture_output=True,
        encoding="utf8",
        timeout=90,
    )
    if result.returncode:
        raise ValueError("Import planning failed: " + result.stderr[:500])
    return json.loads(result.stdout)


def preview(framework, project):
    move = MOVES[framework]
    for name, version in [
        (PROFILES[framework].package, move["source"]),
        (move["dependency"], move["version"]),
    ]:
        path = project / "node_modules" / name / "package.json"
        manifest = json.loads(path.read_text(encoding="utf-8-sig"))
        if manifest.get("name") != name or manifest.get("version") != version:
            raise ValueError(f"Expected installed {name}@{version}")
    changes, review, sources = {}, {}, {}

    def flush():
        for name, row in inspect_files(framework, sources).items():
            if "reason" in row:
                review[name] = row["reason"]
            elif "output" in row:
                output = row.pop("output")
                changes[name] = dict(
                    row,
                    diff="".join(
                        difflib.unified_diff(
                            sources[name].splitlines(True),
                            output.splitlines(True),
                            fromfile=name,
                            tofile=name,
                        )
                    ),
                )
        sources.clear()

    for path in inventory(project):
        if path.suffix not in {".ts", ".tsx", ".js", ".jsx", ".mts", ".cts", ".cjs", ".mjs"}:
            continue
        name = path.relative_to(project).as_posix()
        try:
            source = path.read_bytes().decode("utf-8-sig")
        except UnicodeError:
            review[name] = "non-UTF-8 source"
            continue
        if move["host"] in source:
            sources[name] = source
        if len(sources) >= 40:
            flush()
    if sources:
        flush()
    return dict(
        framework=framework,
        source=move["source"],
        target=move["target"],
        changes=changes,
        review=review,
    )
