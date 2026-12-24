// Host-side test harness for target_loss.h (the firmware's target loss and
// recovery logic).
//
// Built and run by test_target_loss.py with the host C++ compiler; it is not
// part of the firmware and is never copied into the sketch folder.
//
// Usage: test_target_loss <case> <lost_after_ms> <hold_ms> <return_speed>
//                         <kp> <ki> <kd> <max_speed>
//                         <axis_min> <axis_max> <axis_center>
// Prints one "key=value" metric per line; the Python test checks the values.
// Phases are printed as numbers: 0 = TRACKING, 1 = HOLDING, 2 = RETURNING.
//
// The "closed_loop" case runs one servo axis the way loop() does: phase ->
// (RETURNING: step the target toward the center, reset the PID when it
// arrives) -> PID reset when targetPresent() changes -> pidServos() plant
// (x += u*dt, clamped).

#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>

#include "pid_controller.h"
#include "target_loss.h"

namespace {

const float DT = 0.01f;            // s
const unsigned long DT_MS = 10;    // ms, same step as DT
const float BAND = 0.5f;           // deg

unsigned long lostAfterMs, holdMs;
float returnSpeed, kp, ki, kd, maxSpeed, axisMin, axisMax, axisCenter;

void print(const char* key, double value) { std::printf("%s=%.9g\n", key, value); }

void caseNeverSeen() {
  TargetLossTracker t(lostAfterMs, holdMs);
  print("phase_boot", t.phase(0));
  print("phase_boot_later", t.phase(123456));
  print("present_boot", TargetLossTracker::targetPresent(t.phase(0)));
  t.targetSeen(500);
  t.reset();
  print("phase_after_reset", t.phase(600));
}

void casePhases() {
  TargetLossTracker t(lostAfterMs, holdMs);
  const unsigned long seen = 1000;
  t.targetSeen(seen);
  print("last_seen", t.lastSeenMs());
  print("phase_at_seen", t.phase(seen));
  print("phase_lost_edge", t.phase(seen + lostAfterMs));
  print("phase_hold_start", t.phase(seen + lostAfterMs + 1));
  print("phase_hold_end", t.phase(seen + lostAfterMs + holdMs));
  print("phase_return_start", t.phase(seen + lostAfterMs + holdMs + 1));
  print("present_tracking", TargetLossTracker::targetPresent(PHASE_TRACKING));
  print("present_holding", TargetLossTracker::targetPresent(PHASE_HOLDING));
  print("present_returning", TargetLossTracker::targetPresent(PHASE_RETURNING));
}

void caseReacquire() {
  TargetLossTracker t(lostAfterMs, holdMs);
  t.targetSeen(1000);
  const unsigned long inHold = 1000 + lostAfterMs + 10;
  print("before_hold_sample", t.phase(inHold));
  t.targetSeen(inHold);
  print("after_hold_sample", t.phase(inHold));
  const unsigned long inReturn = inHold + lostAfterMs + holdMs + 500;
  print("before_return_sample", t.phase(inReturn));
  t.targetSeen(inReturn);
  print("after_return_sample", t.phase(inReturn));
}

void caseWrap() {
  TargetLossTracker t(lostAfterMs, holdMs);
  t.targetSeen(0xFFFFFF00UL);
  print("phase_after_wrap", t.phase(0x100UL));
}

void caseStep() {
  print("down", stepToward(100.0f, 90.0f, 3.0f));
  print("down_last", stepToward(91.0f, 90.0f, 3.0f));
  print("up", stepToward(80.0f, 90.0f, 3.0f));
  print("up_last", stepToward(89.0f, 90.0f, 3.0f));
  print("zero_step", stepToward(100.0f, 90.0f, 0.0f));
  print("negative_step", stepToward(100.0f, 90.0f, -3.0f));
  print("at_goal", stepToward(90.0f, 90.0f, 3.0f));
}

void caseDemo() {
  print("t0", demoTargetVisible(0, 20000, 9000));
  print("t10999", demoTargetVisible(10999, 20000, 9000));
  print("t11000", demoTargetVisible(11000, 20000, 9000));
  print("t19999", demoTargetVisible(19999, 20000, 9000));
  print("t20000", demoTargetVisible(20000, 20000, 9000));
  bool always = true;
  for (unsigned long t = 0; t < 40000; t += 7) {
    always = always && demoTargetVisible(t, 20000, 0) && demoTargetVisible(t, 0, 9000);
  }
  print("always_without_loss_or_cycle", always);
}

void caseClosedLoop() {
  PidController pid(kp, ki, kd, -maxSpeed, maxSpeed);
  TargetLossTracker tracker(lostAfterMs, holdMs);
  tracker.reset();
  const float trackAngle = 130.0f;
  float x = axisCenter;
  float target = axisCenter;
  bool wasPresent = false;
  unsigned long now = 0;
  const unsigned long trackUntil = 3000;  // ms of samples at trackAngle

  float xAtLoss = 0.0f;
  float maxHoldDev = 0.0f;
  float maxReturnSpeed = 0.0f;
  double reachedCenterS = -1.0;
  int phaseChanges = 0;
  TargetPhase last = tracker.phase(now);
  const unsigned long holdEnd = trackUntil + lostAfterMs + holdMs;
  const unsigned long endMs = holdEnd + 10000;

  for (; now <= endMs; now += DT_MS) {
    if (now <= trackUntil) {
      tracker.targetSeen(now);
      target = trackAngle;
    }
    TargetPhase phase = tracker.phase(now);
    if (phase != last) { ++phaseChanges; last = phase; }
    bool present = TargetLossTracker::targetPresent(phase);
    if (phase == PHASE_RETURNING) {  // as in loop(): reset the PID when the ramp arrives
      float next = stepToward(target, axisCenter, returnSpeed * DT);
      if (next == axisCenter && target != axisCenter) pid.reset();
      target = next;
    }
    if (present != wasPresent) { pid.reset(); wasPresent = present; }

    const float before = x;
    x += pid.update(target, x, DT) * DT;
    if (x < axisMin) x = axisMin;
    if (x > axisMax) x = axisMax;

    if (now == trackUntil) xAtLoss = x;
    if (now > trackUntil && now <= holdEnd) {
      float dev = std::fabs(x - xAtLoss);
      if (dev > maxHoldDev) maxHoldDev = dev;
    }
    if (now > holdEnd) {
      float speed = std::fabs(x - before) / DT;
      if (speed > maxReturnSpeed) maxReturnSpeed = speed;
      if (std::fabs(x - axisCenter) < BAND) {
        if (reachedCenterS < 0) reachedCenterS = (now - holdEnd) / 1000.0;
      } else {
        reachedCenterS = -1.0;
      }
    }
  }
  print("x_at_loss", xAtLoss);
  print("max_hold_dev", maxHoldDev);
  print("max_return_speed", maxReturnSpeed);
  print("reached_center_s", reachedCenterS);
  print("final_x", x);
  print("final_phase", tracker.phase(now));
  print("phase_changes", phaseChanges);
  tracker.targetSeen(now);
  print("phase_after_new_sample", tracker.phase(now));
}

}  // namespace

int main(int argc, char** argv) {
  if (argc != 12) {
    std::fprintf(stderr,
                 "usage: %s <case> <lost_after_ms> <hold_ms> <return_speed> <kp> <ki> <kd>"
                 " <max_speed> <axis_min> <axis_max> <axis_center>\n",
                 argv[0]);
    return 2;
  }
  lostAfterMs = std::strtoul(argv[2], nullptr, 10);
  holdMs = std::strtoul(argv[3], nullptr, 10);
  returnSpeed = std::strtof(argv[4], nullptr);
  kp = std::strtof(argv[5], nullptr);
  ki = std::strtof(argv[6], nullptr);
  kd = std::strtof(argv[7], nullptr);
  maxSpeed = std::strtof(argv[8], nullptr);
  axisMin = std::strtof(argv[9], nullptr);
  axisMax = std::strtof(argv[10], nullptr);
  axisCenter = std::strtof(argv[11], nullptr);

  const char* name = argv[1];
  if (!std::strcmp(name, "never_seen")) caseNeverSeen();
  else if (!std::strcmp(name, "phases")) casePhases();
  else if (!std::strcmp(name, "reacquire")) caseReacquire();
  else if (!std::strcmp(name, "wrap")) caseWrap();
  else if (!std::strcmp(name, "step")) caseStep();
  else if (!std::strcmp(name, "demo")) caseDemo();
  else if (!std::strcmp(name, "closed_loop")) caseClosedLoop();
  else {
    std::fprintf(stderr, "unknown case: %s\n", name);
    return 2;
  }
  return 0;
}
