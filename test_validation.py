#!/usr/bin/env python3
"""
Validation tests for the pan/tilt math in the firmware (sketch.ino)
===================================================================
Runs without camera, serial port, network or the YOLO models.

The firmware maps a normalized target (cx, cy) to servo angles, clamps them
to the servo limits and moves the servos toward them with exponential
smoothing and a deadzone. These tests read the constants straight from
sketch.ino, so a change there (limits, field of view, smoothing) is checked
here too, and compare a Python mirror of the firmware's formulas against
hand-computed expectations.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

# Set when the file runs as a script, so the script test does not recurse.
_AS_SCRIPT = "VALIDATION_AS_SCRIPT"

SKETCH = (Path(__file__).parent / "sketch.ino").read_text(encoding="utf-8")


def sketch_constant(name: str) -> float:
    """Value of `#define NAME x` or `const float NAME = x;` in sketch.ino."""
    match = re.search(
        rf"^\s*(?:#define\s+{name}\s+|const\s+float\s+{name}\s*=\s*)([-\d.]+)",
        SKETCH,
        re.M,
    )
    assert match, f"{name} not found in sketch.ino"
    return float(match.group(1))


PAN_MIN = sketch_constant("PAN_MIN")
PAN_MAX = sketch_constant("PAN_MAX")
TILT_MIN = sketch_constant("TILT_MIN")
TILT_MAX = sketch_constant("TILT_MAX")
PAN_CENTER = sketch_constant("PAN_CENTER")
TILT_CENTER = sketch_constant("TILT_CENTER")
PAN_FOV = sketch_constant("PAN_FOV")
TILT_FOV = sketch_constant("TILT_FOV")
SMOOTHING_FACTOR = sketch_constant("SMOOTHING_FACTOR")
DEADZONE = sketch_constant("DEADZONE")


# ---- Python mirror of the firmware -----------------------------------------

def clamp(val, minv, maxv):
    return max(minv, min(maxv, val))


def calculate_servo_angles(cx, cy):
    """Mirror of calculateServoAngles() in sketch.ino."""
    pan = PAN_CENTER + (cx - 0.5) * PAN_FOV
    tilt = TILT_CENTER + (0.5 - cy) * TILT_FOV
    return clamp(pan, PAN_MIN, PAN_MAX), clamp(tilt, TILT_MIN, TILT_MAX)


def lerp(a, b, t):
    return a + (b - a) * t


def smooth_step(current, target):
    """Mirror of one axis of smoothServos() in sketch.ino."""
    if abs(target - current) > DEADZONE:
        return lerp(current, target, SMOOTHING_FACTOR)
    return current


# ---- Tests -----------------------------------------------------------------

def test_firmware_constants_are_consistent():
    assert PAN_MIN < PAN_CENTER < PAN_MAX
    assert TILT_MIN < TILT_CENTER < TILT_MAX
    assert 0.0 < SMOOTHING_FACTOR <= 1.0
    assert DEADZONE >= 0.0


def test_formulas_in_sketch_match_this_mirror():
    # If someone changes the firmware formula, the mirror above must follow.
    assert "pan = PAN_CENTER + (cx - 0.5) * PAN_FOV;" in SKETCH
    assert "tilt = TILT_CENTER + (0.5 - cy) * TILT_FOV;" in SKETCH
    assert "pan = clamp(pan, PAN_MIN, PAN_MAX);" in SKETCH
    assert "tilt = clamp(tilt, TILT_MIN, TILT_MAX);" in SKETCH
    assert "if (panDiff > DEADZONE)" in SKETCH
    # The firmware's interpolation helper may be named lerp or lerpFloat.
    assert re.search(r"currentPan = lerp\w*\(currentPan, targetPan, SMOOTHING_FACTOR\);", SKETCH)


@pytest.mark.parametrize(
    "cx, cy, exp_pan, exp_tilt",
    [
        (0.5, 0.5, PAN_CENTER, TILT_CENTER),                   # center
        (1.0, 0.5, PAN_CENTER + PAN_FOV / 2, TILT_CENTER),     # far right
        (0.0, 0.5, PAN_CENTER - PAN_FOV / 2, TILT_CENTER),     # far left
        (0.5, 0.0, PAN_CENTER, TILT_CENTER + TILT_FOV / 2),    # top center
        (0.5, 1.0, PAN_CENTER, TILT_CENTER - TILT_FOV / 2),    # bottom center
    ],
)
def test_coordinate_conversion(cx, cy, exp_pan, exp_tilt):
    pan, tilt = calculate_servo_angles(cx, cy)
    assert pan == pytest.approx(clamp(exp_pan, PAN_MIN, PAN_MAX))
    assert tilt == pytest.approx(clamp(exp_tilt, TILT_MIN, TILT_MAX))


def test_coordinate_conversion_with_current_firmware_values():
    # Hand-computed for PAN_FOV=110, TILT_FOV=80, centers at 90.
    if (PAN_FOV, TILT_FOV, PAN_CENTER, TILT_CENTER) != (110, 80, 90, 90):
        pytest.skip("firmware calibration changed; update the expected angles")
    assert calculate_servo_angles(1.0, 0.5) == pytest.approx((145.0, 90.0))
    assert calculate_servo_angles(0.0, 0.5) == pytest.approx((35.0, 90.0))
    assert calculate_servo_angles(0.5, 0.0) == pytest.approx((90.0, 130.0))
    assert calculate_servo_angles(0.5, 1.0) == pytest.approx((90.0, 50.0))


@pytest.mark.parametrize(
    "angle, minv, maxv, expected",
    [
        (-10, PAN_MIN, PAN_MAX, PAN_MIN),     # pan below min
        (180, PAN_MIN, PAN_MAX, PAN_MAX),     # pan above max
        (90, PAN_MIN, PAN_MAX, 90),           # pan inside range
        (0, TILT_MIN, TILT_MAX, TILT_MIN),    # tilt below min
        (180, TILT_MIN, TILT_MAX, TILT_MAX),  # tilt above max
    ],
)
def test_servo_limits(angle, minv, maxv, expected):
    assert clamp(angle, minv, maxv) == expected


@pytest.mark.parametrize("cx", [-1.0, -0.2, 0.0, 0.25, 0.5, 0.75, 1.0, 1.3, 5.0])
@pytest.mark.parametrize("cy", [-1.0, 0.0, 0.5, 1.0, 2.0])
def test_angles_never_leave_servo_limits(cx, cy):
    pan, tilt = calculate_servo_angles(cx, cy)
    assert PAN_MIN <= pan <= PAN_MAX
    assert TILT_MIN <= tilt <= TILT_MAX


def test_smoothing_converges_without_overshoot():
    current, target = 50.0, 90.0
    positions = [current]
    for _ in range(100):
        current = smooth_step(current, target)
        positions.append(current)

    # Not instant: the first step moves only SMOOTHING_FACTOR of the way.
    assert positions[1] == pytest.approx(50.0 + 40.0 * SMOOTHING_FACTOR)
    # Monotonic, never past the target.
    assert all(a <= b for a, b in zip(positions, positions[1:]))
    assert all(p <= target for p in positions)
    # Ends within the deadzone of the target.
    assert abs(target - positions[-1]) <= DEADZONE


def test_deadzone_ignores_small_moves():
    assert smooth_step(90.0, 90.0 + DEADZONE / 2) == 90.0
    assert smooth_step(90.0, 90.0 - DEADZONE / 2) == 90.0
    assert smooth_step(90.0, 90.0 + DEADZONE * 4) != 90.0


def test_documented_state_json_has_the_fields_the_firmware_reads():
    """The example /state response in docs/api.md parses and has its fields."""
    api_doc = (Path(__file__).parent / "docs" / "api.md").read_text(encoding="utf-8")
    example = re.search(r"## GET /state.*?```json\n(.*?)```", api_doc, re.S).group(1)
    # The doc elides keypoint arrays with "..."; drop those for parsing.
    example = re.sub(r",\s*\.\.\.", "", example).replace("[[...]]", "null")
    parsed = json.loads(example)

    for field in ["timestamp", "frame_width", "frame_height", "fps",
                  "detections", "primary_target"]:
        assert field in parsed
    for det in parsed["detections"] + [parsed["primary_target"]]:
        for field in ["present", "label", "kind", "confidence", "track_id", "cx", "cy"]:
            assert field in det
        assert 0.0 <= det["cx"] <= 1.0 and 0.0 <= det["cy"] <= 1.0


@pytest.mark.skipif(os.environ.get(_AS_SCRIPT) == "1",
                    reason="already running as a script")
def test_running_the_file_as_a_script_reports_success():
    """`python test_validation.py` is documented to print the line below."""
    out = subprocess.run([sys.executable, __file__], capture_output=True, text=True,
                         timeout=120, cwd=Path(__file__).parent)
    assert out.returncode == 0, out.stdout + out.stderr
    assert out.stdout.rstrip().endswith("All tests passed! ✓")


if __name__ == "__main__":
    # Runs this file's tests with pytest (they are parametrized, so pytest is
    # needed) and prints the line the docs promise when all of them pass.
    os.environ[_AS_SCRIPT] = "1"
    code = pytest.main([__file__, "-q", "-p", "no:cacheprovider"])
    if code == 0:
        print("All tests passed! ✓")
    sys.exit(code)
