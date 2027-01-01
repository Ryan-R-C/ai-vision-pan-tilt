"""Keypoints from the pose model reach the matching detection.

The detection model is tracked (ByteTrack) but the pose model is not, so
pose boxes have no track id. These tests feed process_frame fake model
results shaped like ultralytics' and check that keypoints are paired with
the right detection by box overlap. No models, camera or network needed.
"""

import numpy as np
import pytest

from vision_bridge import VisionBridge, box_iou, match_pose_keypoints

N_KPTS = 17
NAMES = {0: "person", 16: "dog"}


class FakeTensor:
    """Stands in for a torch tensor: only .cpu().numpy() is used."""

    def __init__(self, data):
        self._data = np.asarray(data, dtype=float)

    def cpu(self):
        return self

    def numpy(self):
        return self._data


class FakeBoxes:
    def __init__(self, xyxyn, conf, cls, ids=None):
        xyxyn = np.asarray(xyxyn, dtype=float).reshape(-1, 4)
        cx = (xyxyn[:, 0] + xyxyn[:, 2]) / 2
        cy = (xyxyn[:, 1] + xyxyn[:, 3]) / 2
        w = xyxyn[:, 2] - xyxyn[:, 0]
        h = xyxyn[:, 3] - xyxyn[:, 1]
        self.xyxyn = FakeTensor(xyxyn)
        self.xywhn = FakeTensor(np.stack([cx, cy, w, h], axis=1))
        self.conf = FakeTensor(conf)
        self.cls = FakeTensor(cls)
        self.id = None if ids is None else FakeTensor(ids)

    def __len__(self):
        return len(self.conf.numpy())


class FakeKeypoints:
    def __init__(self, xyn, conf):
        self.xyn = FakeTensor(xyn)
        self.conf = None if conf is None else FakeTensor(conf)


class FakeResult:
    def __init__(self, boxes, keypoints=None):
        self.boxes = boxes
        self.keypoints = keypoints
        self.names = NAMES


class FakeDetModel:
    def __init__(self, result):
        self.result = result

    def track(self, frame, **kwargs):
        return [self.result]


class FakePoseModel:
    def __init__(self, result):
        self.result = result

    def __call__(self, frame, **kwargs):
        return [self.result]


def pose_inside(box, conf=0.9):
    """17 keypoints spread inside box, all with the given confidence."""
    x1, y1, x2, y2 = box
    xs = np.linspace(x1, x2, N_KPTS)
    ys = np.linspace(y1, y2, N_KPTS)
    return np.stack([xs, ys], axis=1), np.full(N_KPTS, conf)


@pytest.fixture
def bridge():
    return VisionBridge(model_det="none.pt", model_pose="none.pt", device="cpu")


def run(bridge, det_boxes, det_cls, det_ids, pose_boxes, pose_conf=0.9):
    det = FakeResult(FakeBoxes(det_boxes, [0.9] * len(det_cls), det_cls, det_ids))
    poses = [pose_inside(b, pose_conf) for b in pose_boxes]
    pose = FakeResult(
        FakeBoxes(pose_boxes, [0.9] * len(pose_boxes), [0] * len(pose_boxes)),  # no ids
        FakeKeypoints(
            np.array([p[0] for p in poses]).reshape(-1, N_KPTS, 2),
            np.array([p[1] for p in poses]).reshape(-1, N_KPTS),
        ),
    )
    bridge.model_det = FakeDetModel(det)
    bridge.model_pose = FakePoseModel(pose)
    return bridge.process_frame(np.zeros((480, 640, 3), dtype=np.uint8))


def test_person_gets_keypoints_even_though_pose_boxes_are_untracked(bridge):
    box = [0.2, 0.1, 0.4, 0.9]
    state = run(bridge, [box], [0], [7], [[0.21, 0.11, 0.41, 0.9]])
    target = state.primary_target
    assert target.track_id == 7
    assert target.keypoints is not None
    assert len(target.keypoints) == N_KPTS
    assert all(len(k) == 3 for k in target.keypoints)
    assert target.keypoints[0][2] == pytest.approx(0.9)


def test_keypoints_go_to_the_overlapping_person(bridge):
    left, right = [0.05, 0.1, 0.3, 0.9], [0.6, 0.1, 0.9, 0.9]
    # Pose results come back in the opposite order to the detections.
    state = run(bridge, [left, right], [0, 0], [1, 2], [right, left])
    by_id = {d.track_id: d for d in state.detections}
    assert by_id[1].keypoints[0][0] == pytest.approx(left[0])
    assert by_id[2].keypoints[0][0] == pytest.approx(right[0])


def test_non_person_and_unmatched_detections_get_no_keypoints(bridge):
    dog, person = [0.1, 0.5, 0.4, 0.9], [0.6, 0.1, 0.9, 0.9]
    # The only pose overlaps the dog exactly, not the person.
    state = run(bridge, [dog, person], [16, 0], [3, 4], [dog])
    by_id = {d.track_id: d for d in state.detections}
    assert by_id[3].keypoints is None
    assert by_id[4].keypoints is None


def test_box_iou():
    a = np.array([[0.0, 0.0, 1.0, 1.0]])
    b = np.array([[0.0, 0.0, 1.0, 1.0], [0.5, 0.0, 1.5, 1.0], [2.0, 2.0, 3.0, 3.0]])
    assert box_iou(a, b)[0] == pytest.approx([1.0, 1 / 3, 0.0])


def test_match_requires_minimum_overlap():
    xy, conf = pose_inside([0.0, 0.0, 1.0, 1.0])
    det = np.array([[0.0, 0.0, 1.0, 1.0]])
    far = np.array([[0.8, 0.8, 1.8, 1.8]])
    assert match_pose_keypoints(det, far, xy[None], conf[None]) == {}


def test_each_pose_is_used_once():
    xy, conf = pose_inside([0.0, 0.0, 1.0, 1.0])
    dets = np.array([[0.0, 0.0, 1.0, 1.0], [0.02, 0.0, 1.0, 1.0]])
    matched = match_pose_keypoints(dets, dets[:1], xy[None], conf[None])
    assert list(matched) == [0]


def test_missing_keypoint_confidence_is_handled():
    xy, _ = pose_inside([0.0, 0.0, 1.0, 1.0])
    det = np.array([[0.0, 0.0, 1.0, 1.0]])
    matched = match_pose_keypoints(det, det, xy[None], None)
    assert matched[0][0][2] == 1.0


# A non-finite keypoint value would make Flask write a bare NaN/Infinity into
# /state, which is not valid JSON: the dashboard's r.json() and the ESP32's
# parser both reject the whole response.

@pytest.mark.parametrize("field, value", [(0, np.nan), (1, -np.inf), (2, np.inf), (2, np.nan)])
def test_non_finite_keypoint_is_zeroed(field, value):
    xy, conf = pose_inside([0.0, 0.0, 1.0, 1.0])
    xy, conf = xy[None].copy(), conf[None].copy()
    if field < 2:
        xy[0, 3, field] = value
    else:
        conf[0, 3] = value
    det = np.array([[0.0, 0.0, 1.0, 1.0]])
    clean = match_pose_keypoints(det, det, *(pose_inside([0.0, 0.0, 1.0, 1.0])[i][None]
                                             for i in (0, 1)))
    matched = match_pose_keypoints(det, det, xy, conf)
    assert len(matched[0]) == N_KPTS
    assert matched[0][3] == [0.0, 0.0, 0.0]
    assert matched[0][:3] + matched[0][4:] == clean[0][:3] + clean[0][4:]


def _reject_constant(name):
    raise ValueError(f"invalid JSON constant {name}")


def test_state_stays_valid_json_with_a_non_finite_keypoint(bridge):
    import json

    box = [0.2, 0.1, 0.4, 0.9]
    xy, conf = pose_inside(box)
    xy[0, 0] = np.nan      # nose x (a head keypoint)
    conf[1] = np.inf       # left eye confidence
    det = FakeResult(FakeBoxes([box], [0.9], [0], [7]))
    pose = FakeResult(FakeBoxes([box], [0.9], [0]),
                      FakeKeypoints(xy[None], conf[None]))
    bridge.model_det = FakeDetModel(det)
    bridge.model_pose = FakePoseModel(pose)
    bridge._current_state = bridge.process_frame(np.zeros((480, 640, 3), dtype=np.uint8))

    client = bridge.app.test_client()
    client.put("/aim/head")
    response = client.get("/state")
    assert response.status_code == 200
    body = json.loads(response.get_data(as_text=True), parse_constant=_reject_constant)
    target = body["primary_target"]
    assert target["keypoints"][0] == [0.0, 0.0, 0.0]
    assert target["keypoints"][1] == [0.0, 0.0, 0.0]
    # The zeroed keypoints have conf 0 < 0.5, so the head aim uses the
    # remaining head keypoints (2, 3, 4), as it did before.
    expected = np.average(np.asarray(target["keypoints"])[[2, 3, 4], :2], axis=0)
    assert target["aim"] == "head"
    assert (target["cx"], target["cy"]) == pytest.approx(tuple(expected))
