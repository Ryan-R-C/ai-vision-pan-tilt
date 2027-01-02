#!/usr/bin/env python3
"""Run the project's check: ruff (errors only, as CI runs it), then pytest.

This is `[app] check_command` in `.trama/config.toml`. Trama's end-of-turn
hook runs that command without a shell, so a chain such as `ruff ... && pytest`
would pass `&&` and `pytest` to ruff as paths; one script keeps it a single
command. It works the same on Linux, macOS and Windows.

Usage: python tools/check.py   (run from any folder; it uses the repo root)
Extra arguments are passed to pytest, e.g. `python tools/check.py -k aim`.
"""

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

RUFF_ARGS = ["check", "--isolated", "--select", "E4,E7,E9,F", "."]


def ruff_command() -> list[str]:
    """The ruff executable on PATH, or ruff as a module of this interpreter."""
    ruff = shutil.which("ruff")
    return [ruff] if ruff else [sys.executable, "-m", "ruff"]


def main(pytest_args: list[str]) -> int:
    steps = [
        ("ruff", ruff_command() + RUFF_ARGS),
        ("pytest", [sys.executable, "-m", "pytest", *pytest_args]),
    ]
    for name, command in steps:
        print(f"==> {name}: {' '.join(command)}", flush=True)
        try:
            code = subprocess.run(command, cwd=ROOT).returncode
        except OSError as exc:
            print(f"check: could not run {name}: {exc}", file=sys.stderr)
            return 1
        if code != 0:
            print(f"check: {name} failed (exit {code})", file=sys.stderr)
            return code
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
