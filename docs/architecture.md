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

**Aim Point**
- `primary_target.cx, cy` in `/state` is the aim point, not always the box center: for the chosen part (`--aim` or `PUT /aim/{part}`: `body`, `head`, `shoulders`, `hips`, `hands`) it is the confidence-weighted mean of that part's keypoints with confidence >= 0.5, falling back to the box center (`aim: "body"`) when there are none. When the part turns unsure, `AimHold` (run in the capture thread for the primary target) keeps its last confident offset relative to the bounding box for up to `AIM_HOLD_S` (0.5 s, `aim_held: true`) before falling back. The aim is stored next to the frame state and applied when `/state` is served (with the stateless `aim_point()` if the aim part changed since that frame), so the stored detections and `detections[]` stay raw box centers, and the firmware needs no change. See [api.md](api.md#get-aim).

### HTTP API (Flask)
- **GET /state** - Current frame state with all detections + primary target
- **POST /target/<id>** - Lock onto specific track_id
- **DELETE /target** - Release lock, return to auto-selection
- **GET /aim**, **PUT /aim/<part>** - Read or choose the body part to aim at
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
- Center position: `PAN_CENTER` / `TILT_CENTER` (90°, 90°). These are the center trims for a real rig: the startup position, the angle for `cx = cy = 0.5`, and the return-to-center goal all use them (see [calibration.md](calibration.md#step-2-find-center-point))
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

### Target Loss and Recovery
The decision logic lives in `target_loss.h` (plain C++, unit-tested on the host by `test_target_loss.py`). The firmware remembers when it last got a sample with a target and derives the phase from that sample's age on every loop. A failed poll (HTTP error, `503`, timeout, no `primary_target`) or a sample whose target is not present does not count as a sample with a target.

| Phase | When (age of the last sample with a target) | Servos | LEDs | OLED line |
|-------|-----------------------------------------------|--------|------|-----------|
| TRACKING | ≤ `LOST_AFTER_MS` (2000 ms) | Follow the target | Green, or yellow if confidence ≤ 0.6 | `ID: … Conf: …` |
| HOLDING | ≤ `LOST_AFTER_MS + LOST_HOLD_MS` (5000 ms) | Hold the last angle | Red | `Hold Ns` (seconds left) |
| RETURNING | Later, or nothing seen since boot | Target angles ramp to center at `RETURN_SPEED` (30 deg/s) | Red + yellow | `Returning`, then `Centered` within 1° |

Any sample with a target goes straight back to TRACKING. `tracking.present` is true only in TRACKING, so the PID controllers are reset on entering and leaving it; during the return each axis's PID is also reset when its ramp arrives at center, so the integral built up on the ramp does not push the servo past it. The age uses unsigned 32-bit arithmetic, so it survives the `millis()` wrap. Each phase change prints a `[LOSS]` line on the serial port.

In demo mode, `DEMO_SIMULATE_LOSS 1` hides the synthetic target for the last `DEMO_LOSS_MS` (9 s) of every `DEMO_CYCLE_MS` (20 s), so all three phases can be watched in Wokwi; each reacquire gets a new track id, as ByteTrack would give.

### Calibration Mode
`CALIBRATION_MODE 1` (shipped as 0) replaces tracking with a servo sweep from `calibration.h` (plain C++, unit-tested on the host by `test_calibration.py`): no Wi-Fi, no polling, no PID. The servos ramp at `CAL_SPEED` (30 deg/s) through CENTER, PAN MIN, PAN MAX, CENTER, TILT MIN, TILT MAX, CENTER, holding each pose for `CAL_HOLD_MS` (8 s, the move included), and then loop. The pose follows from the time since the end of `setup()` (unsigned 32-bit, so it survives the `millis()` wrap). The yellow LED is on, the OLED shows the pose and the angles, and each new pose prints a `[CAL]` line on the serial port. See [calibration.md](calibration.md#step-7-servo-sweep-real-hardware).

### Status Indicators
- **OLED (SSD1306 128x64)**: Mode, tracking status (or loss phase), servo angles, stats
- **3 LEDs**: Green (tracking OK), Yellow (weak), Red (lost, holding), Red + Yellow (returning to center)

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
5. **Recording** - Add a video writer, optionally drawing the boxes and aim point on the saved frames