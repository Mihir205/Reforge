"""Resolve supported public package families together before npm validates the full tree."""

import json
import re
from urllib.request import urlopen

from semantic_version import Version

from .dependencies import satisfies


def registry(name):
    with urlopen("https://registry.npmjs.org/" + name.replace("/", "%2f"), timeout=30) as response:
        return json.load(response)["versions"]


def resolve(pkg, lock, major, targets, lookup=registry):
    groups = {}
    for name in pkg.get("dependencies", {}) | pkg.get("devDependencies", {}):
        if name in targets:
            continue
        if name in {"@angular/material", "@angular/cdk"} or re.fullmatch("@ngrx/[a-z0-9-]+", name):
            groups.setdefault(name.split("/")[0], []).append(name)
            continue
        info = lock.get("packages", {}).get("node_modules/" + name, {})
        for peer, spec in info.get("peerDependencies", {}).items():
            if peer in targets and not satisfies(targets[peer], spec):
                raise ValueError(f"Peer conflict: {name} needs {peer} {spec}. Review manually.")
        if info.get("deprecated"):
            raise ValueError(f"Deprecated dependency {name}. Review replacement before upgrading.")
    result = {}
    for names in groups.values():
        catalogs = [lookup(name) for name in names]
        common = set.intersection(*(set(c) for c in catalogs))
        for v in sorted(
            (v for v in common if re.fullmatch(rf"{major}\.\d+\.\d+", v)), key=Version, reverse=True
        ):
            candidates = dict.fromkeys(names, v)
            versions = targets | result | candidates
            if all(
                not c[v].get("deprecated")
                and all(
                    peer not in versions or satisfies(versions[peer], spec)
                    for peer, spec in c[v].get("peerDependencies", {}).items()
                )
                for c in catalogs
            ):
                result.update(candidates)
                break
        else:
            raise ValueError(f"No compatible maintained Angular {major} release for {names}")
    return result
