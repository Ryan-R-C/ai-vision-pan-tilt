# Calibration Guide

## Overview

Proper calibration ensures the tracked target appears centered on the camera and the servos move to the expected angles.

## Step 1: Physical Setup

1. Mount ESP32 with servos in desired position
2. Place camera with known FoV
3. Position target at fixed distance and center
4. Ensure servos can rotate freely

## Step 2: Find Center Point

`PAN_CENTER` and `TILT_CENTER` in `sketch.ino` are the center trims: there is
no separate offset define. They are absolute servo angles in degrees, used
everywhere the firmware means "center": the startup position, the
coordinate-to-angle mapping (`cx = 0.5, cy = 0.5` maps to the center), the
return to center after a target loss, "Centered" on the OLED, and the
calibration sweep. Use whole degrees: `servo.write()` takes an int, so a
decimal center would compile but the servo would still only get whole degrees.

```cpp
// In sketch.ino
#define PAN_CENTER  90   // servo angle where the camera looks straight ahead
#define TILT_CENTER 90   // servo angle where the camera looks level
```

### Trim the Centers with the Sweep
1. Run the calibration sweep (Step 7). Pose 1/7 (`CENTER`) holds both servos
   at `PAN_CENTER` / `TILT_CENTER` for `CAL_HOLD_MS` (8 s).
2. If the camera does not look straight ahead and level there, change
   `PAN_CENTER` / `TILT_CENTER` by a few degrees, upload again and repeat.
   Keep each center inside its limits (`PAN_MIN`..`PAN_MAX`,
   `TILT_MIN`..`TILT_MAX`); the sweep clamps it into them anyway.

### Check with a Live Target
This needs a camera on the bridge machine:

1. Start the bridge: `python vision_bridge.py --source 0`.
2. Put a person or object straight in front of the camera and open
   `http://localhost:8000/state`: `primary_target.cx` should be close to
   `0.5` (and `cy` close to `0.5` at the camera's height).
3. With `DEMO_MODE 0` on the ESP32, the servos should then sit at the
   centers. If the target is to the right of the image center (`cx > 0.5`)
   while the rig points straight at it, the camera is mounted off-axis: trim
   `PAN_CENTER` (and likewise `TILT_CENTER` for `cy`).

## Step 3: Field of View Calibration

### Measure Physical FoV

| Method | Description |
|--------|-------------|
| **Physical** | Measure angle at which target enters/leaves frame |
| **Mathematical** | FoV = 2 * arctan(sensor_size / (2 * focal_length)) |
| **Empirical** | Use known object size at known distance |

### Update FoV Values
The FoV values are constants inside `calculateServoAngles()` in `sketch.ino`
(not `#define`s):

```cpp
// In sketch.ino, calculateServoAngles()
const float PAN_FOV = 110.0;  // graus horizontais
const float TILT_FOV = 80.0;  // graus verticais
```

The same formula (110° pan, 80° tilt) is repeated in `test_validation.py` and
the docs; update them together.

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
3. Set conservative limits (absolute servo angles in degrees; the shipped
   values are below), then check them with the sweep (Step 7):

```cpp
// In sketch.ino
#define PAN_MIN  20
#define PAN_MAX  160
#define TILT_MIN 30
#define TILT_MAX 150
```

Narrow a limit if the rig binds or the servo buzzes at that end.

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
#define DEADZONE 0.5  // Ignore movements smaller than 0.5 degrees
```

Set higher if servos jitter; lower if tracking feels sluggish.

## Step 7: Servo Sweep (Real Hardware)

`CALIBRATION_MODE 1` makes the firmware skip Wi-Fi and tracking and loop
through a fixed schedule of poses, ramping between them at `CAL_SPEED` and
holding each for `CAL_HOLD_MS` (the move included):

```cpp
#define CALIBRATION_MODE 0  // 1 = servo sweep on boot, no tracking
#define CAL_HOLD_MS 8000    // ms per pose, including the move
#define CAL_SPEED 30.0      // deg/s ramp between poses
```

| Pose | Name | Pan | Tilt |
|------|------|-----|------|
| 1/7 | CENTER | `PAN_CENTER` | `TILT_CENTER` |
| 2/7 | PAN MIN | `PAN_MIN` | `TILT_CENTER` |
| 3/7 | PAN MAX | `PAN_MAX` | `TILT_CENTER` |
| 4/7 | CENTER | `PAN_CENTER` | `TILT_CENTER` |
| 5/7 | TILT MIN | `PAN_CENTER` | `TILT_MIN` |
| 6/7 | TILT MAX | `PAN_CENTER` | `TILT_MAX` |
| 7/7 | CENTER | `PAN_CENTER` | `TILT_CENTER` |

Then it starts again from pose 1. The yellow LED is on, the OLED shows the
pose, its goal angles and the current angles, and each new pose is logged:
`[CAL] pose 2/7 PAN MIN: pan 20.0 tilt 90.0`.

Procedure:

1. Power the servos from a separate 5-6 V supply (common ground with the
   ESP32), not from the ESP32's 5 V pin: a servo at a mechanical stop draws
   its stall current.
2. Set `#define CALIBRATION_MODE 1` in `sketch.ino` and upload.
3. Open the serial monitor at 115200 baud.
4. Watch each pose: the rig must not bind, hit a stop, or buzz once it has
   arrived. Note the pose where it does.
5. Adjust: narrow `PAN_MIN`/`PAN_MAX`/`TILT_MIN`/`TILT_MAX` for a binding or
   buzzing end; trim `PAN_CENTER`/`TILT_CENTER` at the CENTER poses (Step 2).
6. Upload again and rerun until every pose is clean.
7. Set `#define CALIBRATION_MODE 0` and upload again for tracking.

If you lower `CAL_SPEED` or widen the limits, keep `CAL_HOLD_MS` long enough
to finish the longest move (one end of an axis to the other) with at least a
second to spare; `test_calibration.py` checks this, and that `CAL_SPEED`
stays at or below `PID_MAX_SPEED`. In Wokwi the sweep also runs (the
simulated servos simply follow it).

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
  (0.1 s). While HTTP polls block (bridge down; connect and read are each
  bounded by `HTTP_TIMEOUT`, so up to about twice that per poll),
  the real return is slower than `RETURN_SPEED`; the phase timing itself is
  unaffected.
- Lower `RETURN_SPEED` for a gentler return on real hardware (heavy camera,
  weak servos); it must stay below `PID_MAX_SPEED`.

To preview the timing in Wokwi, keep `DEMO_MODE 1` and `DEMO_SIMULATE_LOSS 1`:
the synthetic target disappears for the last `DEMO_LOSS_MS` of every
`DEMO_CYCLE_MS`. Keep `DEMO_LOSS_MS` longer than
`LOST_AFTER_MS + LOST_HOLD_MS` plus the full return time (the larger of
`PAN_MAX - PAN_CENTER` and `PAN_CENTER - PAN_MIN`, divided by `RETURN_SPEED`,
in seconds), so every phase shows;
`test_target_loss.py` checks this. Watch the LEDs, the OLED and the `[LOSS]`
lines in the serial monitor. Set `DEMO_SIMULATE_LOSS 0` for an uninterrupted
figure-8.

## Calibration Checklist

- [ ] Servo center positions verified (`PAN_CENTER` / `TILT_CENTER`)
- [ ] FoV values matched to actual camera
- [ ] Servo angle limits safe (no binding)
- [ ] Sweep (`CALIBRATION_MODE 1`) runs without binding at every pose, then set back to 0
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
| Servo buzzes at one end of the sweep | Limit past the mechanical stop | Narrow that `PAN_MIN`/`PAN_MAX`/`TILT_MIN`/`TILT_MAX` and rerun the sweep |
| Camera not straight at the CENTER pose | Center trim off | Adjust `PAN_CENTER` / `TILT_CENTER` (Step 2) |