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
