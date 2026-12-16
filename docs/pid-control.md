# PID Controller Implementation

## Overview

PID (Proportional-Integral-Derivative) control provides smooth, precise servo movement with feedback. This is essential for physical hardware where servo inertia and mechanical backlash cause oscillation.

## When to Use PID

- Physical servos (not simulated)
- High-speed camera panning
- Precision tracking required
- Mechanical backlash compensation needed

## PID Theory

```
Control Output = Kp * error + Ki * integral + Kd * derivative
```

- **Kp (Proportional)**: Reacts to current error. Larger = faster response.
- **Ki (Integral)**: Reacts to accumulated error over time. Eliminates steady-state offset.
- **Kd (Derivative)**: Reacts to rate of change. Damps oscillations.

## Implementation (ESP32 Firmware)

Add to `sketch.ino`:

```cpp
// ==================== PID CONFIG ====================
#define USE_PID 1

struct PID {
    float Kp, Ki, Kd;
    float integral, prev_error;
    float out_min, out_max;
};

PID pid_pan = {
    .Kp = 3.0, .Ki = 0.1, .Kd = 0.2,
    .out_min = 20, .out_max = 160
};

PID pid_tilt = {
    .Kp = 4.0, .Ki = 0.15, .Kd = 0.3,
    .out_min = 30, .out_max = 150
};

// ==================== PID FUNCTIONS ====================
void pid_reset(PID& pid) {
    pid.integral = 0;
    pid.prev_error = 0;
}

float pid_compute(PID& pid, float target, float current, float dt) {
    float error = target - current;
    
    // Anti-windup for integral term
    pid.integral += error * dt;
    float windup_limit = (pid.out_max - pid.out_min) * 2;
    pid.integral = constrain(pid.integral, -windup_limit, windup_limit);
    
    float derivative = (error - pid.prev_error) / dt;
    pid.prev_error = error;
    
    float output = pid.Kp * error + pid.Ki * pid.integral + pid.Kd * derivative;
    return constrain(output, pid.out_min, pid.out_max);
}
```

## Integration with Main Loop

```cpp
void loop() {
    static unsigned long last_update = 0;
    unsigned long now = millis();
    float dt = (now - last_update) / 1000.0;  // Convert to seconds
    
    if (dt < 0.01) dt = 0.01;  // Minimum 10ms
    last_update = now;
    
    // Calculate target angles (as before)
    calculateServoAngles(tracking.cx, tracking.cy, targetPan, targetTilt);
    
    // PID control
#if USE_PID
    currentPan = pid_compute(pid_pan, targetPan, currentPan, dt);
    currentTilt = pid_compute(pid_tilt, targetTilt, currentTilt, dt);
#else
    // Simple smoothing
    smoothServos();
#endif
    
    // Write servos
    servoPan.write(currentPan);
    servoTilt.write(currentTilt);
}
```

## Tuning Guidelines

### Ziegler-Nichols Method

1. Set Ki = 0, Kd = 0
2. Increase Kp until system oscillates
3. Note critical gain (Kc) and period (Pc)
4. Set:
   - `Kp = 0.6 * Kc`
   - `Ki = 1.2 * Kc / Pc`
   - `Kd = 0.075 * Kc * Pc`

### Practical Starting Values

| Hardware | Kp | Ki | Kd |
|----------|-----|-----|-----|
| Microservo (SG90) | 2-4 | 0.05-0.2 | 0.1-0.3 |
| Metal Servo (MG996R) | 1-3 | 0.01-0.1 | 0.05-0.2 |
| High-torque Servo | 0.5-2 | 0.01-0.05 | 0.05-0.15 |

## Tuning Process

### Step 1: P-Only (Proportional Only)
```cpp
pid_pan.Ki = 0;
pid_pan.Kd = 0;
// Increase Kp until smooth response
```

### Step 2: Add I (Integral)
```cpp
pid_pan.Ki = 0.05;
// Small value to eliminate steady-state offset
```

### Step 3: Add D (Derivative)
```cpp
pid_pan.Kd = 0.1;
// Dampens oscillations
```

## Common Issues

| Symptom | Issue | Solution |
|---------|-------|----------|
| Constant drift | Ki too small | Increase Ki gradually |
| Overshoot | Kp too high or Kd too low | Decrease Kp, increase Kd |
| Oscillation | Ki too high | Decrease Ki |
| Slow response | Kp too low | Increase Kp |
| Windup | | Add integral clamping |

## Advanced: Feedforward Control

Add cosine-based heading prediction for smoother panning:

```cpp
float predicted_target = target_angle + (target_angle - prev_target_angle) / dt * 0.1;
output = pid_compute(pid, predicted_target, current, dt);
```

## Alternative: State-Space PID

For more advanced control:

```cpp
struct StateSpacePID {
    float kp, ki, kd;
    float e_int, e_prev;
    
    float update(float error, float dt) {
        e_int += error * dt;
        float de = (error - e_prev) / dt;
        e_prev = error;
        return kp * error + ki * e_int + kd * de;
    }
};
```

## Full Example with All Optimizations

```cpp
// In loop()
#if USE_PID
    // Calculate desired angle
    float desired_pan = calculatePanAngle(tracking.cx);
    float desired_tilt = calculateTiltAngle(tracking.cy);
    
    // PID with dt
    float dt = (millis() - last_pid_ms) / 1000.0;
    current_pan = pid_compute(pid_pan, desired_pan, current_pan, dt);
    current_tilt = pid_compute(pid_tilt, desired_tilt, current_tilt, dt);
    
    // Output limits already in pid_compute
#else
    // Simple smoothing fallback
    smoothServos();
#endif
```

## When NOT to Use PID

- **Wokwi simulation**: DEMO_MODE already provides smooth motion
- **Low-speed tracking**: Simple smoothing sufficient
- **Single target only**: No need for complex control
- **Prototype/testing**: Start with simple smoothing, add PID later