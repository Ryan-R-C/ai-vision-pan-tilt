# Architecture Documentation

## System Overview

The AI Vision Pan/Tilt system consists of two independent components communicating via HTTP/JSON:

1. **Vision Bridge (Python)** - Runs on host computer, performs computer vision
2. **ESP32 Firmware (C++)** - Runs on microcontroller (or Wokwi simulator), controls servos

## Vision Bridge Components

### Detection Pipeline
```
Frame Capture → YOLO11n Detection → ByteTrack Tracking → YOLO11n-pose → Normalize → HTTP API
```

**Frame Capture**
- OpenCV `VideoCapture` supports webcam, video files, RTSP streams
- Configurable resolution (default 640x480)

**YOLO11n Detection**
- Ultralytics YOLO11 nano model (~6MB)
- Detects 80 COCO classes
- Built-in ByteTrack for persistent track IDs across frames

**YOLO11n-pose**
- 17 COCO keypoints (nose, eyes, ears, shoulders, elbows, wrists, hips, knees, ankles)
- Normalized coordinates (0.0-1.0) relative to image dimensions

**Coordinate Normalization**
- All outputs normalized to 0.0-1.0 range
- `cx, cy` = center of bounding box
- `bbox` = [x1, y1, x2, y2] corners
- `keypoints` = 17x [x, y, confidence]

### HTTP API (Flask)
- **GET /state** - Current frame state with all detections + primary target
- **POST /target/<id>** - Lock onto specific track_id
- **DELETE /target** - Release lock, return to auto-selection
- **GET /health** - Liveness probe
- **GET /** - API info

### Target Selection Priority
1. Manual lock (via POST /target)
2. Person class with highest confidence
3. Any class with highest confidence

## ESP32 Firmware Components

### Servo Control
- **Pan (GPIO 18)**: Horizontal rotation, 20°-160°
- **Tilt (GPIO 19)**: Vertical rotation, 30°-150°
- Center position: 90°, 90°
- PID control per axis (`pid_controller.h`, `USE_PID 1`): the PID outputs a speed (deg/s, limited to `PID_MAX_SPEED`) that is integrated into the commanded angle; see [pid-control.md](pid-control.md)
- With `USE_PID 0`: smoothing via linear interpolation (lerp) with configurable factor, and a deadzone that prevents micro-jitter

### Coordinate → Angle Mapping
```
pan  = PAN_CENTER  + (cx - 0.5) * PAN_FOV
tilt = TILT_CENTER + (0.5 - cy) * TILT_FOV
```
- `PAN_FOV = 110°` (effective horizontal FOV)
- `TILT_FOV = 80°` (effective vertical FOV)
- Y-axis inverted: image top (cy=0) → tilt up (>90°)

### Status Indicators
- **OLED (SSD1306 128x64)**: Mode, tracking status, servo angles, stats
- **3 LEDs**: Green (tracking OK), Yellow (weak), Red (lost/error)

### Communication Modes
- **DEMO_MODE=1**: Synthetic figure-8 target, no network needed
- **DEMO_MODE=0**: HTTP polling to `host.wokwi.internal:8000/state`
- Requires Wokwi Private IoT Gateway for localhost access

## Data Flow

```
┌──────────────┐     ┌──────────────┐     ┌──────────────┐
│   Camera     │────►│  YOLO Detect │────►│  ByteTrack   │
│  (OpenCV)    │     │  + Pose Est  │     │  (Track IDs) │
└──────────────┘     └──────────────┘     └──────┬───────┘
                                                  │
                    ┌──────────────┐              │
                    │  Normalize   │◄─────────────┘
                    │  (0.0-1.0)   │
                    └──────┬───────┘
                           │
                    ┌──────▼───────┐     HTTP/JSON      ┌──────────────┐
                    │  Flask API   │───────────────────►│   ESP32      │
                    │  /state      │   (poll 100ms)     │  (Servos)    │
                    └──────────────┘                    └──────────────┘
```

## Threading Model (Python)

- **Main thread**: Flask HTTP server (handles requests)
- **Worker thread**: Continuous frame capture + inference loop
- **Shared state**: Protected by `threading.Lock`
- **Frame rate**: ~15-30 FPS depending on hardware

## Deployment Considerations

### Local Development
- Python runs on host, Wokwi runs in browser
- DEMO_MODE=1 for independent testing
- Integration requires Wokwi paid plan or alternative tunnel (ngrok, etc.)

### Physical Hardware
- Replace Wokwi with real ESP32 + servos
- Calibrate FOV values for actual camera+lens
- Tune the PID gains for the real servos (see [pid-control.md](pid-control.md))
- Consider power supply for servos (separate from ESP32)

## Extensibility Points

1. **Custom target selection** - Modify `_select_primary_target()`
2. **Additional keypoints** - Extend Detection dataclass
3. **Different transport** - Replace HTTP with MQTT, WebSocket, UDP
4. **Multiple cameras** - Run multiple VisionBridge instances on different ports
5. **Recording** - Add video writer to capture annotated output