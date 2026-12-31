"""Project dependency edges point from consumer to dependency."""

from collections import defaultdict
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import subprocess

import networkx as nx

from .index import CompilerParser, build_index, inventory

RESOLVER = Path(__file__).with_name("resolve.mjs")


def _resolve(root, files, configs, changed, compiler):
    if not changed:
        return {}
    data = {"root": str(root), "files": files, "configs": configs, "changed": sorted(changed)}
    result = subprocess.run(
        ["node", str(RESOLVER), str(compiler.root.resolve())],
        input=json.dumps(data), capture_output=True, encoding="utf-8",
        timeout=180 if len(files) < 50000 else 600,
    )
    if result.returncode:
        raise ValueError("TypeScript resolution failed: " + result.stderr[:500])
    return json.loads(result.stdout)


def _template_edges(index):
    selectors = defaultdict(list)
    edges, missing = [], []
    for file, facts in index.files.items():
        for component in facts.components:
            if component.get("selector"):
                selectors[component["selector"]].append((file, component["name"]))
    for file, facts in index.files.items():
        for component in facts.components:
            owner = component["name"]
            target = component.get("template_path")
            if target:
                edges.append(dict(source=file, target=target, owner=owner, kind="USES_TEMPLATE",
                                  line=component["line"], column=component["column"]))
                template = index.files[target].model_dump()
            elif "inline" in component:
                template = component["inline"]
                target = file
            else:
                if "templateUrl" in component:
                    missing.append(dict(source=file, reference=component["templateUrl"],
                                        reason="unresolved template", line=component["line"],
                                        column=component["column"]))
                continue

            def origin(item):
                line, column = item["line"], item["column"]
                if "inline" in component:
                    if line == 1:
                        column += template["column"]
                    line += template["line"] - 1
                return dict(source=target, owner=owner, line=line, column=column)

            for item in template["elements"]:
                matches = selectors.get(item["name"], [])
                if len(matches) == 1:
                    child, symbol = matches[0]
                    edges.append(dict(**origin(item), target=child, symbol=symbol,
                                      kind="RENDERS", inferred=True))
                elif matches or "-" in item["name"]:
                    missing.append(dict(**origin(item), reference=item["name"],
                                        reason="ambiguous selector" if matches else "unknown selector"))
            for item in template["uses"]:
                refs = [r for r in template["references"] if r["name"] == item["name"]]
                if len(refs) == 1:
                    definition = origin(refs[0])
                    edges.append(dict(**origin(item), target=target, symbol=item["name"],
                                      targetLine=definition["line"], targetColumn=definition["column"],
                                      kind="REFERENCES", inferred=True))
                else:
                    missing.append(dict(**origin(item), reference=item["name"],
                                        reason="unresolved template reference"))
    return edges, missing


def _units(graph):
    condensed = nx.condensation(graph)
    order = nx.lexicographical_topological_sort(
        condensed.reverse(copy=False), key=lambda key: min(condensed.nodes[key]["members"]))
    return [sorted(condensed.nodes[key]["members"]) for key in order]


def build_graph(root: Path, *, persist=True, stats=None):
    root = root.resolve()
    compiler = CompilerParser()
    index = build_index(root, persist=persist, parser=compiler)
    files = list(index.files)
    scripts = [file for file in files if not file.endswith(".html")]
    configs = {}
    digest = sha256(RESOLVER.read_bytes() + compiler.fingerprint())
    for path in inventory(root):
        if path.suffix == ".json" and ("config" in path.name or path.name in {
            "angular.json", "package.json", "package-lock.json"
        }):
            name = path.relative_to(root).as_posix()
            digest.update(name.encode() + path.read_bytes())
            if path.name in {"tsconfig.json", "jsconfig.json"}:
                configs[path.parent] = name
    config_paths = sorted(configs.values(), key=lambda name: -name.count("/"))
    digest.update(json.dumps(scripts).encode())
    fingerprint = digest.hexdigest()
    database = root / ".reforge/index.sqlite3" if persist else ":memory:"
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS resolutions(path TEXT PRIMARY KEY, digest TEXT, data TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS graph(fingerprint TEXT, snapshot TEXT)")
        previous = db.execute("SELECT fingerprint FROM graph").fetchone()
        prior = {name: (key, json.loads(data)) for name, key, data in db.execute("SELECT * FROM resolutions")}
        hashes = dict(db.execute("SELECT path, digest FROM files")) if persist else {}
        changed = set(scripts)
        if previous == (fingerprint,):
            changed = {name for name in scripts if name not in prior or prior[name][0] != hashes[name]}
            # A changed barrel can redirect symbols several imports away.
            old = nx.DiGraph()
            for _, result in prior.values():
                old.add_edges_from((e["source"], e["target"]) for e in result["edges"])
            pending = list(changed)
            while pending:
                name = pending.pop()
                if name in old:
                    for parent in old.predecessors(name):
                        if parent not in changed and parent in hashes:
                            changed.add(parent)
                            pending.append(parent)
        if stats is not None:
            stats.update(files=len(files), reused=index.reused, resolved=len(changed))
        fresh = _resolve(root, scripts, config_paths, changed, compiler)
        db.executemany("DELETE FROM resolutions WHERE path=?", [(p,) for p in prior.keys() - set(scripts)])
        edges, unresolved = _template_edges(index)
        for name in scripts:
            if not persist:
                result = fresh[name]
            elif name in fresh:
                result = fresh[name]
                db.execute("INSERT OR REPLACE INTO resolutions VALUES (?, ?, ?)",
                           (name, hashes[name], json.dumps(result)))
            else:
                result = prior[name][1]
            edges.extend(result["edges"])
            unresolved.extend(result["unresolved"])
        graph = nx.DiGraph()
        graph.add_nodes_from(files)
        for edge in edges:
            edge.setdefault("inferred", edge["kind"] in {"DECLARES", "INJECTS", "ROUTES_TO"})
            if edge["source"] != edge["target"] or (
                edge["kind"] in {"IMPORTS", "EXPORTS", "LAZY_IMPORT"} and "symbol" not in edge
            ):
                graph.add_edge(edge["source"], edge["target"])
        units = _units(graph)
        diagnostics = list(index.diagnostics)
        for file, facts in index.files.items():
            diagnostics.extend(f"{file}: {issue}" for issue in facts.diagnostics)
            for component in facts.components:
                diagnostics.extend(f"{file}: {issue}" for issue in
                                   component.get("inline", {}).get("diagnostics", []))
        snapshot = dict(files=files, edges=edges, unresolved=unresolved, diagnostics=diagnostics,
                        cycles=[u for u in units if len(u) > 1 or graph.has_edge(u[0], u[0])],
                        migration_units=units)
        db.execute("DELETE FROM graph")
        db.execute("INSERT INTO graph VALUES (?, ?)", (fingerprint, json.dumps(snapshot)))
    return snapshot


def dependencies(snapshot, file=None, symbol=None, reverse=False):
    key = "target" if reverse else "source"
    field = "symbol" if reverse else "owner"
    return [edge for edge in snapshot["edges"] if (not file or edge[key] == file)
            and (not symbol or edge.get(field) == symbol)]


def impact(snapshot, file):
    graph = nx.DiGraph()
    graph.add_nodes_from(snapshot["files"])
    graph.add_edges_from((e["source"], e["target"]) for e in snapshot["edges"])
    affected = nx.ancestors(graph, file) | {file}
    return {"file": file, "affected": sorted(affected),
            "migration_units": [u for u in snapshot["migration_units"] if u[0] in affected]}


def export_graph(snapshot, fmt):
    if fmt == "json":
        return json.dumps(snapshot, indent=2)
    ids = {file: f"n{i}" for i, file in enumerate(snapshot["files"])}
    if fmt == "mermaid":
        lines = ["flowchart LR"]
        for file, node in ids.items():
            label = "".join(c if c.isalnum() or c in " ./_-" else f"#{ord(c)};" for c in file)
            lines.append(f'  {node}["{label}"]')
        for e in snapshot["edges"]:
            lines.append(f'  {ids[e["source"]]} -->|{e["kind"]}| {ids[e["target"]]}')
        return "\n".join(lines)
    graph = nx.MultiDiGraph()
    for file, node in ids.items():
        graph.add_node(node, path=file)
    for edge in snapshot["edges"]:
        attrs = {k: v for k, v in edge.items() if k not in {"source", "target"}}
        graph.add_edge(ids[edge["source"]], ids[edge["target"]], **attrs)
    return "\n".join(nx.generate_graphml(graph))
