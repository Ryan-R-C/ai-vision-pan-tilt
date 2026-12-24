"""AimHold: the aim offset is held briefly, relative to the bounding box.

When a part's keypoints drop below the confidence threshold, the aim keeps
the part's last confident offset inside the primary target's box for up to
AIM_HOLD_S, instead of jumping to the box center. Pure logic: no models,
camera or network needed (the process_frame check uses fake model results).
"""

import pytest

from test_pose_keypoints import run
from vision_bridge import AIM_HOLD_S, AimHold, Detection

N_KPTS = 17
BOX = [0.4, 0.2, 0.6, 1.0]  # cx = 0.5, cy = 0.6, w = 0.2, h = 0.8
T0 = 100.0


def kpts(points=None):
    """17 keypoints at (0.9, 0.9) with conf 0, overridden by {index: (x, y, conf)}."""
    out = [[0.9, 0.9, 0.0] for _ in range(N_KPTS)]
    for i, p in (points or {}).items():
        out[i] = list(p)
    return out


def head(x=0.5, y=0.25, conf=0.9):
    """Nose and both eyes at (x, y) with the given confidence."""
    return kpts({0: (x, y, conf), 1: (x, y, conf), 2: (x, y, conf)})


def det(keypoints=None, bbox=BOX, track_id=1):
    """A person whose cx, cy are the center of bbox (or (0.5, 0.6) without one)."""
    if bbox is None:
        cx, cy = 0.5, 0.6
    else:
        cx, cy = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
    return Detection(True, "person", "person", 0.9, track_id, cx, cy,
                     keypoints=keypoints, bbox=None if bbox is None else list(bbox))


def approx(cx, cy, part, held):
    return (pytest.approx(cx), pytest.approx(cy), part, held)


@pytest.fixture
def hold():
    h = AimHold()
    assert h.update(det(head()), "head", T0) == approx(0.5, 0.25, "head", False)
    return h


def test_hold_time_is_half_a_second():
    assert AIM_HOLD_S == 0.5


def test_confident_part_is_used_and_not_held(hold):
    # The fixture already checked the first, confident frame.
    assert hold.update(det(head(0.52, 0.3)), "head", T0 + 0.1) == \
        approx(0.52, 0.3, "head", False)


def test_unsure_part_is_held_at_the_same_point(hold):
    assert hold.update(det(head(conf=0.49)), "head", T0 + 0.3) == \
        approx(0.5, 0.25, "head", True)


def test_hold_follows_the_box():
    h = AimHold()
    small = [0.4, 0.4, 0.6, 0.8]  # cx 0.5, cy 0.6, w 0.2, h 0.4
    # Head at (0.52, 0.45): dx = 0.02 / 0.2 = 0.1, dy = -0.15 / 0.4 = -0.375.
    assert h.update(det(head(0.52, 0.45), small), "head", T0)[3] is False
    # Box moved +0.1 in x and twice as tall: cx 0.6, cy 0.6, w 0.2, h 0.8.
    moved = [0.5, 0.2, 0.7, 1.0]
    # x = 0.6 + 0.1 * 0.2 = 0.62, y = 0.6 - 0.375 * 0.8 = 0.3
    assert h.update(det(head(conf=0.49), moved), "head", T0 + 0.2) == \
        approx(0.62, 0.3, "head", True)


def test_held_point_is_clamped_to_the_frame():
    h = AimHold()
    h.update(det(head(0.5, 0.25)), "head", T0)  # dy = -0.4375
    # Box near the top edge: cy 0.3, h 0.8 -> y = 0.3 - 0.35 = -0.05 -> 0.0
    assert h.update(det(head(conf=0.1), [0.4, -0.1, 0.6, 0.7]), "head", T0 + 0.1) == \
        approx(0.5, 0.0, "head", True)


def test_hold_expires_and_is_not_renewed(hold):
    assert hold.update(det(head(conf=0.49)), "head", T0 + 0.3)[3] is True
    assert hold.update(det(head(conf=0.49)), "head", T0 + 0.51) == \
        approx(0.5, 0.6, "body", False)
    assert hold.update(det(head(conf=0.49)), "head", T0 + 0.6) == \
        approx(0.5, 0.6, "body", False)


def test_flicker_around_threshold_stays_on_the_part():
    h = AimHold()
    for step in range(21):  # 2 s, every 0.1 s
        conf = 0.51 if step % 2 == 0 else 0.49
        cx, cy, used, held = h.update(det(head(conf=conf)), "head", T0 + step * 0.1)
        assert used == "head", f"step {step}"
        assert (cx, cy) == (pytest.approx(0.5), pytest.approx(0.25))
        assert held is (conf < 0.5)


def test_other_track_is_not_held(hold):
    assert hold.update(det(head(conf=0.49), track_id=2), "head", T0 + 0.1) == \
        approx(0.5, 0.6, "body", False)


def test_other_part_is_not_held(hold):
    assert hold.update(det(head(conf=0.49)), "shoulders", T0 + 0.1) == \
        approx(0.5, 0.6, "body", False)
    # The memory was cleared: back to head, still unsure, no hold either.
    assert hold.update(det(head(conf=0.49)), "head", T0 + 0.2)[2] == "body"


def test_body_clears_the_memory(hold):
    assert hold.update(det(head()), "body", T0 + 0.1) == approx(0.5, 0.6, "body", False)
    assert hold.update(det(head(conf=0.49)), "head", T0 + 0.2) == \
        approx(0.5, 0.6, "body", False)


def test_no_target_keeps_the_memory(hold):
    assert hold.update(None, "head", T0 + 0.1) is None
    assert hold.update(det(head(conf=0.49)), "head", T0 + 0.3) == \
        approx(0.5, 0.25, "head", True)


def test_no_bbox_is_not_held():
    h = AimHold()
    assert h.update(det(head(), bbox=None), "head", T0) == approx(0.5, 0.25, "head", False)
    assert h.update(det(head(conf=0.49), bbox=None), "head", T0 + 0.1) == \
        approx(0.5, 0.6, "body", False)


def test_box_without_bbox_on_the_unsure_frame_is_not_held(hold):
    assert hold.update(det(head(conf=0.49), bbox=None), "head", T0 + 0.1) == \
        approx(0.5, 0.6, "body", False)


def test_process_frame_stores_the_aim_for_the_current_part():
    from vision_bridge import VisionBridge
    bridge = VisionBridge(model_det="none.pt", model_pose="none.pt", device="cpu",
                          aim_part="head")
    box = [0.2, 0.1, 0.4, 0.9]
    state = run(bridge, [box], [0], [7], [box])
    assert state.aim_for == "head"
    assert state.aim is not None and state.aim[2] == "head" and state.aim[3] is False
    # No detections: no aim, and the stored state keeps the part it was made for.
    state = run(bridge, [], [], [], [])
    assert state.aim is None
    assert state.aim_for == "head"


def test_clock_stepping_back_ends_the_hold(hold):
    """time.time() can jump back (NTP); a negative age must not keep holding."""
    hold.update(det(kpts({0: (0.5, 0.25, 0.9)})), "head", 100.0)
    out = hold.update(det(kpts({0: (0.5, 0.25, 0.1)})), "head", 100.0 - 3600)
    assert out[2:] == ("body", False)


def test_confident_frame_without_box_drops_the_old_offset():
    h = AimHold()
    h.update(det(kpts({0: (0.5, 0.25, 0.9)})), "head", 0.0)
    no_box = det(kpts({0: (0.3, 0.3, 0.9)}))
    no_box.bbox = None
    h.update(no_box, "head", 0.1)
    out = h.update(det(kpts({0: (0.5, 0.25, 0.1)})), "head", 0.2)
    assert out[2:] == ("body", False)
