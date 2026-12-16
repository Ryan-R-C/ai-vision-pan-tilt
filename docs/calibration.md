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

## Step 6: Deadzone Adjustment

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

## Step 8: PID Controller (Advanced)

For physical hardware with inertia, implement PID:

```cpp
// Add to sketch.ino
#define PID_KP 2.0
#define PID_KI 0.1
#define PID_KD 0.05

struct PID {
    float Kp, Ki, Kd;
    float integral, prev_error;
};

PID pid_pan = {2.0, 0.1, 0.05};
PID pid_tilt = {2.0, 0.1, 0.05};

float pid_compute(PID& pid, float error, float dt) {
    pid.integral += error * dt;
    float derivative = (error - pid.prev_error) / dt;
    pid.prev_error = error;
    return pid.Kp * error + pid.Ki * pid.integral + pid.Kd * derivative;
}
```

## Calibration Checklist

- [ ] Servo center positions verified
- [ ] FoV values matched to actual camera
- [ ] Servo angle limits safe (no binding)
- [ ] Smoothing factor appropriate
- [ ] Deadzone eliminates jitter
- [ ] Target loss/recovery timing acceptable

## Troubleshooting

| Symptom | Likely Cause | Fix |
|---------|--------------|-----|
| Servos vibrate | Deadzone too low | Increase DEADZONE |
| Slow response | Smoothing too low | Increase SMOOTHING_FACTOR |
| Target at wrong angle | FoV mismatch | Recalculate/set FoV values |
| Overshooting | PID needed on physical | Implement PID controller |
| LEDs always red | HTTP unreachable | Check Wokwi IoT gateway or use DEMO_MODE |