#!/usr/bin/env python3
"""
AI Vision Pan/Tilt Bridge
=========================
Local HTTP server running YOLO + Pose Estimation + ByteTrack,
exposing normalized coordinates via JSON on port 8000.

Usage:
    python vision_bridge.py --source 0          # Default webcam
    python vision_bridge.py --source video.mp4  # Video file
    python vision_bridge.py --source rtsp://... # RTSP stream
    Dashboard: http://localhost:8000/dashboard
"""

import argparse
import math
import time
import signal
import sys
import os
from threading import Thread, Lock
from dataclasses import dataclass, asdict
from typing import Optional, List, Dict, Any, Tuple
from flask import Flask, jsonify, Response, send_from_directory, request
import cv2
import numpy as np
import torch
from ultralytics import YOLO

STALE_AFTER_S = 2.0
RECONNECT_DELAY_S = 1.0      # first wait before reopening a lost live source
RECONNECT_MAX_DELAY_S = 10.0  # cap for the doubling wait between attempts


POSE_MATCH_MIN_IOU = 0.5


def box_iou(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Pairwise IoU of boxes a [N, 4] and b [M, 4] given as x1, y1, x2, y2."""
    a = np.asarray(a, dtype=float).reshape(-1, 4)
    b = np.asarray(b, dtype=float).reshape(-1, 4)
    x1 = np.maximum(a[:, None, 0], b[None, :, 0])
    y1 = np.maximum(a[:, None, 1], b[None, :, 1])
    x2 = np.minimum(a[:, None, 2], b[None, :, 2])
    y2 = np.minimum(a[:, None, 3], b[None, :, 3])
    inter = np.clip(x2 - x1, 0, None) * np.clip(y2 - y1, 0, None)
    area_a = (a[:, 2] - a[:, 0]) * (a[:, 3] - a[:, 1])
    area_b = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
    union = area_a[:, None] + area_b[None, :] - inter
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(union > 0, inter / union, 0.0)


def match_pose_keypoints(
    det_boxes: np.ndarray,
    pose_boxes: np.ndarray,
    pose_xy: np.ndarray,
    pose_conf: Optional[np.ndarray],
    person_mask: Optional[List[bool]] = None,
    min_iou: float = POSE_MATCH_MIN_IOU,
) -> Dict[int, List[List[float]]]:
    """Pair pose results with detections by box overlap.

    Returns {detection index: [[x, y, conf], ...]}. Each pose goes to at most
    one detection and each detection gets at most one pose, best overlap
    first; pairs below min_iou and detections outside person_mask get none.
    A keypoint with a non-finite x, y or conf becomes [0.0, 0.0, 0.0].
    """
    if len(det_boxes) == 0 or len(pose_boxes) == 0:
        return {}
    iou = box_iou(det_boxes, pose_boxes)
    if person_mask is not None:
        iou[~np.asarray(person_mask, dtype=bool), :] = 0.0
    if pose_conf is None:
        pose_conf = np.ones(pose_xy.shape[:2])

    matched: Dict[int, List[List[float]]] = {}
    while iou.size and iou.max() >= min_iou:
        d, p = np.unravel_index(np.argmax(iou), iou.shape)
        kpts = [
            [float(pose_xy[p, j, 0]), float(pose_xy[p, j, 1]), float(pose_conf[p, j])]
            for j in range(pose_xy.shape[1])
        ]
        # NaN/inf would make /state invalid JSON: send such a point as unseen.
        matched[int(d)] = [k if _finite_keypoint(k) else [0.0, 0.0, 0.0] for k in kpts]
        iou[d, :] = 0.0
        iou[:, p] = 0.0
    return matched


AIM_MIN_KEYPOINT_CONF = 0.5
# Body part the servos aim at -> COCO keypoint indices averaged for it.
# "body" is the bounding-box center.
AIM_PARTS = {
    "body": (),
    "head": (0, 1, 2, 3, 4),      # nose, eyes, ears
    "shoulders": (5, 6),
    "hips": (11, 12),
    "hands": (9, 10),             # wrists
}


def resolve_device(device: str) -> str:
    """Resolve compute device: auto selects best available (cuda > mps > cpu)."""
    if device != "auto":
        return device
    if torch.cuda.is_available():
        return "cuda"
    if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
        return "mps"
    return "cpu"


@dataclass
class Detection:
    """Single detection with tracking and pose."""
    present: bool
    label: str
    kind: str  # 'person', 'object', 'animal'
    confidence: float
    track_id: int
    cx: float  # 0.0 - 1.0 (normalized by image width)
    cy: float  # 0.0 - 1.0 (normalized by image height)
    keypoints: Optional[List[List[float]]] = None  # 17 points [x, y, conf]
    bbox: Optional[List[float]] = None  # [x1, y1, x2, y2] normalized


def aim_point(det: Detection, part: str,
              min_conf: float = AIM_MIN_KEYPOINT_CONF) -> Tuple[float, float, str]:
    """Point to aim at on a detection: (cx, cy, part actually used).

    The confidence-weighted mean of the part's keypoints whose confidence is
    at least min_conf, clamped to [0, 1]. Falls back to the box center
    (part "body") when the part is "body", the detection has no keypoints,
    or none of the part's keypoints is confident enough.
    """
    if part not in AIM_PARTS:
        raise ValueError(f"Unknown aim part: {part!r}")
    kpts = det.keypoints
    if part == "body" or kpts is None:
        return det.cx, det.cy, "body"
    used = [kpts[i] for i in AIM_PARTS[part]
            if i < len(kpts) and _finite_keypoint(kpts[i]) and kpts[i][2] >= min_conf]
    total = sum(k[2] for k in used)
    if not used or total <= 0:
        return det.cx, det.cy, "body"
    cx = sum(k[0] * k[2] for k in used) / total
    cy = sum(k[1] * k[2] for k in used) / total
    return min(1.0, max(0.0, float(cx))), min(1.0, max(0.0, float(cy))), part


AIM_HOLD_S = 0.5  # How long an unsure part keeps its last confident offset


def _clamp01(v: float) -> float:
    return min(1.0, max(0.0, float(v)))


class AimHold:
    """Holds the primary target's aim offset briefly, relative to its box.

    When the aim part's keypoints drop below the confidence threshold, the
    aim keeps the part's last confident offset inside the bounding box for
    up to AIM_HOLD_S, instead of jumping to the box center. The hold is not
    renewed by unsure frames. One memory slot, for the primary target only;
    a change of track or aim part stops it from matching.
    """

    def __init__(self):
        # (track_id, part, dx, dy, t): offset from the box center in box widths/heights
        self._mem: Optional[Tuple[int, str, float, float, float]] = None

    def update(self, det: Optional[Detection], part: str,
               now: float) -> Optional[Tuple[float, float, str, bool]]:
        """(cx, cy, part used, held) for det, or None without a target."""
        if det is None:
            return None  # Keep the memory; it expires by time
        if part == "body":
            self._mem = None
            return det.cx, det.cy, "body", False
        px, py, used = aim_point(det, part)
        box = det.bbox
        w = h = 0.0
        if box is not None:
            w, h = box[2] - box[0], box[3] - box[1]
        box_ok = box is not None and w > 1e-6 and h > 1e-6
        if used == part:
            # A confident frame replaces the memory; without a usable box
            # there is no offset to keep, so drop the old one.
            self._mem = ((det.track_id, part, (px - det.cx) / w, (py - det.cy) / h, now)
                         if box_ok else None)
            return px, py, part, False
        mem = self._mem
        if (box_ok and mem is not None and mem[0] == det.track_id and mem[1] == part
                and 0.0 <= now - mem[4] <= AIM_HOLD_S):
            # A negative age (wall clock stepped back) ends the hold instead
            # of stretching it.
            _, _, dx, dy, _ = mem
            return _clamp01(det.cx + dx * w), _clamp01(det.cy + dy * h), part, True
        self._mem = None
        return det.cx, det.cy, "body", False


def _finite_keypoint(kp) -> bool:
    """A keypoint [x, y, conf] whose three values are finite numbers."""
    try:
        return all(math.isfinite(float(v)) for v in kp[:3]) and len(kp) >= 3
    except (TypeError, ValueError):
        return False


@dataclass
class FrameState:
    """Complete state of processed frame."""
    timestamp: float
    frame_width: int
    frame_height: int
    detections: List[Detection]
    primary_target: Optional[Detection] = None  # Selected tracking target
    fps: float = 0.0
    # Aim point from AimHold: (cx, cy, part used, held), and the aim part it
    # was computed for. Applied by _state_to_dict, never serialized raw.
    aim: Optional[Tuple[float, float, str, bool]] = None
    aim_for: Optional[str] = None


class VisionBridge:
    """Main bridge: capture -> YOLO -> Tracking -> HTTP."""

    def __init__(
        self,
        source: str = 0,
        model_det: str = "yolo11n.pt",
        model_pose: str = "yolo11n-pose.pt",
        conf_threshold: float = 0.5,
        iou_threshold: float = 0.45,
        device: str = "auto",
        host: str = "0.0.0.0",
        port: int = 8000,
        aim_part: str = "body",
    ):
        if aim_part not in AIM_PARTS:
            raise ValueError(f"Unknown aim part: {aim_part!r}")
        self.source = source
        self.model_det_path = model_det
        self.model_pose_path = model_pose
        self.conf_threshold = conf_threshold
        self.iou_threshold = iou_threshold
        self.device = resolve_device(device)
        self.host = host
        self.port = port

        # Models
        self.model_det: Optional[YOLO] = None
        self.model_pose: Optional[YOLO] = None

        # Video capture
        self.cap: Optional[cv2.VideoCapture] = None
        self.frame_width = 640
        self.frame_height = 480

        # Shared state
        self._state_lock = Lock()
        self._current_state: Optional[FrameState] = None
        self._latest_jpeg: Optional[bytes] = None
        self._running = False
        self._target_track_id: Optional[int] = None  # Manual lock-on
        self._aim_part = aim_part  # Body part primary_target aims at
        self._aim_hold = AimHold()  # Brief hold of the aim offset (capture thread)
        self._reconnect_delay = RECONNECT_DELAY_S

        # FPS
        self._fps_counter = 0
        self._fps_start = time.time()
        self._current_fps = 0.0

        # Flask app
        dashboard_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'dashboard')
        self.app = Flask(__name__, static_folder=dashboard_dir, static_url_path='/dashboard_static')
        self._setup_routes()

    def _setup_routes(self):
        @self.app.route("/state")
        def get_state():
            with self._state_lock:
                if self._current_state is None:
                    return jsonify({"error": "No frame processed yet"}), 503
                if time.time() - self._current_state.timestamp > STALE_AFTER_S:
                    return jsonify({"error": "Camera signal lost"}), 503
                return jsonify(self._state_to_dict(self._current_state))

        @self.app.route("/video_feed")
        def video_feed():
            # Restrict network video feed access to localhost by default
            remote_ip = request.remote_addr
            if remote_ip not in ("127.0.0.1", "::1", "localhost"):
                return jsonify({"error": "Video feed restricted to localhost"}), 403

            def stream():
                last = None
                while self._running:
                    with self._state_lock:
                        jpeg = self._latest_jpeg
                        stale = (self._current_state is None or time.time() - self._current_state.timestamp > STALE_AFTER_S)
                    if stale:
                        break
                    if jpeg is not None and jpeg is not last:
                        last = jpeg
                        yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n"
                    time.sleep(0.03)

            return Response(stream(), mimetype="multipart/x-mixed-replace; boundary=frame")

        @self.app.route("/target/<int:track_id>", methods=["POST"])
        def lock_target(track_id):
            with self._state_lock:
                self._target_track_id = track_id
                return jsonify({"locked": True, "track_id": track_id})

        @self.app.route("/target", methods=["DELETE"])
        def unlock_target():
            with self._state_lock:
                self._target_track_id = None
                return jsonify({"locked": False})

        @self.app.route("/aim")
        def get_aim():
            with self._state_lock:
                return jsonify({"aim_part": self._aim_part, "parts": list(AIM_PARTS)})

        @self.app.route("/aim/<part>", methods=["PUT"])
        def set_aim(part):
            if part not in AIM_PARTS:
                return jsonify({"error": "Unknown aim part", "parts": list(AIM_PARTS)}), 400
            with self._state_lock:
                self._aim_part = part
                return jsonify({"aim_part": part})

        @self.app.route("/health")
        def health():
            return jsonify({"status": "ok", "running": self._running})

        @self.app.route("/")
        def index():
            return jsonify({
                "name": "AI Vision Pan/Tilt Bridge",
                "version": "1.1.0",
                "endpoints": {
                    "state": "GET /state",
                    "video_feed": "GET /video_feed",
                    "lock_target": "POST /target/<track_id>",
                    "unlock_target": "DELETE /target",
                    "aim": "GET /aim",
                    "set_aim": "PUT /aim/<part>",
                    "health": "GET /health",
                    "dashboard": "GET /dashboard",
                }
            })

        @self.app.route("/dashboard")
        def dashboard():
            return send_from_directory(
                os.path.join(os.path.dirname(os.path.abspath(__file__)), 'dashboard'),
                'index.html'
            )

    def _state_to_dict(self, state: FrameState) -> Dict[str, Any]:
        # The stored state stays raw; the aim point is applied per response.
        primary = None
        if state.primary_target is not None:
            primary = asdict(state.primary_target)
            if state.aim is not None and state.aim_for == self._aim_part:
                aim = state.aim
            else:  # Part changed since the frame: stateless aim point, no hold
                aim = aim_point(state.primary_target, self._aim_part) + (False,)
            primary["cx"], primary["cy"], primary["aim"], primary["aim_held"] = aim
        return {
            "timestamp": state.timestamp,
            "frame_width": state.frame_width,
            "frame_height": state.frame_height,
            "fps": round(state.fps, 1),
            "locked_track_id": self._target_track_id,
            "aim_part": self._aim_part,
            "detections": [asdict(d) for d in state.detections],
            "primary_target": primary,
        }

    def load_models(self):
        """Load YOLO models (auto-download on first use)."""
        print(f"[INFO] Using device: {self.device}")
        print(f"[INFO] Loading detection model: {self.model_det_path}")
        self.model_det = YOLO(self.model_det_path)
        self.model_det.to(self.device)

        print(f"[INFO] Loading pose model: {self.model_pose_path}")
        self.model_pose = YOLO(self.model_pose_path)
        self.model_pose.to(self.device)

        # Warm-up
        dummy = np.zeros((self.frame_height, self.frame_width, 3), dtype=np.uint8)
        _ = self.model_det(dummy, verbose=False)
        _ = self.model_pose(dummy, verbose=False)
        print("[INFO] Models loaded and warmed up.")

    def open_source(self):
        """Open video source (webcam, file, RTSP)."""
        if isinstance(self.source, str) and self.source.isdigit():
            src = int(self.source)
        else:
            src = self.source

        self.cap = cv2.VideoCapture(src)
        if not self.cap.isOpened():
            raise RuntimeError(f"Could not open video source: {self.source}")

        # Try to set resolution
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.frame_width)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.frame_height)

        # Read actual resolution
        self.frame_width = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.frame_height = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        print(f"[INFO] Source opened: {self.frame_width}x{self.frame_height}")

    def _classify_kind(self, class_id: int, class_name: str) -> str:
        """Classify object type for the firmware."""
        person_classes = {"person"}
        animal_classes = {"bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe"}

        if class_name in person_classes:
            return "person"
        elif class_name in animal_classes:
            return "animal"
        return "object"

    def _select_primary_target(self, detections: List[Detection]) -> Optional[Detection]:
        """Select primary target: manual lock-on > most confident person > most confident detection."""
        if not detections:
            return None

        # 1. Active manual lock-on
        if self._target_track_id is not None:
            for d in detections:
                if d.track_id == self._target_track_id:
                    return d
            # Target lost - keep lock but return None
            return None

        # 2. Prioritize persons
        persons = [d for d in detections if d.kind == "person"]
        if persons:
            return max(persons, key=lambda d: d.confidence)

        # 3. Fallback: highest overall confidence
        return max(detections, key=lambda d: d.confidence)

    def process_frame(self, frame: np.ndarray) -> FrameState:
        """Process a frame: detection + pose + tracking."""
        timestamp = time.time()

        # Detection + Tracking (ByteTrack built-in)
        det_results = self.model_det.track(
            frame,
            conf=self.conf_threshold,
            iou=self.iou_threshold,
            persist=True,
            verbose=False,
            device=self.device,
        )[0]

        # Pose estimation
        pose_results = self.model_pose(
            frame,
            conf=self.conf_threshold,
            verbose=False,
            device=self.device,
        )[0]

        detections = []

        if det_results.boxes is not None and det_results.boxes.id is not None:
            boxes = det_results.boxes.xywhn.cpu().numpy()  # normalized cx, cy, w, h
            confidences = det_results.boxes.conf.cpu().numpy()
            class_ids = det_results.boxes.cls.cpu().numpy().astype(int)
            track_ids = det_results.boxes.id.cpu().numpy().astype(int)
            class_names = det_results.names

            # The pose model runs untracked, so its boxes carry no track ids.
            # Pair each pose with the person detection it overlaps most.
            keypoints_by_index = {}
            if (pose_results.keypoints is not None and pose_results.boxes is not None
                    and len(pose_results.boxes) > 0):
                person_mask = [class_names[c] == "person" for c in class_ids]
                keypoints_by_index = match_pose_keypoints(
                    det_results.boxes.xyxyn.cpu().numpy(),
                    pose_results.boxes.xyxyn.cpu().numpy(),
                    pose_results.keypoints.xyn.cpu().numpy(),
                    None if pose_results.keypoints.conf is None
                    else pose_results.keypoints.conf.cpu().numpy(),
                    person_mask=person_mask,
                )

            for i in range(len(boxes)):
                cx, cy, w, h = boxes[i]
                track_id = track_ids[i]
                conf = float(confidences[i])
                class_id = class_ids[i]
                label = class_names[class_id]
                kind = self._classify_kind(class_id, label)

                # Normalized bbox [x1, y1, x2, y2]
                x1 = max(0.0, cx - w/2)
                y1 = max(0.0, cy - h/2)
                x2 = min(1.0, cx + w/2)
                y2 = min(1.0, cy + h/2)

                kpts = keypoints_by_index.get(i)

                det = Detection(
                    present=True,
                    label=label,
                    kind=kind,
                    confidence=conf,
                    track_id=int(track_id),
                    cx=float(cx),
                    cy=float(cy),
                    keypoints=kpts,
                    bbox=[float(x1), float(y1), float(x2), float(y2)],
                )
                detections.append(det)

        part = self._aim_part  # Read once so aim and aim_for agree

        # If no detections, return empty state
        if not detections:
            # No target: nothing to aim at. The call is a no-op on purpose:
            # the memory is kept and simply expires by time.
            self._aim_hold.update(None, part, timestamp)
            return FrameState(
                timestamp=timestamp,
                frame_width=self.frame_width,
                frame_height=self.frame_height,
                detections=[],
                primary_target=None,
                fps=self._current_fps,
                aim_for=part,
            )

        primary = self._select_primary_target(detections)
        aim = self._aim_hold.update(primary, part, timestamp)

        return FrameState(
            timestamp=timestamp,
            frame_width=self.frame_width,
            frame_height=self.frame_height,
            detections=detections,
            primary_target=primary,
            fps=self._current_fps,
            aim=aim,
            aim_for=part,
        )

    def _update_fps(self):
        self._fps_counter += 1
        elapsed = time.time() - self._fps_start
        if elapsed >= 1.0:
            self._current_fps = self._fps_counter / elapsed
            self._fps_counter = 0
            self._fps_start = time.time()

    def run_loop(self):
        """Main capture and processing loop."""
        self._running = True
        print(f"[INFO] Starting processing loop at {self.host}:{self.port}")

        # Whatever ends the loop (stop(), a file that yields no frames or an
        # unhandled processing error, which propagates and is printed by the
        # thread), GET /health must then report it as stopped.
        try:
            rewound = False
            while self._running:
                ret, frame = self.cap.read()
                if not ret:
                    print("[WARN] End of stream or read error")
                    if self._is_file_source():
                        if rewound:
                            print("[ERROR] Video file yields no frames, stopping.")
                            break
                        # Video file - restart from the first frame
                        self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        rewound = True
                        continue
                    # Webcam or stream - reopen it instead of giving up
                    if not self._reconnect():
                        break
                    continue
                rewound = False
                self._reconnect_delay = RECONNECT_DELAY_S

                self._update_fps()
                state = self.process_frame(frame)

                ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
                with self._state_lock:
                    self._current_state = state
                    if ok:
                        self._latest_jpeg = buf.tobytes()

                # Small sleep to avoid CPU saturation
                time.sleep(0.001)
        finally:
            self._running = False
            print("[INFO] Processing loop finished.")

    def _is_file_source(self) -> bool:
        """True for a video file; False for a webcam index or a stream URL."""
        source = str(self.source)
        return not source.isdigit() and "://" not in source

    def _reconnect(self) -> bool:
        """Reopen a lost webcam or stream, waiting before each attempt.

        The wait doubles after every attempt (up to RECONNECT_MAX_DELAY_S)
        and is reset once a frame is read, so a camera that opens but yields
        no frames is not hammered. Returns True once the source is open
        again, False if the bridge was stopped first. While it retries,
        GET /state answers 503 as usual.
        """
        while self._running:
            print(f"[WARN] Reopening video source in {self._reconnect_delay:.1f}s")
            time.sleep(self._reconnect_delay)
            self._reconnect_delay = min(self._reconnect_delay * 2, RECONNECT_MAX_DELAY_S)
            if not self._running:
                break
            if self.cap is not None:
                self.cap.release()
            try:
                self.open_source()
                print("[INFO] Video source reopened.")
                return True
            except RuntimeError as e:
                print(f"[WARN] {e}")
        return False

    def start(self):
        """Start bridge: load models, open source, start threads."""
        self.load_models()
        self.open_source()

        # Processing thread
        proc_thread = Thread(target=self.run_loop, daemon=True)
        proc_thread.start()

        # Flask server (blocking)
        try:
            self.app.run(host=self.host, port=self.port, threaded=True, use_reloader=False)
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()

    def stop(self):
        """Stop everything gracefully."""
        self._running = False
        if self.cap:
            self.cap.release()
        print("[INFO] Bridge stopped.")


def parse_args():
    parser = argparse.ArgumentParser(description="AI Vision Pan/Tilt Bridge")
    parser.add_argument("--source", default="0", help="Video source: 0 (webcam), file, or RTSP")
    parser.add_argument("--model-det", default="yolo11n.pt", help="YOLO detection model")
    parser.add_argument("--model-pose", default="yolo11n-pose.pt", help="YOLO pose model")
    parser.add_argument("--conf", type=float, default=0.5, help="Confidence threshold")
    parser.add_argument("--iou", type=float, default=0.45, help="IoU threshold for NMS")
    parser.add_argument("--device", default="auto", help="Device: auto, cpu, cuda, mps")
    parser.add_argument("--host", default="0.0.0.0", help="HTTP server host")
    parser.add_argument("--port", type=int, default=8000, help="HTTP server port")
    parser.add_argument("--aim", choices=list(AIM_PARTS), default="body",
                        help="Body part to aim at (pose keypoints; falls back to the box center)")
    return parser.parse_args()


def main():
    args = parse_args()

    # Handle numeric source
    source = args.source
    if str(source).isdigit():
        source = int(source)

    bridge = VisionBridge(
        source=source,
        model_det=args.model_det,
        model_pose=args.model_pose,
        conf_threshold=args.conf,
        iou_threshold=args.iou,
        device=args.device,
        host=args.host,
        port=args.port,
        aim_part=args.aim,
    )

    # Signal handling
    def signal_handler(sig, frame):
        print("\n[INFO] Interrupt signal received.")
        bridge.stop()
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    try:
        bridge.start()
    except Exception as e:
        print(f"[ERROR] {e}")
        bridge.stop()
        sys.exit(1)


if __name__ == "__main__":
    main()