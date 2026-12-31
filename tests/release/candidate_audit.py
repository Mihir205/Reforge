"""Screen pinned archives without executing code or looking at migration outputs."""

import io
import json
import tarfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import PurePosixPath
from urllib.request import urlopen

from .validation import HERE, production_pins, validate_independent


def screen(pin, data):
    if sha256(data).hexdigest() != pin["sha256"]:
        raise ValueError(f"Archive checksum mismatch for {pin['repo']}")
    manifests = {}
    locks = set()
    with tarfile.open(fileobj=io.BytesIO(data), mode="r|gz") as archive:
        for item in archive:
            path = PurePosixPath(item.name)
            if not item.isfile() or "node_modules" in path.parts or len(path.parts) < 2:
                continue
            folder = PurePosixPath(*path.parts[1:-1]).as_posix()
            if path.name == "package-lock.json":
                locks.add(folder)
            if path.name != "package.json" or item.size > 1_000_000:
                continue
            try:
                pkg = json.loads(archive.extractfile(item).read())
            except ValueError:
                continue
            if not isinstance(pkg, dict) or pkg.get("workspaces"):
                continue
            dep = "@angular/core" if pin["framework"] == "angular" else pin["framework"]
            scripts = pkg.get("scripts")
            if not isinstance(scripts, dict) or not all(
                isinstance(scripts.get(k), str) and scripts[k].strip() for k in ("build", "test")
            ):
                continue
            for section in ("dependencies", "devDependencies"):
                deps = pkg.get(section)
                if isinstance(deps, dict) and isinstance(deps.get(dep), str):
                    manifests[folder] = deps[dep]
                    break
    return dict(
        **pin,
        build_test_roots=len(manifests),
        locked_roots={k: manifests[k] for k in sorted(locks.intersection(manifests))},
    )


def fetch(pin):
    url = f"https://codeload.github.com/{pin['repo']}/tar.gz/refs/tags/{pin['tag']}"
    with urlopen(url, timeout=120) as response:
        return screen(pin, response.read(80_000_000))


def main():
    pins = json.loads((HERE / "release-candidates.json").read_bytes())
    dev = [p for p in production_pins() if not p["held_out"]]
    validate_independent(dev, [dict(p, held_out=True) for p in pins])
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(fetch, pins))
    report = dict(
        screened=len(rows),
        with_locked_root=sum(bool(row["locked_roots"]) for row in rows),
        by_framework=Counter(row["framework"] for row in rows),
        projects=rows,
    )
    (HERE / "candidate-audit.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    print(report["screened"], report["with_locked_root"], report["by_framework"])


if __name__ == "__main__":
    main()
