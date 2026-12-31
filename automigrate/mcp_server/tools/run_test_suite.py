"""
Test Suite Runner Tool.

Runs the project's test suite using the command provided by the active
FrameworkAdapter. Falls back gracefully if no test command can be determined.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from automigrate.agent.state import TestResult

TEST_COMMANDS = (
    ["npm", "test"],
    ["npm", "test", "--", "--watchAll=false"],
    ["npx", "ng", "test", "--watch=false"],
    ["pytest", "--tb=short"],
)


def run_test_suite(
    project_path: str,
    file_filter: str | None = None,
    framework: str = "angular",
    *,
    isolated: bool = False,
) -> TestResult:
    """Invoke the project's test suite.

    Asks the framework adapter which command to run. The adapter inspects
    the project to determine the right command (ng test, npm test, pytest, etc.).

    Args:
        project_path:  Absolute path to the project root directory.
        file_filter:   Optional file path to restrict tests to a specific file.
        framework:     Framework name used to load the adapter.
    """
    path = Path(project_path)
    if not path.exists():
        return TestResult(passed=False, total=0, failed=1, logs="Project path not found.")
    if isolated:
        from automigrate.isolation import run
        try:
            check = run(path, ("test",))
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            return TestResult(passed=False, total=0, failed=1, logs=str(exc))
        return TestResult(passed=check["passed"], total=1, failed=int(not check["passed"]),
                          logs=check["logs"])

    # ── Ask the adapter for the test command ──────────────────────────────────
    cmd = None
    try:
        from automigrate.adapters.registry import get_adapter
        adapter = get_adapter(framework)
        cmd = adapter.get_test_command(project_path)
    except Exception:
        pass  # Fall through to heuristic detection

    if cmd is None:
        # Heuristic: try common test runners
        cmd = _detect_test_command(path)

    if cmd is None:
        return TestResult(
            passed=False, skipped=True,
            total=0,
            failed=0,
            logs="[SKIPPED] Could not determine test command for this project.",
        )

    if cmd not in TEST_COMMANDS:
        return TestResult(passed=False, total=0, failed=1, logs="Unsupported adapter test command")
    # A template filename is not a test spec. Run the full project suite.
    import shutil
    cmd = [shutil.which(cmd[0]) or cmd[0], *cmd[1:]]
    try:
        result = subprocess.run(
            cmd, cwd=str(path), capture_output=True, text=True, timeout=120
        )
        passed = result.returncode == 0
        return TestResult(
            passed=passed,
            total=1,
            failed=0 if passed else 1,
            logs=(result.stdout + "\n" + result.stderr)[-8192:],
        )
    except subprocess.TimeoutExpired:
        return TestResult(passed=False, total=0, failed=1, logs="Test suite timed out after 120s.")
    except Exception as e:
        return TestResult(passed=False, total=0, failed=1, logs=f"Failed to execute tests: {e}")


def _detect_test_command(path: Path) -> list[str] | None:
    """Heuristic test command detection from project files."""
    if (path / "angular.json").exists():
        return ["npx", "ng", "test", "--watch=false"]
    if (path / "package.json").exists():
        import json
        try:
            data = json.loads((path / "package.json").read_text(encoding="utf-8"))
            if "test" in data.get("scripts", {}):
                return ["npm", "test", "--", "--watchAll=false"]
        except Exception:
            pass
    if (path / "pytest.ini").exists() or (path / "pyproject.toml").exists():
        return ["pytest", "--tb=short"]
    return None
