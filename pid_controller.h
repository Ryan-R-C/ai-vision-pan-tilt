// PID controller for one servo axis.
//
// Plain C++ with no Arduino dependency, so the same file is compiled into the
// firmware (sketch.ino) and into the host tests (test_pid_controller.py).
// It deliberately avoids min/max/constrain and <algorithm>: Arduino defines
// those names as macros, which clash with the standard library.
//
// The output is a velocity command (deg/s); the caller integrates it into the
// servo angle. See docs/pid-control.md for the design and tuning.
//
//   e = setpoint - measurement
//   P = kp * e
//   I = clamp(I + ki * e * dt, outMin, outMax), frozen while the output is
//       saturated and the error pushes further into saturation
//   D = -kd * d(measurement)/dt   (derivative on measurement: no kick when the
//       setpoint jumps)
//   u = clamp(P + I + D, outMin, outMax)

#pragma once

class PidController {
 public:
  PidController(float kp, float ki, float kd, float outMin, float outMax)
      : kp_(kp), ki_(ki), kd_(kd), outMin_(outMin), outMax_(outMax) {
    reset();
  }

  void setGains(float kp, float ki, float kd) {
    kp_ = kp;
    ki_ = ki;
    kd_ = kd;
  }

  void setOutputLimits(float outMin, float outMax) {
    outMin_ = outMin;
    outMax_ = outMax;
    iTerm_ = clampf(iTerm_, outMin_, outMax_);
    lastOut_ = clampf(lastOut_, outMin_, outMax_);
  }

  // Forget the integral and the derivative history (new target, target lost).
  void reset() {
    iTerm_ = 0.0f;
    yPrev_ = 0.0f;
    hasPrev_ = false;
    lastOut_ = 0.0f;
  }

  // One control step. dt in seconds; a dt that is not > 0 (including NaN)
  // returns the previous output and leaves the state untouched.
  float update(float setpoint, float measurement, float dt) {
    if (!(dt > 0.0f)) return lastOut_;

    const float e = setpoint - measurement;
    const float p = kp_ * e;
    const float d = hasPrev_ ? -kd_ * (measurement - yPrev_) / dt : 0.0f;

    // Conditional integration (anti-windup): keep the new integral unless the
    // output would saturate and the error pushes further into saturation.
    const float iCandidate = clampf(iTerm_ + ki_ * e * dt, outMin_, outMax_);
    const float uRaw = p + iCandidate + d;
    const bool windingUp = (uRaw > outMax_ && e > 0.0f) || (uRaw < outMin_ && e < 0.0f);
    if (!windingUp) iTerm_ = iCandidate;

    const float u = clampf(p + iTerm_ + d, outMin_, outMax_);
    yPrev_ = measurement;
    hasPrev_ = true;
    lastOut_ = u;
    return u;
  }

  float integralTerm() const { return iTerm_; }
  float lastOutput() const { return lastOut_; }

 private:
  static float clampf(float v, float lo, float hi) {
    return v < lo ? lo : (v > hi ? hi : v);
  }

  float kp_, ki_, kd_;
  float outMin_, outMax_;
  float iTerm_;
  float yPrev_;
  bool hasPrev_;
  float lastOut_;
};
