// Target loss and recovery for the pan/tilt firmware.
//
// Plain C++ with no Arduino dependency, so the same file is compiled into the
// firmware (sketch.ino) and into the host tests (test_target_loss.py). Like
// pid_controller.h it avoids min/max/constrain and <algorithm>: Arduino
// defines those names as macros, which clash with the standard library.
//
// The tracker only remembers when a target was last seen; the phase follows
// from the age of that sample (see docs/architecture.md):
//
//   age <= lostAfterMs             TRACKING   servos follow the target
//   age <= lostAfterMs + holdMs    HOLDING    servos hold the last angle
//   otherwise, or nothing seen     RETURNING  servos step back to center
//
// Any new sample goes back to TRACKING. Times are millis() values; the age is
// computed as a 32-bit unsigned difference, so it survives the millis() wrap
// (every ~49.7 days on the ESP32) also when the host's unsigned long is wider.

#pragma once

#include <stdint.h>

enum TargetPhase { PHASE_TRACKING, PHASE_HOLDING, PHASE_RETURNING };

class TargetLossTracker {
 public:
  TargetLossTracker(unsigned long lostAfterMs, unsigned long holdMs)
      : lostAfterMs_(lostAfterMs), holdMs_(holdMs) {
    reset();
  }

  // Nothing seen yet: the phase is RETURNING until the first sample.
  void reset() {
    lastSeenMs_ = 0;
    seen_ = false;
  }

  // A sample with a target arrived at nowMs.
  void targetSeen(unsigned long nowMs) {
    lastSeenMs_ = nowMs;
    seen_ = true;
  }

  TargetPhase phase(unsigned long nowMs) const {
    if (!seen_) return PHASE_RETURNING;
    const uint32_t age = (uint32_t)(nowMs - lastSeenMs_);
    if (age <= lostAfterMs_) return PHASE_TRACKING;
    if (age <= lostAfterMs_ + holdMs_) return PHASE_HOLDING;
    return PHASE_RETURNING;
  }

  // millis() of the last sample with a target (0 if none since reset()).
  unsigned long lastSeenMs() const { return lastSeenMs_; }

  // Only TRACKING counts as "target present" (tracking.present).
  static bool targetPresent(TargetPhase p) { return p == PHASE_TRACKING; }

 private:
  unsigned long lostAfterMs_;
  unsigned long holdMs_;
  unsigned long lastSeenMs_;
  bool seen_;
};

// Moves current toward goal by at most maxStep, without overshooting.
// A maxStep that is not > 0 (including NaN) leaves current unchanged.
inline float stepToward(float current, float goal, float maxStep) {
  if (!(maxStep > 0.0f)) return current;
  if (goal > current) return (goal - current <= maxStep) ? goal : current + maxStep;
  return (current - goal <= maxStep) ? goal : current - maxStep;
}

// Demo mode loss simulation: in every cycleMs-long cycle the target is visible
// for the first cycleMs - lossMs and missing for the last lossMs.
// A cycleMs or lossMs of 0 means the target is always visible.
inline bool demoTargetVisible(unsigned long nowMs, unsigned long cycleMs, unsigned long lossMs) {
  if (cycleMs == 0 || lossMs == 0) return true;
  if (lossMs >= cycleMs) return false;
  return (nowMs % cycleMs) < cycleMs - lossMs;
}
