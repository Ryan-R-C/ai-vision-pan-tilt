# AI Vision Pan/Tilt

![AI Vision Pan/Tilt architecture: a camera feeds the computer (YOLO11n, YOLO11n-pose, ByteTrack, Flask), which sends normalized coordinates over HTTP/JSON to an ESP32 that drives two servos, an OLED display and status LEDs](docs/assets/cover.png)

A computer vision project that tracks people and objects with YOLO + pose estimation + ByteTrack on a local computer, then serves normalized coordinates over HTTP/JSON to an ESP32 that drives a pan/tilt servo mechanism (simulated in [Wokwi](https://wokwi.com)).

**Status:** working prototype for study. The Python vision bridge, its web dashboard and the ESP32 firmware (with a standalone demo mode) are in place; see the [roadmap](#roadmap) for what is still open.

## Architecture

```
┌─────────────────────────────────────┐     HTTP/JSON      ┌───────────────────────┐
│        COMPUTER (local AI)          │ ◄────────────────► │     WOKWI (ESP32)     │
├─────────────────────────────────────┤   port 8000        ├───────────────────────┤
│  Python + OpenCV + Ultralytics YOLO │                    │  Arduino C++          │
│  • YOLO11n - detection + tracking   │  GET /state        │  • 2x servo (pan/tilt)│
│  • YOLO11n-pose - 17 keypoints      │  {cx, cy, track_id,│  • SSD1306 OLED       │
│  • ByteTrack - persistent IDs       │   confidence, ...} │  • 3x status LEDs     │
│  • Flask HTTP server + dashboard    │                    │  • PID + servo limits │
└─────────────────────────────────────┘                    └───────────────────────┘
```

![What the ESP32 does every 100 ms: it reads the target with GET /state (500 ms timeout), turns it into angles (pan = 90 + (cx - 0.5) x 110, tilt = 90 + (0.5 - cy) x 80), runs a PID per axis (Kp 8, Ki 1.5, Kd 0.1, up to 120 deg/s), clamps to pan 20-160 and tilt 30-150 and moves the servos; after 2 s without a target it holds the last angle for 3 s, then returns to center at 30 deg/s, and the LEDs show each state](docs/assets/firmware.png)

## Stack

- **Vision bridge** (`vision_bridge.py`): Python 3.10+ (CI tests 3.10 and 3.12; `.python-version` pins 3.12), OpenCV, Ultralytics YOLO11 (PyTorch), Flask.
- **Dashboard** (`dashboard/index.html`): a single static HTML page with inline JavaScript, served by the bridge. It polls `/state` and shows the MJPEG `/video_feed`.
- **Firmware** (`sketch.ino`, `pid_controller.h`, `target_loss.h`, `calibration.h`): Arduino C++ for the ESP32 with ESP32Servo, Adafruit SSD1306/GFX and ArduinoJson; circuit in `diagram.json`, libraries in `libraries.txt`. Each servo axis is driven by a PID controller ([docs/pid-control.md](docs/pid-control.md)). When the target is lost the servos hold, then return to center ([target loss and recovery](docs/architecture.md#target-loss-and-recovery)). `CALIBRATION_MODE 1` runs a servo sweep for checking the centers and limits on a real rig ([docs/calibration.md](docs/calibration.md)).

## Quick start

### Prerequisites

- Python 3.10+
- A Wokwi account (for the ESP32 simulation), or Arduino IDE / VS Code + PlatformIO for real hardware
- Node.js (optional, only for the dashboard tests; they are skipped without it)

### 1. Python environment

```bash
cd ai-vision-pan-tilt
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

See [PYTHON_SETUP.md](PYTHON_SETUP.md) for more detail.

### 2. Run the vision bridge (computer side)

```bash
# Webcam (default camera)
python vision_bridge.py --source 0

# Video file
python vision_bridge.py --source video.mp4

# RTSP stream
python vision_bridge.py --source rtsp://user:pass@ip:554/stream

# Aim at the head instead of the box center (also: shoulders, hips, hands)
python vision_bridge.py --source 0 --aim head
```

`--aim` picks the body part the servos follow: `primary_target.cx`/`cy` in `/state` become the confidence-weighted mean of that part's pose keypoints, with a fallback to the box center when they are missing or unsure; a part that turns unsure keeps its last offset inside the box for up to 0.5 s first (details in [docs/api.md](docs/api.md#get-aim)).

On first run Ultralytics downloads the `yolo11n.pt` and `yolo11n-pose.pt` weights (they are git-ignored).

The server listens on `http://localhost:8000`:

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/` | GET | Service name, version and endpoint list |
| `/state` | GET | Current tracking state (JSON). Returns `503` before the first frame and when the camera signal has been lost (no new frame for 2 s) |
| `/video_feed` | GET | MJPEG stream of the camera frames, without boxes drawn (localhost only, otherwise `403`) |
| `/target/<track_id>` | POST | Lock onto a specific track ID |
| `/target` | DELETE | Release the lock (back to automatic selection) |
| `/aim` | GET | Current aim part and the parts that can be chosen |
| `/aim/<part>` | PUT | Aim at `body`, `head`, `shoulders`, `hips` or `hands` (`400` for anything else) |
| `/health` | GET | Health check |
| `/dashboard` | GET | Web dashboard |

Full reference: [docs/api.md](docs/api.md).

### 3. Open the dashboard

With the bridge running, open <http://localhost:8000/dashboard>. It shows the live video, the detections and the primary target, and lets you lock or release a target, from the detection list or by clicking the target's box on the video (click the locked box to release it). Its "Aim at" selector switches the aim part (`PUT /aim/<part>`), and the target card shows the part in use. When the camera signal drops it clears the stale view and reopens the video stream once frames come back.

### 4. ESP32 simulation (Wokwi)

1. Open a new [Wokwi ESP32 project](https://wokwi.com/projects/new/esp32).
2. Copy `sketch.ino`, `diagram.json` and `libraries.txt` into the project, and add `pid_controller.h`, `target_loss.h` and `calibration.h` as new files (the sketch does not compile without them).
3. Keep `#define DEMO_MODE 1` for a standalone simulation. With `#define DEMO_SIMULATE_LOSS 1` the synthetic target disappears for 9 s of every 20 s, so you can watch the hold and the return to center.
4. Press **Play**: the servos follow a synthetic target moving in a figure-8.

![Circuit in Wokwi, from diagram.json: the ESP32 DevKitC v4 drives the pan servo on GPIO 18 and the tilt servo on GPIO 19, the SSD1306 OLED over I2C on GPIO 21 (SDA) and 22 (SCL), and the green, yellow and red LEDs on GPIO 25, 26 and 27 through 220 ohm resistors](docs/assets/circuit.png)

### 5. Integration (real tracking → virtual ESP32)

**Requires the Wokwi Private IoT Gateway (paid plan).**

Change in `sketch.ino`:

```cpp
#define DEMO_MODE 0
```

The ESP32 joins the `Wokwi-GUEST` Wi-Fi and polls `http://host.wokwi.internal:8000/state`.

## Running the tests

CI (`.github/workflows/tests.yml`) runs on every push and pull request with Python 3.10 and 3.12:

```bash
pip install -r requirements.txt pytest
pytest
```

`test_dashboard_signal_loss.py` runs the dashboard's script in Node and is skipped when `node` is not installed. `test_pid_controller.py` compiles the firmware's PID controller with the host C++ compiler, `test_target_loss.py` does the same for its target loss/recovery logic (`target_loss.h`), and `test_calibration.py` for its servo calibration sweep (`calibration.h`); their compiled tests are skipped when neither `g++` nor `c++` is installed. The firmware itself is compiled for the ESP32 by `.github/workflows/firmware.yml`. The validation checks can also be run on their own (pytest must be installed):

```bash
python test_validation.py   # Expected: All tests passed! ✓
```

`python tools/check.py` runs ruff (errors only, as `lint.yml`) and then pytest, and stops at the first failure; it needs ruff installed (`pip install ruff`).

## Project layout

```
ai-vision-pan-tilt/
├── vision_bridge.py               # Python server (YOLO + ByteTrack + Flask)
├── dashboard/index.html           # Web dashboard served at /dashboard
├── sketch.ino                     # ESP32 firmware
├── pid_controller.h               # PID controller used by the firmware
├── target_loss.h                  # Target loss/recovery logic used by the firmware
├── calibration.h                  # Servo calibration sweep used by the firmware
├── diagram.json                   # Wokwi circuit
├── libraries.txt                  # Arduino libraries (Wokwi)
├── requirements.txt               # Python dependencies
├── test_vision_bridge.py          # Flask API tests (pytest)
├── test_api_docs.py               # docs/api.md and test-file lists kept in step with the code (pytest)
├── test_camera_reconnect.py       # Capture loop: reconnect to a lost source, loop a video file (pytest)
├── test_pose_keypoints.py         # Pose keypoints paired with the matching detection (pytest)
├── test_dashboard_signal_loss.py  # Dashboard signal-loss tests (pytest + Node)
├── test_dashboard_targets.py      # Dashboard multi-target list tests (pytest + Node)
├── test_dashboard_aim.py          # Dashboard aim selector tests (pytest + Node)
├── test_dashboard_click_to_lock.py # Dashboard click-to-lock on the video (pytest + Node)
├── test_dashboard_remote_viewer.py # Dashboard opened from another machine (pytest + Node)
├── test_aim_point.py              # Aim point from pose keypoints (pytest)
├── test_aim_hold.py               # Brief hold of the aim offset when keypoints are unsure (pytest)
├── test_validation.py             # Quick logic checks (coordinates, JSON, smoothing, limits)
├── test_pid_controller.py         # PID controller tests (pytest + g++)
├── test_pid_controller.cpp        # Host harness for the PID tests
├── test_target_loss.py            # Target loss/recovery tests (pytest + g++)
├── test_target_loss.cpp           # Host harness for the target loss tests
├── test_calibration.py            # Calibration sweep tests (pytest + g++)
├── test_calibration.cpp           # Host harness for the calibration tests
├── test_trama_config.py           # Trama config: check command without a shell, code paths (pytest)
├── test_spec_hashes.py            # Trama spec index: hashes match the rule files (pytest)
├── tools/check.py                 # Project check: ruff (errors only) then pytest
├── PYTHON_SETUP.md                # Python environment notes
├── STUDY_NOTES.md                 # Study notes and getting started
├── .github/workflows/             # CI: tests.yml, firmware.yml, lint.yml
└── docs/
    ├── architecture.md            # Detailed architecture
    ├── api.md                     # HTTP API reference
    ├── calibration.md             # Servo/camera calibration guide
    ├── pid-control.md             # PID servo control: design and tuning
    └── study-guide.py             # Modular study guide (python docs/study-guide.py)
```

## Configuration

### Vision bridge (Python)

| Argument | Default | Description |
|----------|---------|-------------|
| `--source` | `0` | Video source (webcam index, file, RTSP URL) |
| `--model-det` | `yolo11n.pt` | Detection model |
| `--model-pose` | `yolo11n-pose.pt` | Pose estimation model |
| `--conf` | `0.5` | Confidence threshold |
| `--iou` | `0.45` | IoU threshold for NMS |
| `--device` | `auto` | Device: auto/cpu/cuda/mps |
| `--host` | `0.0.0.0` | HTTP server host |
| `--port` | `8000` | HTTP server port |

### ESP32 firmware

Key defines in `sketch.ino`:

```cpp
#define DEMO_MODE 1           // 1 = synthetic target, 0 = HTTP
#define PAN_MIN 20            // Servo limits (degrees)
#define PAN_MAX 160
#define TILT_MIN 30
#define TILT_MAX 150
#define PAN_CENTER 90          // Center trims (degrees): where the camera looks straight ahead
#define TILT_CENTER 90
#define USE_PID 1             // 1 = PID servo control, 0 = smoothing below
#define PID_KP 8.0            // (deg/s) per deg of error
#define PID_KI 1.5            // (deg/s) per (deg*s) of accumulated error
#define PID_KD 0.1            // (deg/s) per (deg/s) of angle change
#define PID_MAX_SPEED 120.0   // Servo speed limit (deg/s)
#define PID_MAX_DT 0.1        // Longest PID time step (s)
#define LOST_AFTER_MS 2000    // Target lost after this long without a sample (ms)
#define LOST_HOLD_MS 3000     // Then hold the last angle this long (ms)
#define RETURN_SPEED 30.0     // Then return to center at this speed (deg/s)
#define DEMO_SIMULATE_LOSS 1  // Demo: hide the target DEMO_LOSS_MS of every DEMO_CYCLE_MS
#define DEMO_CYCLE_MS 20000   // Demo loss cycle (ms)
#define DEMO_LOSS_MS 9000     // Demo target missing per cycle (ms)
#define CALIBRATION_MODE 0    // 1 = servo sweep on boot, no tracking
#define CAL_HOLD_MS 8000      // Sweep: ms per pose, including the move
#define CAL_SPEED 30.0        // Sweep: ramp speed between poses (deg/s)
#define SMOOTHING_FACTOR 0.15 // USE_PID 0: interpolation (lower = smoother)
#define DEADZONE 0.5          // USE_PID 0: ignore tiny movements
#define POLL_INTERVAL 100     // HTTP poll interval (ms)
```

Pins: pan servo GPIO 18, tilt servo GPIO 19, OLED SDA/SCL GPIO 21/22.

## Coordinate system

The Python side outputs **normalized coordinates** (0.0–1.0):

- `cx`: 0.0 = left edge, 1.0 = right edge
- `cy`: 0.0 = top edge, 1.0 = bottom edge
- Center = (0.5, 0.5)

The ESP32 converts them to servo angles:

```cpp
pan  = 90 + (cx - 0.5) * 110;  // 110° horizontal FOV
tilt = 90 + (0.5 - cy) * 80;   // 80° vertical FOV (inverted Y)
```

## Target selection

1. **Manual lock** (`POST /target/<id>`) has the highest priority. If the locked track disappears, the lock is kept, `primary_target` is `null` and `locked_track_id` stays set until the lock is released.
2. Otherwise, the **highest-confidence person**.
3. Otherwise, the **highest-confidence detection** of any class.

## LED indicators (ESP32)

| LED | Color | Meaning |
|-----|-------|---------|
| GPIO 25 | Green | Solid tracking (confidence > 0.6) |
| GPIO 26 | Yellow | Weak tracking (target present, low confidence) |
| GPIO 27 | Red | No target / error |

## Roadmap

- [x] Real-time visualization dashboard
- [x] Manual target lock via the web dashboard (detection list or click a box on the video)
- [x] Multi-target selection UI (detection list in the dashboard: lock or unlock any tracked target)
- [x] Keypoint-based tracking (follow a specific body part: `--aim` or the dashboard's "Aim at" selector)
- [x] PID controller for smoother physical movement (see [docs/pid-control.md](docs/pid-control.md))
- [x] Target loss/recovery simulation (hold, then return to center; simulated in demo mode, see [docs/architecture.md](docs/architecture.md#target-loss-and-recovery))
- [ ] Calibration routine for physical hardware (servo sweep `CALIBRATION_MODE` and guide in place; not yet run on a physical rig, see [docs/calibration.md](docs/calibration.md))

## Documentation

- [docs/architecture.md](docs/architecture.md): components and data flow
- [docs/api.md](docs/api.md): HTTP API
- [docs/calibration.md](docs/calibration.md): calibration
- [docs/pid-control.md](docs/pid-control.md): PID control
- [STUDY_NOTES.md](STUDY_NOTES.md) and `python docs/study-guide.py`: study path
- [docs/spec/rules.md](docs/spec/rules.md): the rules every change keeps (RN-001 to RN-009)
- [AGENTS.md](AGENTS.md): notes for coding agents and contributors

## License

The code in this repository is released under the [MIT License](LICENSE), Copyright (c) 2026 Ryan Costa.

Third-party software it depends on keeps its own license:

| Component | Used for | License |
|-----------|----------|---------|
| [Ultralytics](https://github.com/ultralytics/ultralytics) and the YOLO11 weights (`yolo11n.pt`, `yolo11n-pose.pt`) | Detection, pose, ByteTrack tracking | AGPL-3.0 (or an Ultralytics Enterprise license) |
| PyTorch | Model runtime (pulled in by Ultralytics) | BSD-3-Clause |
| OpenCV (`opencv-python`) | Video capture and image processing | Apache-2.0 |
| Flask | HTTP server | BSD-3-Clause |
| NumPy | Numerical operations | BSD-3-Clause |
| Requests | HTTP client | Apache-2.0 |
| python-dotenv | Environment variables | BSD-3-Clause |
| pySerial | Serial communication | BSD-3-Clause |
| ESP32Servo | Servo control (firmware) | LGPL-2.1 |
| Adafruit SSD1306, Adafruit GFX Library | OLED display (firmware) | BSD |
| ArduinoJson | JSON parsing (firmware) | MIT |

**Note:** Ultralytics YOLO and its models are AGPL-3.0. Distributing or offering this project as a network service together with them brings AGPL-3.0 obligations; for closed-source or commercial products, obtain an Ultralytics Enterprise license or use alternative models.
