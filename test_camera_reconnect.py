"""What the capture loop does when the video source stops giving frames.

A webcam that is unplugged or an RTSP stream that drops must be reopened
(with a growing wait between attempts), a video file must loop back to its
first frame, and stop() must end the loop while it is waiting. The capture
device and the models are faked: no camera, models or network needed.
"""

import threading
import time
import types

import numpy as np
import pytest

import vision_bridge
from vision_bridge import FrameState, VisionBridge

FRAME = np.zeros((4, 4, 3), dtype=np.uint8)


class FakeCapture:
    """A capture session: opens or not, then yields `frames` reads.

    A read past the last frame fails, as when a camera is unplugged or a
    file ends. Seeking to frame 0 starts the reads over (file looping).
    """

    def __init__(self, opened=True, frames=0):
        self.opened = opened
        self.frames = frames
        self.pos = 0
        self.released = False

    def isOpened(self):
        return self.opened

    def read(self):
        if self.opened and not self.released and self.pos < self.frames:
            self.pos += 1
            return True, FRAME
        return False, None

    def set(self, prop, value):
        if prop == vision_bridge.cv2.CAP_PROP_POS_FRAMES and value == 0:
            self.pos = 0
        return True

    def get(self, prop):
        return 640.0

    def release(self):
        self.released = True


@pytest.fixture
def sleeps(monkeypatch):
    """Record the bridge's sleeps instead of waiting."""
    recorded = []
    fake_time = types.SimpleNamespace(time=time.time, sleep=recorded.append)
    monkeypatch.setattr(vision_bridge, "time", fake_time)
    return recorded


def make_bridge(monkeypatch, source, sessions, stop_after):
    """Bridge whose VideoCapture() hands out `sessions` in order and that
    stops itself after processing `stop_after` frames."""
    opened = []

    def video_capture(src):
        cap = sessions.pop(0) if sessions else FakeCapture(opened=False)
        opened.append(src)
        return cap

    monkeypatch.setattr(vision_bridge.cv2, "VideoCapture", video_capture)
    monkeypatch.setattr(vision_bridge.cv2, "imencode",
                        lambda ext, frame, params=None: (True, np.zeros(1, np.uint8)))

    bridge = VisionBridge(source=source, model_det="none.pt",
                          model_pose="none.pt", device="cpu")
    processed = []

    def process_frame(frame):
        processed.append(frame)
        if len(processed) >= stop_after:
            bridge._running = False
        return FrameState(time.time(), 640, 480, [])

    bridge.process_frame = process_frame
    bridge.open_source()
    return bridge, processed, opened


def run_loop_with_timeout(bridge, timeout=5.0):
    thread = threading.Thread(target=bridge.run_loop, daemon=True)
    thread.start()
    thread.join(timeout)
    finished = not thread.is_alive()
    bridge._running = False  # let a stuck loop exit after a failed test
    thread.join(timeout)
    return finished


@pytest.mark.parametrize(
    "source",
    [0, "0", "rtsp://camera.local/stream", "http://camera.local/mjpg"],
    ids=["webcam-index", "webcam-index-str", "rtsp", "http"],
)
def test_live_source_is_reopened_after_it_drops(monkeypatch, sleeps, source):
    sessions = [FakeCapture(frames=2),          # works, then drops
                FakeCapture(opened=False),      # still unplugged
                FakeCapture(frames=2)]          # back
    bridge, processed, opened = make_bridge(monkeypatch, source, sessions, stop_after=4)

    assert run_loop_with_timeout(bridge), "capture loop did not finish"
    assert len(processed) == 4, "frames after the reconnect must be processed"
    assert len(opened) == 3
    assert all(src == opened[0] for src in opened)


def test_wait_between_attempts_doubles_and_is_capped(monkeypatch, sleeps):
    monkeypatch.setattr(vision_bridge, "RECONNECT_MAX_DELAY_S", 4.0)
    sessions = [FakeCapture(frames=1)] + [FakeCapture(opened=False)] * 4 + [FakeCapture(frames=1)]
    bridge, processed, _ = make_bridge(monkeypatch, 0, sessions, stop_after=2)

    assert run_loop_with_timeout(bridge)
    reconnect_waits = [s for s in sleeps if s >= vision_bridge.RECONNECT_DELAY_S]
    assert reconnect_waits == [1.0, 2.0, 4.0, 4.0, 4.0]


def test_wait_resets_after_a_frame_is_read(monkeypatch, sleeps):
    sessions = [FakeCapture(frames=1), FakeCapture(opened=False),
                FakeCapture(frames=1), FakeCapture(frames=1)]
    bridge, processed, _ = make_bridge(monkeypatch, 0, sessions, stop_after=3)

    assert run_loop_with_timeout(bridge)
    reconnect_waits = [s for s in sleeps if s >= vision_bridge.RECONNECT_DELAY_S]
    assert reconnect_waits == [1.0, 2.0, 1.0]


def test_video_file_loops_without_reopening(monkeypatch, sleeps):
    bridge, processed, opened = make_bridge(
        monkeypatch, "clip.mp4", [FakeCapture(frames=2)], stop_after=5)

    assert run_loop_with_timeout(bridge)
    assert len(processed) == 5
    assert opened == ["clip.mp4"]


def test_video_file_without_frames_stops_instead_of_spinning(monkeypatch, sleeps):
    bridge, processed, _ = make_bridge(
        monkeypatch, "empty.mp4", [FakeCapture(frames=0)], stop_after=1)

    assert run_loop_with_timeout(bridge), "loop must give up on an empty file"
    assert processed == []


def test_stop_ends_the_loop_while_reconnecting(monkeypatch):
    # Real (short) sleeps here, so stop() can arrive mid-wait.
    monkeypatch.setattr(vision_bridge, "RECONNECT_DELAY_S", 0.01)
    monkeypatch.setattr(vision_bridge, "RECONNECT_MAX_DELAY_S", 0.01)
    bridge, processed, _ = make_bridge(monkeypatch, 0, [FakeCapture(frames=0)],
                                       stop_after=1)
    bridge._reconnect_delay = 0.01

    thread = threading.Thread(target=bridge.run_loop, daemon=True)
    thread.start()
    time.sleep(0.2)
    assert thread.is_alive(), "a lost webcam must not end the loop by itself"
    bridge.stop()
    thread.join(2.0)
    assert not thread.is_alive()


def test_processing_error_marks_the_loop_as_stopped(monkeypatch, sleeps):
    # A crash in process_frame (CUDA out of memory, a cv2 error...) ends the
    # capture thread; GET /health must then stop reporting it as running.
    bridge, _, _ = make_bridge(monkeypatch, 0, [FakeCapture(frames=3)], stop_after=10)

    def failing_process_frame(frame):
        raise RuntimeError("CUDA out of memory")

    bridge.process_frame = failing_process_frame

    with pytest.raises(RuntimeError):
        bridge.run_loop()

    assert bridge._running is False
    body = bridge.app.test_client().get("/health").json
    assert body == {"status": "ok", "running": False}
