"""
Tests for the firmware's target loss and recovery logic (target_loss.h)
=======================================================================
target_loss.h is plain C++ with no Arduino dependency, so it is compiled here
with the host C++ compiler, together with the harness in
test_target_loss.cpp (and pid_controller.h for the closed-loop case). The
timings, the return speed, the demo loss cycle and the PID gains are read
from sketch.ino, so the values the firmware ships with are the ones tested.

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
HEADER = ROOT / "target_loss.h"

TRACKING, HOLDING, RETURNING = 0, 1, 2


def sketch_constant(name: str) -> float:
    """Value of `#define NAME x` in sketch.ino (as in test_pid_controller.py)."""
    match = re.search(rf"^\s*#define\s+{name}\s+([-\d.]+)", SKETCH, re.M)
    assert match, f"{name} not found in sketch.ino"
    return float(match.group(1))


LOST_AFTER_MS = sketch_constant("LOST_AFTER_MS")
LOST_HOLD_MS = sketch_constant("LOST_HOLD_MS")
RETURN_SPEED = sketch_constant("RETURN_SPEED")
DEMO_CYCLE_MS = sketch_constant("DEMO_CYCLE_MS")
DEMO_LOSS_MS = sketch_constant("DEMO_LOSS_MS")
PAN_MIN = sketch_constant("PAN_MIN")
PAN_MAX = sketch_constant("PAN_MAX")
PAN_CENTER = sketch_constant("PAN_CENTER")


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    compiler = shutil.which("g++") or shutil.which("c++")
    if not compiler:
        pytest.skip("no C++ compiler (g++ or c++) found")
    exe = tmp_path_factory.mktemp("loss") / "test_target_loss"
    build = subprocess.run(
        [compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-O1",
         "-I", str(ROOT), str(ROOT / "test_target_loss.cpp"), "-o", str(exe)],
        capture_output=True, text=True,
    )
    assert build.returncode == 0, f"harness build failed:\n{build.stderr}"
    return exe


def run_case(exe, case):
    args = [int(LOST_AFTER_MS), int(LOST_HOLD_MS), RETURN_SPEED,
            sketch_constant("PID_KP"), sketch_constant("PID_KI"),
            sketch_constant("PID_KD"), sketch_constant("PID_MAX_SPEED"),
            PAN_MIN, PAN_MAX, PAN_CENTER]
    out = subprocess.run(
        [str(exe), case, *map(str, args)],
        capture_output=True, text=True, check=True,
    ).stdout
    metrics = {}
    for line in out.splitlines():
        key, _, value = line.partition("=")
        metrics[key] = float(value)
    return metrics


# ---- Firmware wiring (no compiler needed) -----------------------------------

def test_sketch_includes_the_header_and_resets_the_tracker():
    assert '#include "target_loss.h"' in SKETCH
    assert "lossTracker.reset();" in SKETCH
    assert sketch_constant("DEMO_SIMULATE_LOSS") in (0, 1)


def test_target_loss_header_has_no_arduino_dependency():
    header = HEADER.read_text(encoding="utf-8")
    assert "#pragma once" in header
    code = re.sub(r"//.*", "", header)  # ignore comments
    for forbidden in ("Arduino.h", "<algorithm>", "constrain(", "min(", "max(", "millis("):
        assert forbidden not in code, f"target_loss.h must not use {forbidden}"


def test_demo_loss_is_long_enough_to_show_every_phase():
    """The demo gap must leave room for the hold and the full return to center
    (from the farthest pan angle) before the target comes back."""
    assert 0 < DEMO_LOSS_MS < DEMO_CYCLE_MS
    full_return_ms = max(PAN_MAX - PAN_CENTER, PAN_CENTER - PAN_MIN) / RETURN_SPEED * 1000
    assert DEMO_LOSS_MS > LOST_AFTER_MS + LOST_HOLD_MS + full_return_ms


def test_loop_no_longer_hardcodes_the_loss_timeout():
    body = re.search(r"void loop\(\) \{(.*?)\n\}", SKETCH, re.S).group(1)
    assert "> 2000" not in body
    assert "lossTracker.phase(" in body
    assert "TargetLossTracker::targetPresent(" in body
    assert "stepToward(" in body


def test_fetch_state_bounds_both_connect_and_read_by_http_timeout():
    """HTTPClient's setTimeout() bounds reads only; the TCP connect has its own
    timeout (5 s by default), which would freeze loop() while the bridge is
    unreachable."""
    body = re.search(r"bool fetchState\(\) \{(.*?)\n\}", SKETCH, re.S).group(1)
    assert "http.setConnectTimeout(HTTP_TIMEOUT);" in body
    assert "http.setTimeout(HTTP_TIMEOUT);" in body
    request = body.index("http.GET()")
    assert body.index("http.setConnectTimeout(HTTP_TIMEOUT);") < request
    assert body.index("http.setTimeout(HTTP_TIMEOUT);") < request


def test_loop_resets_each_pid_when_its_return_ramp_arrives():
    """The harness copies this; without the reset the integral built up on
    the ramp makes the servo undershoot the center and creep back."""
    body = re.search(r"void loop\(\) \{(.*?)\n\}", SKETCH, re.S).group(1)
    for axis, var in (("PAN", "pan"), ("TILT", "tilt")):
        name = axis.capitalize()
        assert (f"{var} = stepToward(target{name}, (float){axis}_CENTER, RETURN_SPEED * dt);"
                in body)
        assert (f"if ({var} == (float){axis}_CENTER && target{name} != (float){axis}_CENTER) "
                f"pid{name}.reset();") in body


def test_loop_forgets_the_old_sample_once_returning():
    body = re.search(r"void loop\(\) \{(.*?)\n\}", SKETCH, re.S).group(1)
    assert "if (phase == PHASE_RETURNING) lossTracker.reset();" in body


def test_explicit_present_false_keeps_the_last_target_fields():
    """A gone target must not overwrite label/confidence/position, or the
    OLED shows "unknown, conf 0.00" during the 2 s grace."""
    body = re.search(r"bool fetchState\(\) \{(.*?)\n\}", SKETCH, re.S).group(1)
    present_block = body.split("if (present) {", 1)
    assert len(present_block) == 2, "fetchState must only update fields when present"
    before, after = present_block
    assert "tracking.label =" not in before and "tracking.label =" in after
    assert "lossTracker.targetSeen(" in after


# ---- TargetLossTracker ------------------------------------------------------

def test_returning_before_any_sample(harness):
    m = run_case(harness, "never_seen")
    assert m["phase_boot"] == RETURNING
    assert m["phase_boot_later"] == RETURNING
    assert m["present_boot"] == 0
    assert m["phase_after_reset"] == RETURNING


def test_phase_boundaries(harness):
    # With the shipped values: seen at 1000 -> TRACKING at 3000, HOLDING at
    # 3001 and 6000, RETURNING at 6001.
    m = run_case(harness, "phases")
    assert m["last_seen"] == 1000
    assert m["phase_at_seen"] == TRACKING
    assert m["phase_lost_edge"] == TRACKING
    assert m["phase_hold_start"] == HOLDING
    assert m["phase_hold_end"] == HOLDING
    assert m["phase_return_start"] == RETURNING
    assert (m["present_tracking"], m["present_holding"], m["present_returning"]) == (1, 0, 0)


def test_a_sample_while_holding_or_returning_goes_back_to_tracking(harness):
    m = run_case(harness, "reacquire")
    assert m["before_hold_sample"] == HOLDING
    assert m["after_hold_sample"] == TRACKING
    assert m["before_return_sample"] == RETURNING
    assert m["after_return_sample"] == TRACKING


def test_survives_the_millis_wrap(harness):
    m = run_case(harness, "wrap")  # seen at 0xFFFFFF00, checked at 0x100
    assert m["phase_after_wrap"] == TRACKING


# ---- Helpers ----------------------------------------------------------------

def test_step_toward_never_overshoots(harness):
    m = run_case(harness, "step")
    assert m["down"] == 97.0
    assert m["down_last"] == 90.0
    assert m["up"] == 83.0
    assert m["up_last"] == 90.0
    assert m["zero_step"] == 100.0
    assert m["negative_step"] == 100.0
    assert m["at_goal"] == 90.0


def test_demo_target_visibility_cycle(harness):
    m = run_case(harness, "demo")  # cycle 20000 ms, loss 9000 ms
    assert m["t0"] == 1
    assert m["t10999"] == 1
    assert m["t11000"] == 0
    assert m["t19999"] == 0
    assert m["t20000"] == 1
    assert m["always_without_loss_or_cycle"] == 1


# ---- Closed loop with the PID -----------------------------------------------

def test_hold_then_return_to_center_then_reacquire(harness):
    m = run_case(harness, "closed_loop")
    assert abs(m["x_at_loss"] - 130.0) < 0.5, m
    assert m["max_hold_dev"] <= 0.5, m
    assert 0 <= m["reached_center_s"] <= (130.0 - PAN_CENTER) / RETURN_SPEED + 1.0, m
    assert m["max_return_speed"] <= RETURN_SPEED + 1.0, m
    assert abs(m["final_x"] - PAN_CENTER) < 0.5, m
    assert m["final_phase"] == RETURNING
    assert m["phase_changes"] == 3  # RETURNING -> TRACKING -> HOLDING -> RETURNING
    assert m["phase_after_new_sample"] == TRACKING
