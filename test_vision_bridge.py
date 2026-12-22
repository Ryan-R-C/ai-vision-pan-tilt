import pytest
import time
from vision_bridge import Detection, FrameState, VisionBridge

@pytest.fixture
def bridge():
    # Use dummy paths to avoid model loading
    return VisionBridge(model_det="none.pt", model_pose="none.pt")

def set_state(bridge, detections, locked_id=None, age=0.0):
    bridge._current_state = FrameState(
        time.time() - age, 640, 480, detections,
        bridge._select_primary_target(detections))
    bridge._target_track_id = locked_id

def test_lost_lock_is_visible_and_releasable(bridge):
    client = bridge.app.test_client()
    
    # Lock target 7
    client.post("/target/7")
    
    # Set state: target 7 lost
    set_state(bridge, [Detection(True, "person", "person", 0.9, 1, 0.5, 0.5)], locked_id=7)
    
    body = client.get("/state").json
    assert body["primary_target"] is None
    assert body["locked_track_id"] == 7
    
    # Unlock
    client.delete("/target")
    set_state(bridge, [Detection(True, "person", "person", 0.9, 1, 0.5, 0.5)], locked_id=None)
    assert client.get("/state").json["locked_track_id"] is None

def test_stale_state_returns_503(bridge):
    set_state(bridge, [], age=5) # Older than 2s
    assert bridge.app.test_client().get("/state").status_code == 503

def test_dashboard_has_no_fixed_host(bridge):
    html = bridge.app.test_client().get("/dashboard").get_data(as_text=True)
    assert "localhost:8000" not in html


def person(track_id, conf, label="person", kind="person"):
    return Detection(True, label, kind, conf, track_id, 0.5, 0.5)


@pytest.mark.parametrize("label, kind", [
    ("person", "person"),
    ("dog", "animal"),
    ("cat", "animal"),
    ("bird", "animal"),
    ("chair", "object"),
    ("cell phone", "object"),
])
def test_classify_kind(bridge, label, kind):
    assert bridge._classify_kind(0, label) == kind


def test_primary_target_is_none_without_detections(bridge):
    assert bridge._select_primary_target([]) is None


def test_primary_target_prefers_persons_over_more_confident_objects(bridge):
    dets = [person(1, 0.99, "dog", "animal"), person(2, 0.6), person(3, 0.8)]
    assert bridge._select_primary_target(dets).track_id == 3


def test_primary_target_falls_back_to_highest_confidence(bridge):
    dets = [person(1, 0.7, "dog", "animal"), person(2, 0.9, "chair", "object")]
    assert bridge._select_primary_target(dets).track_id == 2


def test_manual_lock_overrides_automatic_choice(bridge):
    bridge._target_track_id = 1
    dets = [person(1, 0.5, "dog", "animal"), person(2, 0.99)]
    assert bridge._select_primary_target(dets).track_id == 1


def test_state_has_every_field_the_firmware_reads(bridge):
    # sketch.ino reads these keys from primary_target in GET /state.
    set_state(bridge, [person(4, 0.9)])
    body = bridge.app.test_client().get("/state").json
    for key in ["present", "label", "kind", "confidence", "track_id", "cx", "cy"]:
        assert key in body["primary_target"]
    assert body["primary_target"]["track_id"] == 4
    assert body["detections"][0]["bbox"] is None


def test_state_before_first_frame_returns_503(bridge):
    assert bridge.app.test_client().get("/state").status_code == 503


def test_video_feed_is_refused_to_remote_clients(bridge):
    client = bridge.app.test_client()
    resp = client.get("/video_feed", environ_base={"REMOTE_ADDR": "203.0.113.7"})
    assert resp.status_code == 403
