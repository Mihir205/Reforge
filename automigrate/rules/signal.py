"""Infer a bounded two-file signal input rule from verified Angular migrations."""

import json
import subprocess
from collections import Counter
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from automigrate.adapters.angular.standalone import command, sources
from automigrate.analysis.graph import impact
from automigrate.analysis.index import CompilerParser
from automigrate.mcp_server.tools.secrets_scan import run_secrets_scan

from .schema import Evidence, Example, SignalCandidate, SignalPair

GUIDE = "https://angular.dev/reference/migrations/signal-inputs"
GUIDANCE = "Convert an input field into a signal input and invoke it at each template read."
SCHEMATIC = "@angular/core:signal-input-migration"


def analyze(rows):
    result = subprocess.run(
        ["node", str(Path(__file__).with_suffix(".mjs")), str(CompilerParser().root.resolve())],
        input=json.dumps(rows),
        capture_output=True,
        encoding="utf-8",
        timeout=60,
    )
    if result.returncode:
        raise ValueError("Signal comparison failed: " + result.stderr[:400])
    return json.loads(result.stdout)


def row(pair):
    return dict(
        template=pair.template,
        script=pair.typescript.before,
        html=pair.html.before,
        target=dict(script=pair.typescript.after, html=pair.html.after),
    )


def infer(examples):
    facts = analyze([row(pair) for pair in examples])
    if not all(facts) or len({f["name"] for f in facts}) < 2:
        raise ValueError(
            "Expected two distinct input names with matching TypeScript and template edits"
        )
    hosts = {f["host"] for f in facts}
    return "*" if len(hosts) > 1 else hosts.pop()


def evidence(origin, text):
    return Evidence(origin=origin, line=1, digest=sha256(text.encode()).hexdigest())


def learn(rule_id, before, after, *, generated=False):
    def files(root):
        return {
            p.relative_to(root)
            for p in root.rglob("*")
            if p.suffix in {".ts", ".html"} and p.is_file()
        }

    paths = files(before)
    scripts = sorted(p for p in paths if p.suffix == ".ts")
    if (
        paths != files(after)
        or paths != set(scripts) | {p.with_suffix(".html") for p in scripts}
        or len(scripts) < 2
    ):
        raise ValueError("Supply at least two matching .ts and .html pairs with identical stems")
    refs = [evidence(GUIDE, GUIDANCE)]
    examples = []
    for script in scripts:
        pairs = []
        for name in (script, script.with_suffix(".html")):
            values = []
            for side, root in (("before", before), ("after", after)):
                text = (root / name).read_text(encoding="utf-8-sig")
                if not run_secrets_scan(str(name), text).passed:
                    raise ValueError(f"Secrets check blocked {name}")
                origin = (
                    f"{SCHEMATIC}@20.3.0/{side}/{name.as_posix()}"
                    if generated
                    else str((root / name).resolve())
                )
                refs.append(evidence(origin, text))
                values.append(text)
            pairs.append(Example(before=values[0], after=values[1]))
        examples.append(
            SignalPair(
                template=script.with_suffix(".html").name, typescript=pairs[0], html=pairs[1]
            )
        )
    return SignalCandidate(
        id=rule_id, version=1, examples=examples, evidence=refs, host=infer(examples)
    )


def sample(name, tag, stem):
    script = (
        "import {Component, Input} from '@angular/core';\n"
        f"@Component({{selector:'app-{stem}', templateUrl:'./{stem}.html'}})\n"
        f"export class Card {{ @Input() {name} = 'Apricot'; }}\n"
    )
    return dict(script=script, template=stem + ".html", html=f"<{tag}>{{{{ {name} }}}}</{tag}>\n")


def schematic(stage, cli):
    command(stage, ["node", str(cli), "generate", SCHEMATIC, "--path=src", "--interactive=false"])


def generate(rule_id, project):
    root = project.resolve()
    for name in ("core", "cli"):
        manifest = root / f"node_modules/@angular/{name}/package.json"
        if json.loads(manifest.read_text())["version"] != "20.3.0":
            raise ValueError("Signal generation requires Angular core and CLI 20.3.0")
    with TemporaryDirectory(dir=root) as temp:
        stage = Path(temp)
        before, after = stage / "examples", stage / "src"
        before.mkdir()
        after.mkdir()
        for name, tag in (("label", "p"), ("title", "span")):
            item = sample(name, tag, name)
            for folder in (before, after):
                (folder / (name + ".ts")).write_text(item["script"])
                (folder / item["template"]).write_text(item["html"])
        (stage / "package.json").write_text('{"private":true}')
        (stage / "tsconfig.json").write_text(
            json.dumps(
                {
                    "compilerOptions": {
                        "target": "ES2022",
                        "module": "esnext",
                        "moduleResolution": "bundler",
                        "experimentalDecorators": True,
                        "skipLibCheck": True,
                    },
                    "include": ["src/**/*.ts"],
                }
            )
        )
        (stage / "angular.json").write_text(
            json.dumps(
                {
                    "version": 1,
                    "projects": {
                        "demo": {
                            "root": "",
                            "sourceRoot": "src",
                            "projectType": "application",
                            "architect": {
                                "build": {
                                    "builder": "@angular/build:application",
                                    "options": {"tsConfig": "tsconfig.json"},
                                }
                            },
                        }
                    },
                }
            )
        )
        schematic(stage, root / "node_modules/@angular/cli/bin/ng.js")
        return learn(rule_id, before, after, generated=True)


def exercise(rule, checks):
    from .validation import compile_fixture

    host = "strong" if rule.host == "*" else rule.host
    held = sample("fruitName", host, "card")
    if any(
        pair.typescript.before.strip() == held["script"].strip()
        or pair.html.before.strip() == held["html"].strip()
        for pair in rule.examples
    ):
        raise ValueError("Held-out case overlaps training data")
    negatives = [
        dict(held, script=held["script"].replace("@Input()", "@Input('alias')")),
        dict(
            held,
            script=held["script"].replace(
                "Apricot';", "Apricot'; reset() { this.fruitName = ''; }"
            ),
        ),
        dict(held, html="<p>{{ other }}</p>"),
        dict(held, html="<p>{{ fruitName | uppercase }}</p>"),
        dict(held, template="other.html"),
    ]
    output, *bad = analyze([held, *negatives])
    if not output or any(bad) or output["html"] != held["html"].replace("fruitName", "fruitName()"):
        raise ValueError("Independent signal example or negative check failed")
    if analyze([dict(output, template=held["template"])])[0]:
        raise ValueError("Signal rule is not idempotent")
    compile_fixture(output["html"], signal_script=output["script"])
    return dict(
        checks, held_out=1, negatives=len(bad), idempotent=True, compiled=True, render_states=2
    )


def matches(root, graph, rule):
    edges = [e for e in graph["edges"] if e["kind"] == "USES_TEMPLATE"]
    owners = Counter(e["target"] for e in edges)
    items = []
    for edge in edges:
        script, html = edge["source"], edge["target"]
        if owners[html] != 1 or not script.startswith("src/") or not html.startswith("src/"):
            continue
        if (
            not script.endswith(".ts")
            or not html.endswith(".html")
            or Path(script).parent != Path(html).parent
        ):
            continue
        items.append(
            (
                script,
                html,
                dict(
                    template=Path(html).name,
                    script=(root / script).read_text(encoding="utf-8-sig"),
                    html=(root / html).read_text(encoding="utf-8-sig"),
                ),
            )
        )
    facts = analyze([item[2] for item in items]) if items else []
    return [
        (s, h, item)
        for (s, h, item), fact in zip(items, facts, strict=True)
        if fact and rule.host in ("*", fact["host"])
    ]


def convert(stage, cli, npm, graph, before, report, rule):
    pairs = matches(stage, graph, rule)
    if not pairs:
        return {}
    schematic(stage, cli)
    report["modes"].append(SCHEMATIC)
    after = sources(stage)
    allowed = {path for script, html, _ in pairs for path in (script, html)}
    changed = {name for name in after if after[name] != before.get(name)}
    if after.keys() != before.keys() or changed != allowed:
        raise ValueError("Schematic edits differ from approved file pairs. Review required")
    rows = [
        dict(
            item,
            target=dict(
                script=after[s].decode("utf-8-sig").replace("\r\n", "\n"),
                html=after[h].decode("utf-8-sig").replace("\r\n", "\n"),
            ),
        )
        for s, h, item in pairs
    ]
    if not all(analyze(rows)):
        raise ValueError("Schematic output differs from approved signal edit")
    for name in changed:
        if not run_secrets_scan(name, after[name].decode()).passed:
            raise ValueError(f"Secrets check blocked {name}")
    report["impacts"] = {k: impact(graph, k)["affected"] for k in sorted(changed)}
    order = [name for unit in graph["migration_units"] for name in unit if name in changed]
    if set(order) != changed:
        raise ValueError("Dependency graph omitted a changed file")
    command(stage, [npm, "run", "build"])
    if sources(stage) != after:
        raise ValueError("Build changed staged sources")
    command(stage, [npm, "test"])
    if sources(stage) != after:
        raise ValueError("Validation changed staged sources")
    report["checks"] = {"build": "passed", "test": "passed", "verified_pairs": len(pairs)}
    return {name: after[name] for name in order}
