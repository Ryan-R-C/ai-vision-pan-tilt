"""aim_point(): where on a detection the servos aim, from its pose keypoints.

Pure logic: no models, camera or network needed."""

import sys

import pytest

import vision_bridge
from vision_bridge import AIM_PARTS, Detection, VisionBridge, aim_point

N_KPTS = 17


def kpts(points=None):
    """17 keypoints at (0.9, 0.9) with conf 0, overridden by {index: (x, y, conf)}."""
    out = [[0.9, 0.9, 0.0] for _ in range(N_KPTS)]
    for i, p in (points or {}).items():
        out[i] = list(p)
    return out


def det(keypoints=None, label="person", kind="person", cx=0.5, cy=0.6):
    return Detection(True, label, kind, 0.9, 1, cx, cy, keypoints=keypoints)


def test_body_is_box_center_even_with_keypoints():
    d = det(kpts({0: (0.1, 0.1, 1.0), 5: (0.2, 0.3, 1.0)}))
    assert aim_point(d, "body") == (0.5, 0.6, "body")


def test_head_is_confidence_weighted_mean_of_confident_points():
    d = det(kpts({0: (0.4, 0.2, 0.9), 1: (0.5, 0.2, 0.9), 2: (0.5, 0.2, 0.9),
                  3: (0.0, 0.0, 0.1), 4: (1.0, 1.0, 0.1)}))
    cx, cy, part = aim_point(d, "head")
    assert cx == pytest.approx(1.4 / 3, abs=1e-4)
    assert cy == pytest.approx(0.2)
    assert part == "head"


def test_shoulders_weight_by_confidence():
    d = det(kpts({5: (0.2, 0.3, 1.0), 6: (0.6, 0.3, 0.5)}))
    cx, cy, part = aim_point(d, "shoulders")
    assert cx == pytest.approx(0.3333, abs=1e-4)
    assert cy == pytest.approx(0.3)
    assert part == "shoulders"


@pytest.mark.parametrize("d", [
    det(kpts({5: (0.2, 0.3, 0.49), 6: (0.6, 0.3, 0.1)})),
    det(None),
    det(None, label="dog", kind="animal"),
], ids=["all-below-threshold", "no-keypoints", "dog"])
def test_falls_back_to_box_center(d):
    assert aim_point(d, "shoulders") == (0.5, 0.6, "body")


def test_threshold_is_inclusive():
    d = det(kpts({11: (0.3, 0.7, 0.5)}))
    cx, cy, part = aim_point(d, "hips")
    assert (cx, cy, part) == (pytest.approx(0.3), pytest.approx(0.7), "hips")


@pytest.mark.parametrize("x, expected", [(1.02, 1.0), (-0.01, 0.0)])
def test_result_is_clamped_to_frame(x, expected):
    d = det(kpts({9: (x, 0.5, 1.0), 10: (x, 0.5, 1.0)}))
    cx, cy, part = aim_point(d, "hands")
    assert cx == expected
    assert part == "hands"


def test_hips_use_only_hip_keypoints():
    others = {i: (0.05 * i, 0.05 * i, 1.0) for i in range(N_KPTS) if i not in (11, 12)}
    d = det(kpts({**others, 11: (0.4, 0.8, 1.0), 12: (0.6, 0.8, 1.0)}))
    cx, cy, part = aim_point(d, "hips")
    assert (cx, cy, part) == (pytest.approx(0.5), pytest.approx(0.8), "hips")


def test_short_keypoint_list_is_tolerated():
    d = det([[0.4, 0.2, 1.0]])
    assert aim_point(d, "head")[:2] == (pytest.approx(0.4), pytest.approx(0.2))
    assert aim_point(d, "hips") == (0.5, 0.6, "body")


def test_parts_are_the_documented_ones():
    # Same table as docs/api.md ("How the aim point is computed").
    assert AIM_PARTS == {
        "body": (),
        "head": (0, 1, 2, 3, 4),
        "shoulders": (5, 6),
        "hips": (11, 12),
        "hands": (9, 10),
    }
    assert list(AIM_PARTS) == ["body", "head", "shoulders", "hips", "hands"]


def test_head_uses_an_ear_when_only_the_ear_is_confident():
    d = det(kpts({4: (0.7, 0.15, 0.8)}))  # right ear only
    cx, cy, used = aim_point(d, "head")
    assert (cx, cy) == pytest.approx((0.7, 0.15)) and used == "head"


def test_bad_keypoint_values_are_skipped():
    nan = float("nan")
    d = det(kpts({5: (nan, 0.3, 1.0), 6: (0.6, 0.4, None)}))
    assert aim_point(d, "shoulders") == (0.5, 0.6, "body")  # both unusable
    d = det(kpts({5: (nan, 0.3, 1.0), 6: (0.6, 0.4, 0.9)}))
    assert aim_point(d, "shoulders") == (0.6, 0.4, "shoulders")


def test_zero_threshold_with_zero_confidence_falls_back():
    d = det(kpts({11: (0.2, 0.7, 0.0), 12: (0.4, 0.7, 0.0)}))
    assert aim_point(d, "hips", min_conf=0.0) == (0.5, 0.6, "body")


def test_unknown_part_raises():
    with pytest.raises(ValueError):
        aim_point(det(kpts()), "elbow")


def test_bridge_rejects_unknown_part():
    with pytest.raises(ValueError):
        VisionBridge(model_det="none.pt", model_pose="none.pt", aim_part="elbow")


def test_cli_aim_choices(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["vision_bridge.py", "--aim", "head"])
    assert vision_bridge.parse_args().aim == "head"
    monkeypatch.setattr(sys, "argv", ["vision_bridge.py"])
    assert vision_bridge.parse_args().aim == "body"
    monkeypatch.setattr(sys, "argv", ["vision_bridge.py", "--aim", "elbow"])
    with pytest.raises(SystemExit):
        vision_bridge.parse_args()
