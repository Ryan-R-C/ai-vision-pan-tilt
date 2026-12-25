// Host-side test harness for calibration.h (the firmware's servo calibration
// sweep).
//
// Built and run by test_calibration.py with the host C++ compiler; it is not
// part of the firmware and is never copied into the sketch folder.
//
// Usage: test_calibration <case> <pan_min> <pan_max> <pan_center>
//                         <tilt_min> <tilt_max> <tilt_center>
//                         <hold_ms> <speed>
// Prints one "key=value" line per metric; the Python test checks the values.
//
// The "ramp" case runs the sweep the way calibrationStep() in sketch.ino
// does: pose index from the elapsed time -> step each servo toward the pose
// by at most speed * dt.

#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>

#include "calibration.h"
#include "target_loss.h"  // stepToward(), as used by calibrationStep()

namespace {

const float DT = 0.01f;          // s
const uint32_t DT_MS = 10;       // ms, same step as DT

float panMin, panMax, panCenter, tiltMin, tiltMax, tiltCenter, speed;
uint32_t holdMs;

void print(const char* key, double value) { std::printf("%s=%.9g\n", key, value); }

void printPose(const char* prefix, const CalibrationPose& p) {
  std::printf("%s_name=%s\n", prefix, p.name);
  char key[64];
  std::snprintf(key, sizeof key, "%s_pan", prefix);
  print(key, p.pan);
  std::snprintf(key, sizeof key, "%s_tilt", prefix);
  print(key, p.tilt);
}

CalibrationPose pose(int index) {
  return calibrationPose(index, panMin, panMax, panCenter, tiltMin, tiltMax, tiltCenter);
}

void caseSequence() {
  print("count", CAL_POSE_COUNT);
  for (int i = 0; i < CAL_POSE_COUNT; ++i) {
    char prefix[16];
    std::snprintf(prefix, sizeof prefix, "p%d", i);
    printPose(prefix, pose(i));
  }
}

void caseIndex() {
  print("t0", calibrationPoseIndex(0, holdMs));
  print("hold_minus_1", calibrationPoseIndex(holdMs - 1, holdMs));
  print("hold", calibrationPoseIndex(holdMs, holdMs));
  print("last_slot_end", calibrationPoseIndex(7 * holdMs - 1, holdMs));
  print("cycle", calibrationPoseIndex(7 * holdMs, holdMs));
  print("hold_zero", calibrationPoseIndex(123456, 0));
  // millis() wrap: elapsed as computed in calibrationStep().
  const unsigned long start = 0xFFFFF000UL;
  const unsigned long now = 0x00001000UL;
  const uint32_t elapsed = (uint32_t)(now - start);
  print("wrap_elapsed", elapsed);
  print("wrap_index", calibrationPoseIndex(elapsed, holdMs));
}

void caseClamp() {
  bool inside = true;
  const float centers[][2] = {{200.0f, 200.0f}, {-10.0f, -10.0f}};
  for (const auto& c : centers) {
    for (int i = 0; i < CAL_POSE_COUNT; ++i) {
      CalibrationPose p = calibrationPose(i, panMin, panMax, c[0], tiltMin, tiltMax, c[1]);
      inside = inside && p.pan >= panMin && p.pan <= panMax &&
               p.tilt >= tiltMin && p.tilt <= tiltMax;
    }
  }
  print("all_inside", inside);
  printPose("high0", calibrationPose(0, panMin, panMax, 200.0f, tiltMin, tiltMax, 200.0f));
  printPose("low0", calibrationPose(0, panMin, panMax, -10.0f, tiltMin, tiltMax, -10.0f));
}

void caseOutOfRange() {
  printPose("i7", pose(7));
  printPose("im1", pose(-1));
  printPose("i100", pose(100));
}

void caseRamp() {
  const uint32_t start = 1000;  // calStartMs, set at the end of setup()
  float pan = panCenter;        // setup() leaves the servos at the center
  float tilt = tiltCenter;
  float maxStep = 0.0f;
  float minPan = pan, maxPan = pan, minTilt = tilt, maxTilt = tilt;
  // Per hold slot: ms into the slot when both axes first sat on the pose.
  double worstMarginMs = 1e9;
  int slotsChecked = 0;
  int lastSlot = -1;
  long reachedAt = -1;
  const uint32_t endMs = start + 2 * CAL_POSE_COUNT * holdMs;  // two full cycles

  auto closeSlot = [&]() {
    double margin = reachedAt < 0 ? -1e9 : (double)holdMs - (double)reachedAt;
    if (margin < worstMarginMs) worstMarginMs = margin;
    ++slotsChecked;
  };

  for (uint32_t now = start; now < endMs; now += DT_MS) {
    const uint32_t elapsed = now - start;
    const int slot = (int)(elapsed / holdMs);
    if (slot != lastSlot) {
      if (lastSlot >= 0) closeSlot();
      lastSlot = slot;
      reachedAt = -1;
    }
    const CalibrationPose p = pose(calibrationPoseIndex(elapsed, holdMs));
    const float nextPan = stepToward(pan, p.pan, speed * DT);
    const float nextTilt = stepToward(tilt, p.tilt, speed * DT);
    float step = std::fabs(nextPan - pan);
    if (std::fabs(nextTilt - tilt) > step) step = std::fabs(nextTilt - tilt);
    if (step > maxStep) maxStep = step;
    pan = nextPan;
    tilt = nextTilt;
    if (pan < minPan) minPan = pan;
    if (pan > maxPan) maxPan = pan;
    if (tilt < minTilt) minTilt = tilt;
    if (tilt > maxTilt) maxTilt = tilt;
    if (reachedAt < 0 && pan == p.pan && tilt == p.tilt) reachedAt = (long)(elapsed - (uint32_t)slot * holdMs);
  }
  closeSlot();
  print("max_step", maxStep);
  print("min_pan", minPan);
  print("max_pan", maxPan);
  print("min_tilt", minTilt);
  print("max_tilt", maxTilt);
  print("worst_margin_ms", worstMarginMs);
  print("slots", slotsChecked);
}

}  // namespace

int main(int argc, char** argv) {
  if (argc != 10) {
    std::fprintf(stderr,
                 "usage: %s <case> <pan_min> <pan_max> <pan_center> <tilt_min> <tilt_max>"
                 " <tilt_center> <hold_ms> <speed>\n",
                 argv[0]);
    return 2;
  }
  panMin = std::strtof(argv[2], nullptr);
  panMax = std::strtof(argv[3], nullptr);
  panCenter = std::strtof(argv[4], nullptr);
  tiltMin = std::strtof(argv[5], nullptr);
  tiltMax = std::strtof(argv[6], nullptr);
  tiltCenter = std::strtof(argv[7], nullptr);
  holdMs = (uint32_t)std::strtoul(argv[8], nullptr, 10);
  speed = std::strtof(argv[9], nullptr);

  const char* name = argv[1];
  if (!std::strcmp(name, "sequence")) caseSequence();
  else if (!std::strcmp(name, "index")) caseIndex();
  else if (!std::strcmp(name, "clamp")) caseClamp();
  else if (!std::strcmp(name, "out_of_range")) caseOutOfRange();
  else if (!std::strcmp(name, "ramp")) caseRamp();
  else {
    std::fprintf(stderr, "unknown case: %s\n", name);
    return 2;
  }
  return 0;
}
