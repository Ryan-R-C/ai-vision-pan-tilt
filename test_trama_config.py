"""Checks on `.trama/config.toml` and `tools/check.py`.

Trama's end-of-turn hook runs `[app] check_command` without a shell, so the
command must be a single program with its arguments. `code_paths` must cover
every file of the app, the firmware headers included.
"""

import fnmatch
import importlib.util
import re
import shlex
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent
SHELL_OPERATORS = ("&&", "||", ";", "|", ">", "<", "&", "`", "$(")


def load_config():
    tomllib = pytest.importorskip("tomllib")  # Python 3.11+; CI also runs 3.12
    return tomllib.loads((ROOT / ".trama" / "config.toml").read_text(encoding="utf-8"))


def load_check_module():
    spec = importlib.util.spec_from_file_location("trama_check", ROOT / "tools" / "check.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_check_command_runs_without_a_shell():
    command = load_config()["app"]["check_command"]
    tokens = shlex.split(command)
    bad = [t for t in tokens if any(op in t for op in SHELL_OPERATORS)]
    assert not bad, f"check_command needs a shell for {bad}; put the steps in tools/check.py"
    assert tokens[:2] == ["python", "tools/check.py"], tokens


def test_code_paths_cover_the_app_files():
    globs = load_config()["app"]["code_paths"]
    sketch = (ROOT / "sketch.ino").read_text(encoding="utf-8")
    headers = re.findall(r'^\s*#include\s+"([^"]+)"', sketch, re.M)
    assert {"pid_controller.h", "target_loss.h", "calibration.h"} <= set(headers)
    app_files = ["vision_bridge.py", "dashboard/index.html", "sketch.ino", "diagram.json",
                 "libraries.txt", "tools/check.py", *headers]
    uncovered = [f for f in app_files if not any(fnmatch.fnmatch(f, g) for g in globs)]
    assert not uncovered, f"files outside [app] code_paths: {uncovered}"


def test_every_code_path_matches_a_file():
    tracked = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True)
    if tracked.returncode != 0:
        pytest.skip("not a git checkout")
    files = tracked.stdout.splitlines()
    for glob in load_config()["app"]["code_paths"]:
        assert any(fnmatch.fnmatch(f, glob) for f in files), f"code_paths glob matches nothing: {glob}"


def test_check_script_stops_at_the_first_failing_step(monkeypatch):
    check = load_check_module()
    calls = []

    def fake_run(command, cwd):
        calls.append(command)
        return subprocess.CompletedProcess(command, 1 if len(calls) == 1 else 0)

    monkeypatch.setattr(check.subprocess, "run", fake_run)
    assert check.main([]) == 1
    assert len(calls) == 1 and "check" in calls[0], "pytest must not run after ruff fails"


def test_check_script_runs_ruff_then_pytest_with_extra_args(monkeypatch):
    check = load_check_module()
    calls = []
    monkeypatch.setattr(check.subprocess, "run",
                        lambda command, cwd: calls.append((command, cwd)) or
                        subprocess.CompletedProcess(command, 0))
    assert check.main(["-k", "aim"]) == 0
    (ruff, ruff_cwd), (pytest_cmd, _) = calls
    assert ruff[-len(check.RUFF_ARGS):] == check.RUFF_ARGS
    assert pytest_cmd[-4:] == ["-m", "pytest", "-k", "aim"]
    assert ruff_cwd == ROOT
