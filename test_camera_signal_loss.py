#!/usr/bin/env python3
"""
Testes da perda de sinal da câmera (sem câmera, sem YOLO).

Uma câmera falsa simula o sinal caindo e voltando. Os testes conferem:
- o loop não morre quando a leitura falha numa fonte ao vivo;
- a bridge reabre a câmera e volta a processar frames;
- /state responde 503 enquanto não há sinal, em vez do último frame congelado;
- /health informa o estado da câmera.
"""

import sys
import time
import types
from threading import Thread

import numpy as np
import pytest

# ultralytics (e torch) não são necessários para estes testes.
if "ultralytics" not in sys.modules:
    fake_ultralytics = types.ModuleType("ultralytics")
    fake_ultralytics.YOLO = object
    sys.modules["ultralytics"] = fake_ultralytics

import vision_bridge  # noqa: E402
from vision_bridge import FrameState, VisionBridge  # noqa: E402


FRAME = np.zeros((480, 640, 3), dtype=np.uint8)


class FakeCapture:
    """Imita cv2.VideoCapture lendo de um roteiro de resultados (True/False)."""

    def __init__(self, script, opened=True):
        self.script = list(script)
        self.opened = opened
        self.released = False
        self.reads = 0

    def isOpened(self):
        return self.opened and not self.released

    def read(self):
        self.reads += 1
        if self.released or not self.script:
            return False, None
        ok = self.script.pop(0)
        return (True, FRAME) if ok else (False, None)

    def set(self, prop, value):
        return True

    def get(self, prop):
        return 0

    def release(self):
        self.released = True


def make_bridge(source, captures):
    """Bridge com process_frame trivial e fábrica de captura controlada."""
    bridge = VisionBridge(source=source)
    pending = list(captures)
    opened = []

    def factory(src):
        cap = pending.pop(0) if pending else FakeCapture([], opened=False)
        opened.append(cap)
        return cap

    bridge._capture_factory = factory
    bridge.process_frame = lambda frame: FrameState(
        timestamp=time.time(),
        frame_width=640,
        frame_height=480,
        detections=[],
    )
    bridge.reconnect_initial_delay = 0.01
    bridge.reconnect_max_delay = 0.02
    bridge._opened = opened
    return bridge


def run_until(bridge, condition, timeout=3.0):
    thread = Thread(target=bridge.run_loop, daemon=True)
    thread.start()
    deadline = time.time() + timeout
    while time.time() < deadline and not condition():
        time.sleep(0.01)
    bridge._running = False
    thread.join(timeout=2.0)
    assert not thread.is_alive(), "run_loop não terminou após stop"
    return condition()


def test_webcam_reconnects_after_signal_loss():
    first = FakeCapture([True, True, False])          # sinal cai no 3º frame
    second = FakeCapture([True] * 1000)               # câmera volta
    bridge = make_bridge(0, [first, second])
    bridge.open_source()

    assert run_until(bridge, lambda: second.reads >= 3)
    assert first.released, "a captura morta deve ser liberada"
    assert bridge.camera_ok


def test_reconnect_keeps_trying_while_camera_is_unplugged():
    first = FakeCapture([True, False])
    unplugged = [FakeCapture([], opened=False) for _ in range(3)]
    back = FakeCapture([True] * 1000)
    bridge = make_bridge(0, [first, *unplugged, back])
    bridge.open_source()

    assert run_until(bridge, lambda: back.reads >= 2)
    assert len(bridge._opened) == 5


def test_rtsp_stream_reconnects_instead_of_rewinding():
    first = FakeCapture([True, False])
    second = FakeCapture([True] * 1000)
    bridge = make_bridge("rtsp://camera/stream", [first, second])
    bridge.open_source()

    assert run_until(bridge, lambda: second.reads >= 2)


def test_video_file_still_rewinds_without_reopening():
    cap = FakeCapture([True, False] + [True] * 1000)
    bridge = make_bridge("video.mp4", [cap])
    bridge.open_source()

    assert run_until(bridge, lambda: cap.reads >= 5)
    assert len(bridge._opened) == 1


def test_stop_interrupts_reconnect_wait():
    first = FakeCapture([False])
    bridge = make_bridge(0, [first])
    bridge.reconnect_initial_delay = 30.0
    bridge.reconnect_max_delay = 30.0
    bridge.open_source()

    thread = Thread(target=bridge.run_loop, daemon=True)
    thread.start()
    time.sleep(0.2)
    start = time.time()
    bridge._running = False
    thread.join(timeout=2.0)
    assert not thread.is_alive()
    assert time.time() - start < 1.5


def test_state_returns_503_while_signal_is_lost():
    bridge = make_bridge(0, [])
    client = bridge.app.test_client()
    bridge._current_state = FrameState(time.time(), 640, 480, [])

    bridge._camera_ok = True
    assert client.get("/state").status_code == 200

    bridge._camera_ok = False
    resp = client.get("/state")
    assert resp.status_code == 503
    assert resp.get_json()["error"] == "Camera signal lost"

    health = client.get("/health").get_json()
    assert health["camera"] == "lost"


def test_state_returns_503_when_last_frame_is_stale():
    bridge = make_bridge(0, [])
    client = bridge.app.test_client()
    bridge._camera_ok = True
    old = time.time() - (vision_bridge.STALE_AFTER_S + 1)
    bridge._current_state = FrameState(old, 640, 480, [])

    resp = client.get("/state")
    assert resp.status_code == 503
    assert resp.get_json()["error"] == "Camera signal lost"
