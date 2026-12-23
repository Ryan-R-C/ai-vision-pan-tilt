"""
Tests for the firmware's PID controller (pid_controller.h)
==========================================================
pid_controller.h is plain C++ with no Arduino dependency, so it is compiled
here with the host C++ compiler, together with the harness in
test_pid_controller.cpp, and run against a simulated servo axis. The gains
and the speed limit are read from sketch.ino, so the values the firmware
ships with are the ones tested.

Skipped when no C++ compiler (g++ or c++) is installed.
"""

import math
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parent
SKETCH = (ROOT / "sketch.ino").read_text(encoding="utf-8")
FIRMWARE_WORKFLOW = ROOT / ".github" / "workflows" / "firmware.yml"

DT = 0.01  # s, must match the harness


def sketch_constant(name: str) -> float:
    """Value of `#define NAME x` in sketch.ino (as in test_validation.py)."""
    match = re.search(rf"^\s*#define\s+{name}\s+([-\d.]+)", SKETCH, re.M)
    assert match, f"{name} not found in sketch.ino"
    return float(match.group(1))


KP = sketch_constant("PID_KP")
KI = sketch_constant("PID_KI")
KD = sketch_constant("PID_KD")
MAX_SPEED = sketch_constant("PID_MAX_SPEED")


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    compiler = shutil.which("g++") or shutil.which("c++")
    if not compiler:
        pytest.skip("no C++ compiler (g++ or c++) found")
    exe = tmp_path_factory.mktemp("pid") / "test_pid_controller"
    build = subprocess.run(
        [compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-O1",
         "-I", str(ROOT), str(ROOT / "test_pid_controller.cpp"), "-o", str(exe)],
        capture_output=True, text=True,
    )
    assert build.returncode == 0, f"harness build failed:\n{build.stderr}"
    return exe


def run_case(exe, case, kp=KP, ki=KI, kd=KD, max_speed=MAX_SPEED):
    out = subprocess.run(
        [str(exe), case, str(kp), str(ki), str(kd), str(max_speed)],
        capture_output=True, text=True, check=True,
    ).stdout
    metrics = {}
    for line in out.splitlines():
        key, _, value = line.partition("=")
        metrics[key] = float(value)
    return metrics


# ---- Firmware wiring (no compiler needed) -----------------------------------

def test_sketch_enables_pid_and_includes_the_header():
    assert sketch_constant("USE_PID") == 1
    assert '#include "pid_controller.h"' in SKETCH
    assert 0 < sketch_constant("PID_MAX_DT") <= 0.5


def test_firmware_ci_copies_every_local_header():
    """arduino-cli builds a copy of the sketch folder; a header left out of
    the copy breaks the CI build (and the Wokwi project)."""
    workflow = FIRMWARE_WORKFLOW.read_text(encoding="utf-8")
    copy = re.search(r"^\s*cp (.+) build/sketch/\s*$", workflow, re.M)
    assert copy, "firmware.yml has no 'cp ... build/sketch/' step"
    copied = copy.group(1).split()
    # The `paths:` filters (push and pull_request), not comments, decide when
    # the firmware build runs.
    path_lists = [re.findall(r"'([^']+)'", m)
                  for m in re.findall(r"^\s*paths:\s*\[([^\]]*)\]", workflow, re.M)]
    assert len(path_lists) == 2, path_lists
    for header in re.findall(r'^\s*#include\s+"([^"]+)"', SKETCH, re.M):
        assert header in copied, f"{header} is not copied in firmware.yml"
        for paths in path_lists:
            assert header in paths, f"{header} missing from a firmware.yml paths list"


def test_pid_header_has_no_arduino_dependency():
    header = (ROOT / "pid_controller.h").read_text(encoding="utf-8")
    assert "#pragma once" in header
    code = re.sub(r"//.*", "", header)  # ignore comments
    for forbidden in ("Arduino.h", "<algorithm>", "constrain(", "min(", "max("):
        assert forbidden not in code, f"pid_controller.h must not use {forbidden}"


# ---- Closed-loop behavior ---------------------------------------------------

def test_step_response_settles_without_overshoot(harness):
    m = run_case(harness, "step")  # 90 -> 130 deg
    assert 0 < m["settle_step"] <= 300, m
    assert m["max_abs_u"] <= MAX_SPEED + 1e-6
    assert m["overshoot"] < 2.0


def test_output_saturates_at_the_speed_limit(harness):
    m = run_case(harness, "saturation")
    assert m["u_pos"] == m["out_max"] == MAX_SPEED
    assert m["u_neg"] == m["out_min"] == -MAX_SPEED


def test_anti_windup_while_the_plant_is_stuck(harness):
    m = run_case(harness, "windup")
    assert m["i_max"] <= MAX_SPEED
    # With a small error (5 deg, held 30 s) the integral grows only until the
    # output saturates.
    # (Conditional integration stops one integration step short of the limit.)
    assert m["i_max_small"] <= MAX_SPEED - KP * 5.0 + 1e-3
    assert m["u_small"] >= MAX_SPEED - KI * 5.0 * DT - 1e-3
    # Released and given a new setpoint, it recovers quickly.
    assert 0 < m["release_settle_step"] <= 150, m
    assert m["release_overshoot"] < 3.0


def test_no_derivative_kick_on_setpoint_step(harness):
    m = run_case(harness, "derivative_kick")
    assert m["u_kick_d_only"] == 0.0
    # y constant, so D = 0: the first output after the step is P + I.
    e = 2.0
    expected = KP * e + m["i_before"] + KI * e * DT
    expected = max(-MAX_SPEED, min(MAX_SPEED, expected))
    assert m["u_first"] == pytest.approx(expected, abs=1e-4)


def test_reset_clears_integral_and_derivative_history(harness):
    m = run_case(harness, "reset")
    assert m["integral_after_reset"] == 0.0
    assert m["last_after_reset"] == 0.0
    assert m["u_after_reset"] == 0.0


def test_invalid_dt_returns_previous_output_and_changes_nothing(harness):
    m = run_case(harness, "bad_dt")
    assert m["u_prev"] != 0.0
    for key in ("u_dt_zero", "u_dt_negative", "u_dt_nan"):
        assert m[key] == m["u_prev"], key
    assert math.isfinite(m["u_next"])
    assert m["u_next"] == m["u_ref"]


def test_ramp_tracking_lag_is_small(harness):
    m = run_case(harness, "ramp")  # 6.6 deg/s
    assert m["steady_lag"] < 0.5


def test_firmware_plant_reaches_a_servo_limit_without_windup(harness):
    """The firmware's own plant (pidServos: x += u*dt, clamped)."""
    m = run_case(harness, "firmware")
    assert 0 < m["limit_settle_step"] <= 300, m
    assert m["limit_max_x"] <= 160.0
    assert m["limit_max_abs_integral"] <= MAX_SPEED, m
    assert 0 < m["back_settle_step"] <= 300, m
    assert m["back_overshoot"] < 2.0, m


def test_pid_servos_integrates_and_clamps_like_the_harness():
    """The harness copies pidServos(); fail if the firmware drifts from it."""
    body = re.search(r"void pidServos\(float dt\) \{(.*?)\n\}", SKETCH, re.S).group(1)
    for axis, sp in (("Pan", "targetPan"), ("Tilt", "targetTilt")):
        cur = f"current{axis}"
        assert f"{cur} += pid{axis}.update({sp}, {cur}, dt) * dt;" in body
        assert f"{cur} = clamp({cur}, {axis.upper()}_MIN, {axis.upper()}_MAX);" in body
        assert f"servo{axis}.write({cur});" in body
