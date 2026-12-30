"""
Tests for the firmware's servo calibration sweep (calibration.h)
================================================================
calibration.h is plain C++ with no Arduino dependency, so it is compiled here
with the host C++ compiler, together with the harness in
test_calibration.cpp (and target_loss.h for stepToward()). The servo limits,
the centers, CAL_HOLD_MS and CAL_SPEED are read from sketch.ino, so the
values the firmware ships with are the ones tested.

The compiled tests are skipped when no C++ compiler (g++ or c++) is installed;
the wiring checks at the top run everywhere.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parent
SKETCH = (ROOT / "sketch.ino").read_text(encoding="utf-8")
HEADER = ROOT / "calibration.h"
README = (ROOT / "README.md").read_text(encoding="utf-8")
AGENTS = (ROOT / "AGENTS.md").read_text(encoding="utf-8")


def sketch_constant(name: str) -> float:
    """Value of `#define NAME x` in sketch.ino (as in test_pid_controller.py)."""
    match = re.search(rf"^\s*#define\s+{name}\s+([-\d.]+)", SKETCH, re.M)
    assert match, f"{name} not found in sketch.ino"
    return float(match.group(1))


PAN_MIN = sketch_constant("PAN_MIN")
PAN_MAX = sketch_constant("PAN_MAX")
PAN_CENTER = sketch_constant("PAN_CENTER")
TILT_MIN = sketch_constant("TILT_MIN")
TILT_MAX = sketch_constant("TILT_MAX")
TILT_CENTER = sketch_constant("TILT_CENTER")
CAL_HOLD_MS = sketch_constant("CAL_HOLD_MS")
CAL_SPEED = sketch_constant("CAL_SPEED")
POSE_COUNT = 7


def function_body(signature: str) -> str:
    match = re.search(rf"{re.escape(signature)} \{{(.*?)\n\}}", SKETCH, re.S)
    assert match, f"{signature} not found in sketch.ino"
    return match.group(1)


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    compiler = shutil.which("g++") or shutil.which("c++")
    if not compiler:
        pytest.skip("no C++ compiler (g++ or c++) found")
    exe = tmp_path_factory.mktemp("cal") / "test_calibration"
    build = subprocess.run(
        [compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-O1",
         "-I", str(ROOT), str(ROOT / "test_calibration.cpp"), "-o", str(exe)],
        capture_output=True, text=True,
    )
    assert build.returncode == 0, f"harness build failed:\n{build.stderr}"
    return exe


def run_case(exe, case):
    args = [PAN_MIN, PAN_MAX, PAN_CENTER, TILT_MIN, TILT_MAX, TILT_CENTER,
            int(CAL_HOLD_MS), CAL_SPEED]
    out = subprocess.run(
        [str(exe), case, *map(str, args)],
        capture_output=True, text=True, check=True,
    ).stdout
    metrics = {}
    for line in out.splitlines():
        key, _, value = line.partition("=")
        try:
            metrics[key] = float(value)
        except ValueError:
            metrics[key] = value  # pose names
    return metrics


# ---- Firmware wiring (no compiler needed) -----------------------------------

def test_sketch_includes_the_header_and_ships_with_the_sweep_off():
    assert '#include "calibration.h"' in SKETCH
    assert sketch_constant("CALIBRATION_MODE") == 0


def test_calibration_header_has_no_arduino_dependency():
    header = HEADER.read_text(encoding="utf-8")
    assert "#pragma once" in header
    code = re.sub(r"//.*", "", header)  # ignore comments
    for forbidden in ("Arduino.h", "<algorithm>", "constrain(", "min(", "max(", "millis("):
        assert forbidden not in code, f"calibration.h must not use {forbidden}"


def test_sweep_speed_is_within_what_the_pid_allows():
    assert 0 < CAL_SPEED <= sketch_constant("PID_MAX_SPEED")


def test_each_pose_is_held_after_the_longest_move():
    """The longest move (one end of an axis to the other) must leave at least
    a second at the pose before the next one starts."""
    max_range = max(PAN_MAX - PAN_MIN, TILT_MAX - TILT_MIN)
    assert CAL_HOLD_MS >= max_range / CAL_SPEED * 1000 + 1000


def test_loop_runs_the_sweep_before_any_tracking():
    body = function_body("void loop()")
    match = re.search(
        r"if \(CALIBRATION_MODE\) \{\s*calibrationStep\(dt\);\s*delay\(10\);\s*return;\s*\}",
        body)
    assert match, "loop() must run calibrationStep(dt) and return when CALIBRATION_MODE"
    assert match.start() < body.index("lossTracker.phase(")
    assert match.start() > body.index("if (dt > PID_MAX_DT)")
    # A plain if, not #if, so CI compiles both paths.
    assert "#if CALIBRATION_MODE" not in SKETCH


def test_calibration_step_ramps_with_cal_speed():
    body = function_body("void calibrationStep(float dt)")
    assert "currentPan = stepToward(currentPan, pose.pan, CAL_SPEED * dt);" in body
    assert "currentTilt = stepToward(currentTilt, pose.tilt, CAL_SPEED * dt);" in body
    assert "millis() - calStartMs" in body
    assert "servoPan.write(currentPan);" in body
    assert "servoTilt.write(currentTilt);" in body


def test_setup_skips_wifi_and_starts_the_sweep_clock():
    body = function_body("void setup()")
    assert "if (CALIBRATION_MODE)" in body
    assert body.index("if (CALIBRATION_MODE)") < body.index("connectWiFi();")
    # Wi-Fi only in the else branch, so calibration mode never connects.
    assert re.search(r"if \(CALIBRATION_MODE\) \{[^}]*\} else if \(!DEMO_MODE\) \{\s*connectWiFi\(\);",
                     body), "connectWiFi() must sit in the else branch of CALIBRATION_MODE"
    assert "calStartMs = millis();" in body


def test_every_local_header_is_in_the_wokwi_copy_lists():
    headers = re.findall(r'^#include "([^"]+)"', SKETCH, re.M)
    assert "calibration.h" in headers
    wokwi_readme = next(line for line in README.splitlines()
                        if "Copy `sketch.ino`" in line)
    wokwi_agents = next(line for line in AGENTS.splitlines()
                        if line.startswith("ESP32 simulation"))
    for header in headers:
        assert f"`{header}`" in wokwi_readme, f"{header} missing from the README Wokwi step"
        assert f"`{header}`" in wokwi_agents, f"{header} missing from AGENTS.md Wokwi step"


# ---- calibration.h ----------------------------------------------------------

def test_pose_sequence(harness):
    m = run_case(harness, "sequence")
    assert m["count"] == POSE_COUNT
    expected = [
        ("CENTER", PAN_CENTER, TILT_CENTER),
        ("PAN MIN", PAN_MIN, TILT_CENTER),
        ("PAN MAX", PAN_MAX, TILT_CENTER),
        ("CENTER", PAN_CENTER, TILT_CENTER),
        ("TILT MIN", PAN_CENTER, TILT_MIN),
        ("TILT MAX", PAN_CENTER, TILT_MAX),
        ("CENTER", PAN_CENTER, TILT_CENTER),
    ]
    for i, (name, pan, tilt) in enumerate(expected):
        assert (m[f"p{i}_name"], m[f"p{i}_pan"], m[f"p{i}_tilt"]) == (name, pan, tilt), i


def test_pose_index_from_elapsed_time(harness):
    # With the shipped CAL_HOLD_MS 8000: 0 -> 0, 7999 -> 0, 8000 -> 1,
    # 55999 -> 6, 56000 -> 0 (the sweep loops).
    m = run_case(harness, "index")
    assert m["t0"] == 0
    assert m["hold_minus_1"] == 0
    assert m["hold"] == 1
    assert m["last_slot_end"] == 6
    assert m["cycle"] == 0
    assert m["hold_zero"] == 0


def test_pose_index_survives_the_millis_wrap(harness):
    m = run_case(harness, "index")  # started at 0xFFFFF000, now 0x00001000
    assert m["wrap_elapsed"] == 8192
    assert m["wrap_index"] == (8192 // int(CAL_HOLD_MS)) % POSE_COUNT


def test_centers_are_clamped_into_the_limits(harness):
    m = run_case(harness, "clamp")  # centers 200 and -10
    assert m["all_inside"] == 1
    assert (m["high0_pan"], m["high0_tilt"]) == (PAN_MAX, TILT_MAX)
    assert (m["low0_pan"], m["low0_tilt"]) == (PAN_MIN, TILT_MIN)


def test_out_of_range_index_is_the_center(harness):
    m = run_case(harness, "out_of_range")
    for prefix in ("i7", "im1", "i100"):
        assert m[f"{prefix}_name"] == "CENTER"
        assert (m[f"{prefix}_pan"], m[f"{prefix}_tilt"]) == (PAN_CENTER, TILT_CENTER)


def test_ramped_sweep_reaches_every_pose_in_time(harness):
    m = run_case(harness, "ramp")  # two full cycles at dt = 10 ms
    assert m["slots"] == 2 * POSE_COUNT
    assert m["max_step"] <= CAL_SPEED * 0.01 + 1e-4, m
    assert PAN_MIN <= m["min_pan"] and m["max_pan"] <= PAN_MAX, m
    assert TILT_MIN <= m["min_tilt"] and m["max_tilt"] <= TILT_MAX, m
    assert m["worst_margin_ms"] >= 1000, m
