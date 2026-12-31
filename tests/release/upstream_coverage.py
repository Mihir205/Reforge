"""Opt-in source-only checks. Never extract or execute upstream project code."""

import io
import json
import re
import tarfile
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from urllib.request import urlopen

from automigrate.adapters.registry import get_adapter
from automigrate.rules.imports import analyze
from automigrate.rules.learn import inspect_pairs

from .learning_benchmark import CASES, EXPECTED_MODULES, alias_rule, import_rules, plain_rule

PROJECTS = {
    "angular": (
        "ng-bootstrap/ng-bootstrap",
        "15.1.2",
        "aaf9834f02f7bf0115589d8ffd43bb29b16c277d9d7e7e7c6ccd90613e6dc257",
    ),
    "react": (
        "testing-library/react-hooks-testing-library",
        "v8.0.1",
        "81d4b71d13432b178c31102c5b811ebf86c77daf83fddd93ab31f805e942a4af",
    ),
    "vue": (
        "vuejs/apollo",
        "v4.0.0-alpha.4",
        "f79504f5cdf2e7c6c1880f5575debe1106603fb96372d4da1a08b91c5b05d1dc",
    ),
    "preact": (
        "preactjs/preact-compat",
        "3.19.0",
        "252e8a6c6f3db8299d1ee74419af536966c316db7438ee9f4c1e16787a3b848a",
    ),
}


def sources(framework, project=None, *, suffixes=None, cache=None):
    repo, tag, digest = project or PROJECTS[framework]
    ref = tag if re.fullmatch("[a-f0-9]{40}", tag) else f"refs/tags/{tag}"
    url = f"https://codeload.github.com/{repo}/tar.gz/{ref}"
    cached = cache / (repo.replace("/", "_") + ".tgz") if cache else None
    if cached and cached.is_file():
        with cached.open("rb") as handle:
            data = handle.read(80_000_000)
    else:
        with urlopen(url, timeout=120) as response:
            data = response.read(80_000_000)
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected archive for {repo}")
    if suffixes is None:
        suffixes = (".html",) if framework == "angular" else (".ts", ".tsx", ".js", ".jsx")
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member in archive:
            if member.isfile() and member.name.endswith(suffixes) and member.size < 300_000:
                yield (
                    member.name.split("/", 1)[1],
                    archive.extractfile(member).read().decode("utf-8-sig"),
                )


def select_files(framework, files):
    if framework == "angular":
        pattern = re.compile(r"\*ngIf\s*=")
    else:
        host = re.escape(CASES[framework][0])
        pattern = re.compile(r"""(?:\bfrom\s*|\brequire\s*\(\s*)['"]""" + host + r"""['"]""")
    return {name: s for name, s in files.items() if pattern.search(s)}


def evaluate(framework, files):
    start = perf_counter()
    selected = select_files(framework, files)
    if not selected:
        raise ValueError("No candidate files")
    inputs = list(selected.values())
    if framework == "angular":
        plain, alias = plain_rule(), alias_rule()
        transform = get_adapter("angular").apply_candidate

        def apply(samples):
            facts = inspect_pairs([dict(before=s, after="", allowAlias=True) for s in samples])
            return [
                transform(alias if f.get("alias") else plain, s) if f.get("eligible") else s
                for s, f in zip(samples, facts, strict=True)
            ]
    else:
        single, group = import_rules(framework)

        def apply(samples):
            outputs = analyze(rule=single, samples=samples)
            if None in outputs:
                raise ValueError(f"Parser failed on {framework}")
            return analyze(rule=group, samples=outputs)

    outputs = apply(inputs)
    if None in outputs or apply(outputs) != outputs:
        raise ValueError(f"Failed parse or repeat pass on {framework}")
    changed = []
    for name, output in zip(selected, outputs, strict=True):
        source = selected[name]
        if source == output:
            continue
        if framework != "angular" and output != source.replace(
            CASES[framework][0], EXPECTED_MODULES[framework]
        ):
            raise ValueError(f"Unexpected diff in {name}")
        changed.append(name)
    return dict(
        scanned=len(files),
        candidates=len(selected),
        changed=changed,
        unchanged=sorted(set(selected) - set(changed)),
        second_pass_changes=0,
        analysis_seconds=round(perf_counter() - start, 2),
    )


if __name__ == "__main__":
    results = {}
    for name, (repo, tag, digest) in PROJECTS.items():
        row = evaluate(name, dict(sources(name)))
        results[name] = dict(repository=repo, tag=tag, sha256=digest, **row)
        print(name, row["scanned"], row["candidates"], row["changed"], flush=True)
    Path(__file__).with_name("upstream-results.json").write_text(
        json.dumps(results, indent=2) + "\n", encoding="utf-8"
    )
