# Calibration Guide

## Overview

Proper calibration ensures the tracked target appears centered on the camera and the servos move to the expected angles.

## Step 1: Physical Setup

1. Mount ESP32 with servos in desired position
2. Place camera with known FoV
3. Position target at fixed distance and center
4. Ensure servos can rotate freely

## Step 2: Find Center Point

### Test with Demo Mode
```bash
# Start vision bridge in demo mode (no camera needed)
python vision_bridge.py --source 0 --conf 0.3

# In ESP32 sketch, DEMO_MODE=1 shows synthetic target
# Note: when cx=0.5, cy=0.5, servos should be at center
```

### Manual Verification
1. Send POST to lock a known target:
   ```bash
   curl -X POST http://localhost:8000/target/1
   ```

2. If target is off-center in camera, note the offset:
   - If target is to the right of visual center: `cx > 0.5`
   - If target is to the left: `cx < 0.5`

3. Adjust offsets in firmware:
   ```cpp
   // In sketch.ino
   #define PAN_CENTER_ADJ  0   // Add to PAN_CENTER
   #define TILT_CENTER_ADJ 0   // Add to TILT_CENTER
   ```

## Step 3: Field of View Calibration

### Measure Physical FoV

| Method | Description |
|--------|-------------|
| **Physical** | Measure angle at which target enters/leaves frame |
| **Mathematical** | FoV = 2 * arctan(sensor_size / (2 * focal_length)) |
| **Empirical** | Use known object size at known distance |

### Update FoV Values
```cpp
// In sketch.ino
#define PAN_FOV  110  // Degrees horizontal
#define TILT_FOV 80   // Degrees vertical
```

### Camera-Specific FoV Reference
| Camera Model | Resolution | Horizontal FoV | Vertical FoV |
|--------------|------------|----------------|--------------|
| Webcam C270  | 640x480    | ~60°           | ~45°         |
| PS3 Eye      | 640x480    | ~55°           | ~42°         |
| Raspberry Pi Camera V2 | 800x600 | ~62° | ~49° |
| USB Webcam 1080p | 1920x1080 | ~70° | ~50° |

## Step 4: Servo Angle Limits

### Safe Limit Checking
1. Move servos manually through full range
2. Note any mechanical stops or binding
3. Set conservative limits:

```cpp
#define PAN_MIN  30  // Safe minimum
#define PAN_MAX  150 // Safe maximum
#define TILT_MIN 45
#define TILT_MAX 135
```

### Servo Calibration
- **Microservo (SG90)**: 0°-180°, but often 180° max at 5V
- **MG996R**: 180°-220° mechanical, electrical safe to 180°
- **Continuous rotation**: Not used here

## Step 5: Smoothing Tuning

Only used with `#define USE_PID 0`; with the PID (the default) tune the gains
instead (Step 8).

### Adjust Response Speed
```cpp
#define SMOOTHING_FACTOR 0.15  // Lower = slower/more stable
```

| Value | Behavior |
|-------|----------|
| 0.05  | Very slow, smooth but laggy |
| 0.15  | Balanced, good for demo |
| 0.30  | Fast, may jitter |
| 0.50  | Very fast, aggressive |

## Step 6: Deadzone Adjustment (USE_PID 0)

### Reduce Noise
```cpp
#define DEADZONE 0.5  // Ignore movements < 0.5% of frame
```

Set higher if servos jitter; lower if tracking feels sluggish.

## Step 7: Physical Calibration (Real Hardware)

### Install Calibration Targets
Create a calibration poster with a centered circle and crosshairs.

### Script for Automated Calibration
```python
# calibrate.py (run separately)
import cv2
import numpy as np
from vision_bridge import VisionBridge

def calibrate(target_cx=0.5, target_cy=0.5, tolerance=0.05):
    """Move target until detected center matches expected"""
    bridge = VisionBridge(source=0, conf_threshold=0.3)
    bridge.load_models()
    bridge.open_source()
    
    while True:
        state = bridge.cap.read()[1]  # Get frame
        result = bridge.model_det(state)[0]
        if result.boxes and result.boxes.id is not None:
            cx = result.boxes.xywhn[0,0]
            if abs(cx - target_cx) < tolerance:
                print(f"Calibration OK: cx={cx:.3f}")
                break
    bridge.cap.release()
```

## Step 8: PID Gains

The firmware drives each axis with a PID controller (`USE_PID 1`, the
default). Its gains and speed limit are `PID_KP`, `PID_KI`, `PID_KD` and
`PID_MAX_SPEED` in `sketch.ino`. The defaults are tuned for the Wokwi
simulation; on real servos, start from them and follow the tuning steps in
[pid-control.md](pid-control.md).

## Step 9: Target Loss/Recovery

When the target disappears the firmware tracks for `LOST_AFTER_MS`, holds
the last angle for `LOST_HOLD_MS`, then returns to center at `RETURN_SPEED`
(the phases are described in [architecture.md](architecture.md#target-loss-and-recovery)):

```cpp
#define LOST_AFTER_MS 2000  // ms without a target before it counts as lost
#define LOST_HOLD_MS 3000   // ms to hold the last angle once lost
#define RETURN_SPEED 30.0   // deg/s, speed of the return to center
```

- Raise `LOST_AFTER_MS` if the target is declared lost during short
  occlusions or detection dropouts; lower it if the servos keep following a
  target that is gone. It should stay well above `POLL_INTERVAL`.
- `LOST_HOLD_MS` is how long the camera keeps looking where the target left,
  which helps when people step briefly out of view.
- The ramp advances by `RETURN_SPEED * dt`, with `dt` capped at `PID_MAX_DT`
  (0.1 s). While HTTP polls block (bridge down, up to `HTTP_TIMEOUT` each),
  the real return is slower than `RETURN_SPEED`; the phase timing itself is
  unaffected.
- Lower `RETURN_SPEED` for a gentler return on real hardware (heavy camera,
  weak servos); it must stay below `PID_MAX_SPEED`.

To preview the timing in Wokwi, keep `DEMO_MODE 1` and `DEMO_SIMULATE_LOSS 1`:
the synthetic target disappears for the last `DEMO_LOSS_MS` of every
`DEMO_CYCLE_MS`. Keep `DEMO_LOSS_MS` longer than
`LOST_AFTER_MS + LOST_HOLD_MS` plus the full return time
(`(PAN_MAX - PAN_CENTER) / RETURN_SPEED` seconds), so every phase shows;
`test_target_loss.py` checks this. Watch the LEDs, the OLED and the `[LOSS]`
lines in the serial monitor. Set `DEMO_SIMULATE_LOSS 0` for an uninterrupted
figure-8.

## Calibration Checklist

- [ ] Servo center positions verified
- [ ] FoV values matched to actual camera
- [ ] Servo angle limits safe (no binding)
- [ ] PID gains (or smoothing factor, with `USE_PID 0`) appropriate
- [ ] Deadzone eliminates jitter
- [ ] Target loss/recovery timing acceptable (Step 9)

## Troubleshooting

| Symptom | Likely Cause | Fix |
|---------|--------------|-----|
| Servos vibrate | `PID_KP` / `PID_KD` too high (or deadzone too low with `USE_PID 0`) | Lower them (or increase DEADZONE) |
| Slow response | `PID_KP` / `PID_MAX_SPEED` too low (or smoothing too low with `USE_PID 0`) | Increase `PID_KP` / `PID_MAX_SPEED` (or SMOOTHING_FACTOR) |
| Target at wrong angle | FoV mismatch | Recalculate/set FoV values |
| Overshooting | PID gains too aggressive for the servo | Lower `PID_KP` / `PID_KI` (see pid-control.md) |
| LEDs always red | HTTP unreachable | Check Wokwi IoT gateway or use DEMO_MODE |