# AI Vision Pan/Tilt

A computer vision project that tracks people/objects using YOLO + Pose Estimation + ByteTrack on a local computer, then sends normalized coordinates via HTTP/JSON to an ESP32 controlling a pan/tilt servo mechanism (simulated on Wokwi).

## Architecture

```
┌─────────────────────────────────────┐     HTTP/JSON      ┌─────────────────────┐
│        COMPUTER (Local AI)          │ ◄─────────────────► │    WOKWI (ESP32)    │
├─────────────────────────────────────┤   port 8000        ├─────────────────────┤
│  Python + OpenCV + Ultralytics YOLO │                    │  Arduino C++        │
│  • YOLO11n - Detection + Tracking   │  /state endpoint   │  • 2x Servo (Pan/Tilt)│
│  • YOLO11n-pose - 17 Keypoints      │  {cx, cy, track_id,│  • SSD1306 OLED     │
│  • ByteTrack - Persistent IDs       │   confidence, ...} │  • 3x Status LEDs   │
│  • Flask HTTP Server                │                    │  • Smoothing + Limits│
└─────────────────────────────────────┘                    └─────────────────────┘
```

## Quick Start

### Prerequisites
- Python 3.10+
- Arduino IDE or VS Code + PlatformIO
- Wokwi account (for ESP32 simulation)

### 1. Python Environment
```bash
cd ai-vision-pan-tilt
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Run Vision Bridge (Computer Side)
```bash
# Webcam (default camera)
python vision_bridge.py --source 0

# Video file
python vision_bridge.py --source video.mp4

# RTSP stream
python vision_bridge.py --source rtsp://user:pass@ip:554/stream
```

The server starts at `http://localhost:8000` with endpoints:
- `GET /state` - Current tracking state (JSON)
- `POST /target/<track_id>` - Lock onto specific target
- `DELETE /target` - Release lock
- `GET /health` - Health check

### 3. ESP32 Simulation (Wokwi)
1. Open [Wokwi ESP32](https://wokwi.com/projects/new/esp32)
2. Copy `sketch.ino`, `diagram.json`, `libraries.txt` into the project
3. Keep `DEMO_MODE = 1` for standalone simulation
4. Press **Play** - servos move in a figure-8 pattern

### 4. Integration (Real Tracking → Virtual ESP32)
**Requires Wokwi Private IoT Gateway (paid plan)**

Change in `sketch.ino`:
```cpp
#define DEMO_MODE 0
```

The ESP32 will fetch from `http://host.wokwi.internal:8000/state`

## Project Structure

```
ai-vision-pan-tilt/
├── vision_bridge.py      # Main Python server (YOLO + Flask)
├── sketch.ino            # ESP32 firmware
├── diagram.json          # Wokwi circuit definition
├── libraries.txt         # Arduino dependencies
├── requirements.txt      # Python dependencies
├── README.md             # This file
└── docs/
    ├── architecture.md   # Detailed architecture
    ├── api.md            # HTTP API reference
    ├── calibration.md    # Servo/camera calibration guide
    └── pid-control.md    # PID controller implementation
```

## Configuration

### Vision Bridge (Python)
| Argument | Default | Description |
|----------|---------|-------------|
| `--source` | `0` | Video source (webcam index, file, RTSP) |
| `--model-det` | `yolo11n.pt` | Detection model |
| `--model-pose` | `yolo11n-pose.pt` | Pose estimation model |
| `--conf` | `0.5` | Confidence threshold |
| `--iou` | `0.45` | IoU threshold for NMS |
| `--device` | `auto` | Device: auto/cpu/cuda/mps |
| `--host` | `0.0.0.0` | HTTP server host |
| `--port` | `8000` | HTTP server port |

### ESP32 Firmware
Key defines in `sketch.ino`:
```cpp
#define DEMO_MODE 1           // 1 = synthetic target, 0 = HTTP
#define PAN_MIN 20            // Servo limits (degrees)
#define PAN_MAX 160
#define TILT_MIN 30
#define TILT_MAX 150
#define SMOOTHING_FACTOR 0.15 // Interpolation (lower = smoother)
#define DEADZONE 0.5          // Ignore tiny movements
#define POLL_INTERVAL 100     // HTTP poll interval (ms)
```

## Coordinate System

The Python side outputs **normalized coordinates** (0.0–1.0):
- `cx`: 0.0 = left edge, 1.0 = right edge
- `cy`: 0.0 = top edge, 1.0 = bottom edge
- Center = (0.5, 0.5)

ESP32 converts to servo angles:
```cpp
pan  = 90 + (cx - 0.5) * 110;  // 110° horizontal FOV
tilt = 90 + (0.5 - cy) * 80;   // 80° vertical FOV (inverted Y)
```

## Target Selection Logic

1. **Manual lock** (`POST /target/<id>`) - highest priority
2. **Largest person** by confidence
3. **Highest confidence** detection overall

## LED Indicators (ESP32)

| LED | Color | Meaning |
|-----|-------|---------|
| GPIO 25 | Green | Solid tracking (confidence > 0.6) |
| GPIO 26 | Yellow | Weak tracking (target present, low confidence) |
| GPIO 27 | Red | No target / error |

## Next Steps / Roadmap

- [ ] Multi-target selection UI
- [ ] Manual target lock via web dashboard
- [ ] Keypoint-based tracking (follow specific body part)
- [ ] PID controller for smoother physical movement
- [ ] Real-time visualization dashboard
- [ ] Target loss/recovery simulation
- [ ] Calibration routine for physical hardware

## License

MIT License - see LICENSE file.

**Note:** YOLO models from Ultralytics are AGPL-3.0. For commercial products, obtain an Ultralytics Enterprise license or use alternative models.