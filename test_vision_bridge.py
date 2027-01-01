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


def head_keypoints():
    """Nose and eyes confident at (0.4..0.5, 0.2); every other point unsure."""
    k = [[0.9, 0.9, 0.0] for _ in range(17)]
    k[0], k[1], k[2] = [0.4, 0.2, 0.9], [0.5, 0.2, 0.9], [0.5, 0.2, 0.9]
    return k


def test_aim_defaults_to_body(bridge):
    body = bridge.app.test_client().get("/aim").json
    assert body["aim_part"] == "body"
    assert body["parts"] == ["body", "head", "shoulders", "hips", "hands"]


def test_put_aim_changes_part(bridge):
    client = bridge.app.test_client()
    resp = client.put("/aim/hips")
    assert resp.status_code == 200
    assert resp.json == {"aim_part": "hips"}
    assert client.get("/aim").json["aim_part"] == "hips"


def test_put_unknown_aim_is_400_and_keeps_setting(bridge):
    client = bridge.app.test_client()
    client.put("/aim/head")
    resp = client.put("/aim/elbow")
    assert resp.status_code == 400
    assert resp.json["error"] == "Unknown aim part"
    assert "head" in resp.json["parts"]
    assert client.get("/aim").json["aim_part"] == "head"


def test_post_aim_is_405(bridge):
    assert bridge.app.test_client().post("/aim/head").status_code == 405


def test_state_primary_target_uses_aim_point(bridge):
    client = bridge.app.test_client()
    client.put("/aim/head")
    d = Detection(True, "person", "person", 0.9, 3, 0.5, 0.6, keypoints=head_keypoints())
    set_state(bridge, [d])
    body = client.get("/state").json
    assert body["aim_part"] == "head"
    target = body["primary_target"]
    assert target["aim"] == "head"
    assert target["cx"] == pytest.approx(1.4 / 3)
    assert target["cy"] == pytest.approx(0.2)
    # The detection list keeps box centers, and the stored state stays raw.
    assert body["detections"][0]["cx"] == 0.5
    assert body["detections"][0]["cy"] == 0.6
    assert bridge._current_state.primary_target.cx == 0.5


def test_state_aim_falls_back_to_body_without_keypoints(bridge):
    client = bridge.app.test_client()
    client.put("/aim/head")
    set_state(bridge, [person(2, 0.9)])
    target = client.get("/state").json["primary_target"]
    assert target["aim"] == "body"
    assert (target["cx"], target["cy"]) == (0.5, 0.5)


def test_state_has_aim_part_without_primary_target(bridge):
    set_state(bridge, [])
    body = bridge.app.test_client().get("/state").json
    assert body["primary_target"] is None
    assert body["aim_part"] == "body"


def test_bridge_takes_aim_part_from_constructor():
    b = VisionBridge(model_det="none.pt", model_pose="none.pt", aim_part="hands")
    assert b.app.test_client().get("/aim").json["aim_part"] == "hands"


def test_root_lists_aim_endpoints(bridge):
    endpoints = bridge.app.test_client().get("/").json["endpoints"]
    assert endpoints["aim"] == "GET /aim"
    assert endpoints["set_aim"] == "PUT /aim/<part>"


def set_state_with_aim(bridge, d, aim, aim_for):
    bridge._current_state = FrameState(
        time.time(), 640, 480, [d], d, aim=aim, aim_for=aim_for)


def test_state_uses_held_aim_when_it_matches_the_part(bridge):
    client = bridge.app.test_client()
    client.put("/aim/head")
    d = Detection(True, "person", "person", 0.9, 3, 0.5, 0.6, keypoints=None,
                  bbox=[0.4, 0.2, 0.6, 1.0])
    set_state_with_aim(bridge, d, (0.5, 0.25, "head", True), "head")
    target = client.get("/state").json["primary_target"]
    assert (target["cx"], target["cy"]) == (0.5, 0.25)
    assert target["aim"] == "head"
    assert target["aim_held"] is True
    # The stored state is not mutated.
    assert bridge._current_state.primary_target.cx == 0.5
    assert bridge._current_state.aim == (0.5, 0.25, "head", True)


def test_state_ignores_held_aim_after_the_part_changes(bridge):
    client = bridge.app.test_client()
    client.put("/aim/head")
    d = Detection(True, "person", "person", 0.9, 3, 0.5, 0.6, keypoints=head_keypoints(),
                  bbox=[0.4, 0.2, 0.6, 1.0])
    set_state_with_aim(bridge, d, (0.5, 0.25, "head", True), "head")
    client.put("/aim/hips")
    body = client.get("/state").json
    target = body["primary_target"]
    assert (target["cx"], target["cy"]) == (0.5, 0.6)  # hips unsure: box center
    assert target["aim"] == "body"
    assert target["aim_held"] is False
    assert "aim_for" not in body and "aim_for" not in target


def test_state_reports_aim_held_false_normally(bridge):
    set_state(bridge, [person(4, 0.9)])
    body = bridge.app.test_client().get("/state").json
    assert body["primary_target"]["aim_held"] is False
    assert set(body) == {"timestamp", "frame_width", "frame_height", "fps",
                         "locked_track_id", "aim_part", "detections", "primary_target"}


def test_health_reports_not_running_before_start(bridge):
    body = bridge.app.test_client().get("/health").json
    assert body == {"status": "ok", "running": False}


def test_health_reports_running_while_the_loop_runs(bridge):
    bridge._running = True
    body = bridge.app.test_client().get("/health").json
    assert body == {"status": "ok", "running": True}
