"""Compare separate Python/Node processes against one generated TypeScript project."""

import json
import platform
import subprocess
import sys
import time
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import psutil

COUNT = 10_000


def measure(root):
    from automigrate.analysis.graph import build_graph

    stats = {}
    start = time.perf_counter()
    graph = build_graph(root, stats=stats)
    stats.update(
        seconds=round(time.perf_counter() - start, 3),
        edges=len(graph["edges"]),
        unresolved=len(graph["unresolved"]),
        digest=sha256(json.dumps(graph, sort_keys=True).encode()).hexdigest(),
    )
    print(json.dumps(stats))


def sample(root):
    with subprocess.Popen(
        [sys.executable, "-m", "tests.release.scale_check", str(root)], stdout=subprocess.PIPE
    ) as proc:
        worker = psutil.Process(proc.pid)
        peak = 0
        while proc.poll() is None:
            try:
                processes = [worker, *worker.children(recursive=True)]
                total = 0
                for child in processes:
                    try:
                        total += child.memory_info().rss
                    except psutil.NoSuchProcess:
                        pass
                peak = max(peak, total)
            except psutil.NoSuchProcess:
                break
            time.sleep(0.05)
        out, _ = proc.communicate()
        if proc.returncode:
            raise RuntimeError("Analysis worker failed")
    return dict(json.loads(out), peak_rss_mib=round(peak / 2**20, 1))


def main():
    with TemporaryDirectory() as temp:
        root = Path(temp)
        (root / "package.json").write_text('{"name":"reforge-scale","private":true}')
        for i in range(COUNT):
            path = root / f"m{i // 100:03d}" / f"file{i}.ts"
            path.parent.mkdir(exist_ok=True)
            source = (
                "export const value = 1;\n"
                if not i % 100
                else (
                    f"import {{value as input}} from './file{i - 1}';\n"
                    "export const value = input+1;\n"
                )
            )
            path.write_bytes(source.encode())
        runs = {}
        for label in ("cold", "repeat", "one_change"):
            if label == "one_change":
                (root / "m000/file0.ts").write_text("export const value = 2;\n")
            runs[label] = sample(root)
            print(label, runs[label], flush=True)
        if (
            any(r["files"] != COUNT or r["unresolved"] or not r["edges"] for r in runs.values())
            or runs["cold"]["digest"] != runs["repeat"]["digest"]
            or [r["reused"] for r in runs.values()] != [0, COUNT, COUNT - 1]
            or [r["resolved"] for r in runs.values()] != [COUNT, 0, 100]
        ):
            raise ValueError("Unexpected graph or cache behaviour")
    report = dict(
        platform=platform.system(),
        python=platform.python_version(),
        node=subprocess.check_output(["node", "--version"], text=True).strip(),
        sample_interval_ms=50,
        runs=runs,
    )
    Path(__file__).with_name("scale-check.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf8"
    )


if __name__ == "__main__":
    if len(sys.argv) > 1:
        measure(Path(sys.argv[1]))
    else:
        main()
