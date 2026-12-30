# Study Notes - AI Vision Pan/Tilt

## Project files

File layout for studying and developing the AI Vision Pan/Tilt project:

```
ai-vision-pan-tilt/
├── vision_bridge.py      # Main Python server
├── dashboard/index.html  # Web dashboard served at /dashboard
├── sketch.ino            # ESP32 firmware (Arduino C++)
├── pid_controller.h      # PID controller used by the firmware
├── target_loss.h         # Target loss/recovery logic used by the firmware
├── calibration.h         # Servo calibration sweep used by the firmware
├── diagram.json          # Wokwi circuit (JSON)
├── libraries.txt         # Required Arduino libraries
├── requirements.txt      # Python dependencies
├── test_validation.py    # Quick validation tests
├── test_*.py             # pytest suites (API and dashboard)
├── README.md             # Quick start guide
└── docs/
    ├── architecture.md   # Detailed architecture
    ├── api.md            # HTTP API reference
    ├── calibration.md    # Calibration guide
    ├── pid-control.md    # PID servo control: design and tuning
    └── study-guide.py    # Modular study guide
```

## Getting started

### 1. Install the Python dependencies
```bash
cd ai-vision-pan-tilt
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Run the validation tests
```bash
python test_validation.py
# Expected result: All tests passed! ✓
```

### 3. Run in demo mode (no camera)
On the ESP32 (Wokwi or real hardware), set:
```cpp
#define DEMO_MODE 1
```

The system then generates synthetic targets moving in a figure-8, which is useful for a first test.

### 4. Run with a real camera
```bash
python vision_bridge.py --source 0
```

The webcam starts capturing. Open `http://localhost:8000/state` to see the JSON, or `http://localhost:8000/dashboard` for the dashboard.

## Modular study guide

The file `docs/study-guide.py` has 6 modules:

| Module | Focus | Estimated time |
|--------|-------|----------------|
| 1 | Computer vision (OpenCV, YOLO) | 45 min |
| 2 | Tracking (ByteTrack) | 30 min |
| 3 | HTTP + JSON (Flask) | 45 min |
| 4 | Servo control | 30 min |
| 5 | ESP32 integration | 60 min |
| 6 | Advanced topics (PID) | 45 min |

Run the guide:
```bash
python docs/study-guide.py
```

## HTTP endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/state` | GET | Current state with detections |
| `/video_feed` | GET | MJPEG video stream (localhost only) |
| `/target/<id>` | POST | Lock onto a specific target |
| `/target` | DELETE | Release the lock |
| `/aim` | GET | Current aim part |
| `/aim/<part>` | PUT | Aim at body, head, shoulders, hips or hands |
| `/health` | GET | Health check |
| `/dashboard` | GET | Web dashboard |

## Usage examples

### Send a manual lock command
```bash
curl -X POST http://localhost:8000/target/1
```

### Aim at a body part
`primary_target.cx`/`cy` is the box center by default. Start the bridge with `--aim head` (or `shoulders`, `hips`, `hands`), use the dashboard's "Aim at" selector, or call `PUT /aim/<part>`, and the bridge aims at the confidence-weighted mean of that part's pose keypoints instead (only keypoints with confidence >= 0.5). If none qualifies, e.g. the head is turned away or the target is not a person, it falls back to the box center and `primary_target.aim` says `body`.
```bash
curl -X PUT http://localhost:8000/aim/head
```

### Pretty-print the JSON for inspection
```bash
curl http://localhost:8000/state | python -m json.tool
```

## Recommended next steps

1. **Multi-target selection** - the dashboard lists every tracked detection with a Lock/Unlock button, and clicking a target's box on the video locks it (clicking the locked box unlocks)
2. **Manual lock-on** - follow a specific target permanently
3. **PID control** - done: each servo axis has a PID controller (`pid_controller.h`, `USE_PID` in `sketch.ino`); next, tune the gains on real servos with `docs/pid-control.md`
4. **Hands-on calibration** - see `docs/calibration.md`
5. **Real-time dashboard** - a polling dashboard now exists at `/dashboard`; a WebSocket + Vue.js version was the original idea

## License

MIT - see [LICENSE](LICENSE). Third-party licenses are listed in the [README](README.md#license).
