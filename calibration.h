// Servo calibration sweep for the pan/tilt firmware.
//
// Plain C++ with no Arduino dependency, so the same file is compiled into the
// firmware (sketch.ino) and into the host tests (test_calibration.py). Like
// pid_controller.h and target_loss.h it avoids min/max/constrain and
// <algorithm>: Arduino defines those names as macros, which clash with the
// standard library.
//
// With CALIBRATION_MODE 1 the firmware skips tracking and loops through a
// fixed schedule of poses, holding each for holdMs (the ramp to the pose
// included), so the centers and the limits can be checked on the real rig
// (see docs/calibration.md):
//
//   0 CENTER    1 PAN MIN    2 PAN MAX    3 CENTER
//   4 TILT MIN  5 TILT MAX   6 CENTER     then 0 again
//
// The axis that is not being tested stays at its center. Centers are clamped
// into the limits, so a pose never goes past PAN_MIN/PAN_MAX or
// TILT_MIN/TILT_MAX.

#pragma once

#include <stdint.h>

enum { CAL_POSE_COUNT = 7 };

struct CalibrationPose {
  const char* name;
  float pan;   // deg
  float tilt;  // deg
};

// Pose index for a time elapsedMs since the sweep started (a 32-bit unsigned
// difference of millis() values, so it survives the millis() wrap). A holdMs
// of 0 stays on pose 0.
inline int calibrationPoseIndex(uint32_t elapsedMs, uint32_t holdMs) {
  if (holdMs == 0) return 0;
  return (int)((elapsedMs / holdMs) % CAL_POSE_COUNT);
}

inline float calibrationClamp(float value, float lo, float hi) {
  if (value < lo) return lo;
  if (value > hi) return hi;
  return value;
}

// The pose at index (0..CAL_POSE_COUNT-1); any other index is CENTER.
inline CalibrationPose calibrationPose(int index, float panMin, float panMax, float panCenter,
                                       float tiltMin, float tiltMax, float tiltCenter) {
  const float pan = calibrationClamp(panCenter, panMin, panMax);
  const float tilt = calibrationClamp(tiltCenter, tiltMin, tiltMax);
  switch (index) {
    case 1: return {"PAN MIN", panMin, tilt};
    case 2: return {"PAN MAX", panMax, tilt};
    case 4: return {"TILT MIN", pan, tiltMin};
    case 5: return {"TILT MAX", pan, tiltMax};
    default: return {"CENTER", pan, tilt};  // 0, 3, 6 and out of range
  }
}
