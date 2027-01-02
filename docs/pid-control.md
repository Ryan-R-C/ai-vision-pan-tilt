# PID Servo Control

The firmware moves each servo axis with a PID controller. The controller is
in `pid_controller.h`, next to `sketch.ino`; the gains and switches are
`#define`s in `sketch.ino`. The older exponential smoothing
(`smoothServos()`) is still there and can be selected with `USE_PID 0`.

## Design: the PID output is a speed

Hobby servos (SG90, MG996R) take an angle command and give no position
feedback. So the firmware cannot measure where the servo really is. It uses
the angle it last commanded instead:

- **Setpoint**: the target angle (`targetPan`, `targetTilt`) computed from the
  `/state` coordinates by `calculateServoAngles()`.
- **Measurement**: the commanded angle (`currentPan`, `currentTilt`).
- **Output**: a speed in deg/s, limited to ±`PID_MAX_SPEED`.

Each loop, `pidServos(dt)` integrates the speed into the commanded angle,
clamps it to the servo limits and writes it:

```cpp
currentPan += pidPan.update(targetPan, currentPan, dt) * dt;
currentPan = clamp(currentPan, PAN_MIN, PAN_MAX);
servoPan.write(currentPan);
```

Because the output is a speed, the speed limit also caps how fast the camera
swings, which protects the mechanics and keeps the video usable.

## Control law

`PidController::update(setpoint, measurement, dt)` does, in order:

1. If `dt` is not greater than 0 (this includes NaN), return the previous
   output and change nothing.
2. `e = setpoint - measurement`, `P = kp * e`.
3. `D = -kd * (measurement - previousMeasurement) / dt`, or 0 on the first
   call after a reset. This is the derivative **on the measurement**, not on
   the error, so a jump in the setpoint (a new target) does not cause a spike
   ("derivative kick").
4. Integral candidate: `I' = clamp(I + ki * e * dt, outMin, outMax)`.
5. `uRaw = P + I' + D`.
6. **Anti-windup (conditional integration)**: keep `I'` unless the output would
   saturate and the error pushes further into saturation
   (`uRaw > outMax && e > 0`, or `uRaw < outMin && e < 0`); then the integral
   stays as it was.
7. `u = clamp(P + I + D, outMin, outMax)`. Store the measurement and `u`.

The integral is also clamped to the output limits, so it can never hold more
than the full speed range.

The header is plain C++ with no Arduino dependency. It avoids `min`, `max`,
`constrain` and `<algorithm>`, because Arduino defines those names as macros;
it uses a private `clampf()` instead.

## When the controllers are reset

`reset()` clears the integral, the derivative history and the last output.
The firmware calls it:

- in `setup()`, before the first loop;
- whenever `tracking.present` changes (a target appears or is lost), so a
  stale integral from the previous target is not applied to the next one;
- for one axis, when its return-to-center ramp arrives at center (below).

When the target is lost (no sample with a target for `LOST_AFTER_MS`) the
target angle first stays where it was, so the servos hold their position for
`LOST_HOLD_MS`; then it ramps back to center at `RETURN_SPEED` and the PID
follows the ramp. The reset when the ramp arrives drops the integral built up
while following it, which would otherwise push the servo about 1° past the
center and let it creep back for several seconds. See
[architecture.md](architecture.md#target-loss-and-recovery).

## Time step

`loop()` measures `dt` with `micros()` (wrap-around safe with unsigned
arithmetic) and clamps it to at most `PID_MAX_DT`. An HTTP request can block
the loop: the connect and the read are each bounded by `HTTP_TIMEOUT`
(500 ms), so up to about 1 s per poll when the bridge is down (the DNS lookup
of the host name is bounded by neither); without the clamp that pause would
turn into one large jump. A `dt` of 0 is ignored by the controller.

## Configuration

In `sketch.ino`:

| Define | Default | Unit | Meaning |
|--------|---------|------|---------|
| `USE_PID` | `1` | - | 1 = PID (`pidServos()`), 0 = exponential smoothing (`smoothServos()`) |
| `PID_KP` | `8.0` | (deg/s) per deg | Speed per degree of error |
| `PID_KI` | `1.5` | (deg/s) per (deg·s) | Speed per accumulated error |
| `PID_KD` | `0.1` | (deg/s) per (deg/s) | Damping on the rate of change of the angle |
| `PID_MAX_SPEED` | `120.0` | deg/s | Output limit (±) |
| `PID_MAX_DT` | `0.1` | s | Longest time step given to the PID |

Pan and tilt use the same gains.

With these values a 40° step (90° → 130°) settles within 0.5° in about
0.6 s with about 0.3° overshoot, and a target moving at 6.6°/s is followed with
less than 0.2° lag, in the simulation used by the tests (below).

## Tuning

The plant is already an integrator (speed in, angle out), so the
proportional term alone removes a constant error. Tune in this order:

1. **`PID_KP`** sets the response speed: the error decays with a time
   constant of about `1 / PID_KP` seconds (0.125 s at 8.0). Raise it for
   snappier tracking; lower it if a real servo, which lags behind the command,
   starts to oscillate.
2. **`PID_KI`** removes the lag when following a moving target (without it the
   lag is `speed / PID_KP`). Keep it well below `PID_KP`: a large value adds
   overshoot and a slow tail after big moves.
3. **`PID_KD`** adds damping. With a measured angle that is the commanded
   angle it matters little; raise it carefully on real hardware if the camera
   overshoots, since it also amplifies jitter in the target.
4. **`PID_MAX_SPEED`** caps the swing speed. Lower it for heavy cameras or weak
   servos.

| Symptom | Likely cause | Change |
|---------|--------------|--------|
| Slow to reach the target | `PID_KP` too low or `PID_MAX_SPEED` too low | Raise `PID_KP` / `PID_MAX_SPEED` |
| Oscillates around the target | `PID_KP` too high for the servo's lag | Lower `PID_KP`, raise `PID_KD` a little |
| Lags behind a moving target | `PID_KI` too low | Raise `PID_KI` |
| Overshoots after big moves | `PID_KI` too high | Lower `PID_KI` |
| Jitters with a noisy target | `PID_KD` or `PID_KP` too high | Lower them, or raise the confidence threshold in the bridge |

## Wokwi

`pid_controller.h` is a separate file. In a Wokwi project, create a new file
named `pid_controller.h` in the editor (next to `sketch.ino`, `diagram.json`
and `libraries.txt`) and paste its contents. Without it the sketch does not
compile.

In the Arduino IDE, keep the header in the same folder as the sketch.

## Tests

`test_pid_controller.py` compiles `pid_controller.h` with the host C++
compiler (`g++` or `c++`, skipped if neither is installed) together with the
harness `test_pid_controller.cpp`, and runs it against a simulated servo axis
(10 ms step, 30 ms velocity lag). The gains are read from `sketch.ino`, so the
shipped values are the ones tested. It checks:

- step response 90° → 130°: settles within 0.5° in 300 steps, overshoot < 2°,
  output within the speed limit;
- saturation at exactly ±`PID_MAX_SPEED`;
- anti-windup: the integral stays bounded while the plant is stuck, and the
  axis recovers quickly once released;
- no derivative kick on a setpoint step;
- `reset()` clears the integral and derivative history;
- `dt` of 0, negative or NaN returns the previous output and leaves the state
  unchanged;
- ramp tracking at 6.6°/s with less than 0.5° lag.

It also checks that `sketch.ino` includes the header and that the firmware CI
(`.github/workflows/firmware.yml`) copies every local header into the sketch
folder it compiles.

## When to use `USE_PID 0`

The exponential smoothing in `smoothServos()` moves a fixed fraction
(`SMOOTHING_FACTOR`) of the remaining distance per loop, with a `DEADZONE`.
It depends on the loop rate and has no speed limit, but it is simpler to
reason about. Use it to compare the two, or if the PID misbehaves on your
hardware while you tune it.
