"""Pinned, reproducible npm targets for the supported Angular release lines."""

from semantic_version import NpmSpec, Version

# Framework, CLI, TypeScript, Zone.js
TARGETS = {
    16: ("16.2.12", "16.2.16", "5.1.6", "0.13.3"),
    17: ("17.3.12", "17.3.17", "5.4.5", "0.14.10"),
    18: ("18.2.14", "18.2.21", "5.5.4", "0.14.10"),
    19: ("19.2.15", "19.2.19", "5.8.3", "0.15.1"),
    20: ("20.3.0", "20.3.0", "5.9.2", "0.15.1"),
}
CORE = {
    "@angular/" + n
    for n in (
        "core",
        "common",
        "compiler",
        "compiler-cli",
        "animations",
        "forms",
        "router",
        "localize",
        "platform-browser",
        "platform-browser-dynamic",
        "platform-server",
        "service-worker",
        "elements",
        "language-service",
        "upgrade",
    )
}
CLI = {
    "@angular/cli",
    "@angular-devkit/build-angular",
    "@angular/build",
    "@angular/ssr",
    "@angular-devkit/core",
    "@angular-devkit/schematics",
    "@schematics/angular",
}


def satisfies(value, constraint):
    try:
        return NpmSpec(constraint).match(Version(value))
    except (ValueError, TypeError):
        return False


def target_versions(pkg, major):
    core, cli, ts, zone = TARGETS[major]
    matrix = (
        dict.fromkeys(CORE, core)
        | dict.fromkeys(CLI, cli)
        | {"typescript": ts, "zone.js": zone, "rxjs": "7.8.2"}
    )
    return {
        name: matrix[name]
        for section in ("dependencies", "devDependencies")
        for name in pkg.get(section, {})
        if name in matrix
    }


def dependency_graph(pkg, lock):
    nodes = lock.get("packages", {})
    direct = pkg.get("dependencies", {}) | pkg.get("devDependencies", {})
    edges = []
    for path, entry in (nodes | {"": pkg}).items():
        deps = entry.get("dependencies", {}) if path else direct
        for kind, values in (("dependency", deps), ("peer", entry.get("peerDependencies", {}))):
            for name, spec in values.items():
                base = path
                while True:
                    key = (base + "/" if base else "") + "node_modules/" + name
                    if key in nodes or not base:
                        break
                    base = base.rpartition("/node_modules/")[0]
                version = nodes.get(key, {}).get("version")
                optional = entry.get("peerDependenciesMeta", {}).get(name, {}).get("optional")
                if not version and optional and kind == "peer":
                    continue
                edges.append(
                    dict(
                        source=path or ".",
                        target=key,
                        kind=kind,
                        required=spec,
                        version=version,
                        compatible=satisfies(version, spec) if version else None,
                    )
                )
    return edges
