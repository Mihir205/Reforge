"""Exercise local discovery against an unseen, archive-verified declaration."""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from automigrate.rules.discovery import discover
from automigrate.rules.import_plan import inspect_files

from .real_world import EXTRA
from .upstream_coverage import sources


def check_types(root, version, types, declaration):
    root.mkdir()
    (root / "package.json").write_text('{"private":true}')
    subprocess.run(
        [
            shutil.which("npm"),
            "install",
            "--ignore-scripts",
            "--no-audit",
            "--no-fund",
            "react@" + version,
            "react-dom@" + version,
            "@types/react@" + types,
            "@types/react-dom@" + types,
            "typescript@5.9.2",
        ],
        cwd=root,
        check=True,
        timeout=180,
    )
    (root / "probe.d.ts").write_text(declaration)
    (root / "consumer.ts").write_text("import {act} from './probe'; act(() => {});")
    subprocess.run(
        [
            "node",
            "node_modules/typescript/bin/tsc",
            "--strict",
            "--noEmit",
            "--lib",
            "es2020,dom",
            "consumer.ts",
        ],
        cwd=root,
        check=True,
        timeout=60,
    )
    (root / "probe.d.ts").unlink()
    (root / "consumer.ts").unlink()


def run(model):
    name = "types/index.d.ts"
    source = dict(sources("react", EXTRA))[name]
    with TemporaryDirectory() as temp:
        root = Path(temp) / "before"
        probe = "import {act as run} from 'react-dom/test-utils'; export const act: typeof run;"
        check_types(root, "18.3.1", "18.3.1", probe)
        (root / "types").mkdir()
        (root / name).write_bytes(source.encode())
        (root / "unsafe.d.ts").write_text("import {act} from 'react-dom/test-utils'; export {act};")
        result = discover("react", root, model=model)
        assert set(result["previews"]) == {name} and set(result["review"]) == {"unsafe.d.ts"}, (
            result
        )
        assert (root / name).read_bytes() == source.encode()
        edited = inspect_files("react", {"probe.d.ts": probe}, declaration_rule=True)
        check_types(Path(temp) / "after", "19.2.4", "19.2.0", edited["probe.d.ts"]["output"])
        result.update(
            model=model,
            repository=EXTRA[0],
            tag=EXTRA[1],
            isolated_type_checks=[
                "React 18.3.1 with types 18.3.1",
                "React 19.2.4 with types 19.2.0",
            ],
        )
        del result["previews"]
        result["recovered"] = [name]
        Path(__file__).with_name("discovery.json").write_text(
            json.dumps(result, indent=2) + "\n", encoding="utf8"
        )
        print("Recovered", name, "and refused unsafe export")


if __name__ == "__main__":
    run(sys.argv[1])
