// Host-side test harness for pid_controller.h (the firmware's PID).
//
// Built and run by test_pid_controller.py with the host C++ compiler; it is
// not part of the firmware and is never copied into the sketch folder.
//
// Usage: test_pid_controller <case> <kp> <ki> <kd> <max_speed>
// Prints one "key=value" metric per line; the Python test checks the bounds.
//
// The simulated plant is a servo axis driven by a velocity command u (deg/s)
// with a first-order velocity lag, sampled every DT seconds:
//   v += (u - v) * DT / TAU;  x += v * DT;
// The controller measures x (the angle). The "firmware" case instead uses the
// firmware's own plant from pidServos(): the commanded angle is a pure
// integrator, x += u * DT, clamped to the servo limits.

#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <limits>

#include "pid_controller.h"

namespace {

const float DT = 0.01f;   // s
const float TAU = 0.03f;  // s, velocity lag of the simulated servo
const float BAND = 0.5f;  // deg, "settled" error band

float kp, ki, kd, maxSpeed;

struct Plant {
  float x;
  float v;
  explicit Plant(float x0) : x(x0), v(0.0f) {}
  void step(float u) {
    v += (u - v) * DT / TAU;
    x += v * DT;
  }
};

PidController makePid() { return PidController(kp, ki, kd, -maxSpeed, maxSpeed); }

void print(const char* key, double value) { std::printf("%s=%.9g\n", key, value); }

// Runs `steps` closed-loop steps toward `sp` and prints, with `prefix`:
//   <prefix>settle_step: steps until |error| < BAND for the rest of the run
//                        (-1 if it is outside the band at the end)
//   <prefix>overshoot:   largest excursion past sp, in the direction of travel
//   <prefix>max_abs_u:   largest |u|
void runToSetpoint(PidController& pid, Plant& plant, float sp, int steps, const char* prefix) {
  const float direction = sp >= plant.x ? 1.0f : -1.0f;
  int settle = -1;
  float overshoot = 0.0f;
  float maxAbsU = 0.0f;
  for (int k = 0; k < steps; ++k) {
    float u = pid.update(sp, plant.x, DT);
    plant.step(u);
    if (std::fabs(u) > maxAbsU) maxAbsU = std::fabs(u);
    float past = (plant.x - sp) * direction;
    if (past > overshoot) overshoot = past;
    if (std::fabs(sp - plant.x) < BAND) {
      if (settle < 0) settle = k + 1;
    } else {
      settle = -1;
    }
  }
  char key[64];
  std::snprintf(key, sizeof key, "%ssettle_step", prefix);
  print(key, settle);
  std::snprintf(key, sizeof key, "%sovershoot", prefix);
  print(key, overshoot);
  std::snprintf(key, sizeof key, "%smax_abs_u", prefix);
  print(key, maxAbsU);
}

void caseStep() {
  PidController pid = makePid();
  Plant plant(90.0f);
  runToSetpoint(pid, plant, 130.0f, 600, "");
}

void caseSaturation() {
  PidController pid = makePid();
  print("u_pos", pid.update(1e6f, 0.0f, DT));
  pid.reset();
  print("u_neg", pid.update(-1e6f, 0.0f, DT));
}

void caseWindup() {
  // Large error: the plant is stuck at 70 deg for 5 s while sp = 130.
  PidController pid = makePid();
  float iMax = 0.0f;
  for (int k = 0; k < 500; ++k) {
    pid.update(130.0f, 70.0f, DT);
    if (std::fabs(pid.integralTerm()) > iMax) iMax = std::fabs(pid.integralTerm());
  }
  print("i_max", iMax);

  // Small error (P alone does not saturate): stuck 5 deg short for 30 s. The
  // integral may grow, but only until the output saturates.
  PidController small = makePid();
  float iMaxSmall = 0.0f;
  for (int k = 0; k < 3000; ++k) {
    small.update(130.0f, 125.0f, DT);
    if (std::fabs(small.integralTerm()) > iMaxSmall) iMaxSmall = std::fabs(small.integralTerm());
  }
  print("i_max_small", iMaxSmall);
  print("u_small", small.lastOutput());

  // Release the first plant and move the setpoint.
  Plant plant(70.0f);
  runToSetpoint(pid, plant, 100.0f, 400, "release_");
}

void caseDerivativeKick() {
  // Derivative only, constant measurement, setpoint step: no kick.
  PidController dOnly(0.0f, 0.0f, 1.0f, -maxSpeed, maxSpeed);
  for (int k = 0; k < 10; ++k) dOnly.update(90.0f, 90.0f, DT);
  print("u_kick_d_only", dOnly.update(130.0f, 90.0f, DT));

  // Full gains: build some integral, then step the setpoint with y constant.
  PidController pid = makePid();
  for (int k = 0; k < 50; ++k) pid.update(91.0f, 90.0f, DT);
  print("i_before", pid.integralTerm());
  print("u_first", pid.update(92.0f, 90.0f, DT));
}

void caseReset() {
  PidController pid = makePid();
  Plant plant(90.0f);
  for (int k = 0; k < 200; ++k) plant.step(pid.update(130.0f, plant.x, DT));
  pid.reset();
  print("integral_after_reset", pid.integralTerm());
  print("last_after_reset", pid.lastOutput());
  print("u_after_reset", pid.update(30.0f, 30.0f, DT));
}

void caseBadDt() {
  PidController pid = makePid();
  PidController ref = makePid();
  Plant plant(90.0f);
  for (int k = 0; k < 50; ++k) {
    float y = plant.x;
    float u = pid.update(130.0f, y, DT);
    ref.update(130.0f, y, DT);
    plant.step(u);
  }
  print("u_prev", pid.lastOutput());
  print("u_dt_zero", pid.update(130.0f, plant.x + 5.0f, 0.0f));
  print("u_dt_negative", pid.update(130.0f, plant.x - 5.0f, -0.01f));
  print("u_dt_nan", pid.update(130.0f, plant.x, std::numeric_limits<float>::quiet_NaN()));
  print("u_next", pid.update(130.0f, plant.x, DT));
  print("u_ref", ref.update(130.0f, plant.x, DT));
}

void caseRamp() {
  // Setpoint moves at 6.6 deg/s (a person walking across the frame) for 10 s;
  // report the largest lag over the last 2 s.
  const float rate = 6.6f;
  PidController pid = makePid();
  Plant plant(90.0f);
  float lag = 0.0f;
  for (int k = 0; k < 1000; ++k) {
    float sp = 90.0f + rate * DT * k;
    plant.step(pid.update(sp, plant.x, DT));
    if (k >= 800 && std::fabs(sp - plant.x) > lag) lag = std::fabs(sp - plant.x);
  }
  print("steady_lag", lag);
}

}  // namespace

// Same update as pidServos() in sketch.ino: integrate the speed into the
// commanded angle, then clamp to the servo limits [lo, hi]. Drives toward the
// upper limit (setpoint exactly at hi) and holds there for 10 s, then steps
// back to the middle.
void caseFirmware(float lo, float hi) {
  PidController pid = makePid();
  float x = (lo + hi) / 2.0f;
  int settle = -1;
  float maxX = x;
  float maxIntegral = 0.0f;
  for (int k = 0; k < 1000; ++k) {  // 10 s at the limit
    x += pid.update(hi, x, DT) * DT;
    if (x < lo) x = lo;
    if (x > hi) x = hi;
    if (x > maxX) maxX = x;
    if (std::fabs(pid.integralTerm()) > maxIntegral) maxIntegral = std::fabs(pid.integralTerm());
    if (std::fabs(hi - x) < BAND) { if (settle < 0) settle = k; } else settle = -1;
  }
  print("limit_settle_step", settle);
  print("limit_max_x", maxX);
  print("limit_max_abs_integral", maxIntegral);
  const float mid = (lo + hi) / 2.0f;
  int back = -1;
  float under = 0.0f;
  for (int k = 0; k < 500; ++k) {
    x += pid.update(mid, x, DT) * DT;
    if (x < lo) x = lo;
    if (x > hi) x = hi;
    if (mid - x > under) under = mid - x;
    if (std::fabs(mid - x) < BAND) { if (back < 0) back = k; } else back = -1;
  }
  print("back_settle_step", back);
  print("back_overshoot", under);
}

int main(int argc, char** argv) {
  if (argc != 6) {
    std::fprintf(stderr, "usage: %s <case> <kp> <ki> <kd> <max_speed>\n", argv[0]);
    return 2;
  }
  kp = std::strtof(argv[2], nullptr);
  ki = std::strtof(argv[3], nullptr);
  kd = std::strtof(argv[4], nullptr);
  maxSpeed = std::strtof(argv[5], nullptr);
  print("out_max", maxSpeed);
  print("out_min", -maxSpeed);

  const char* name = argv[1];
  if (!std::strcmp(name, "step")) caseStep();
  else if (!std::strcmp(name, "saturation")) caseSaturation();
  else if (!std::strcmp(name, "windup")) caseWindup();
  else if (!std::strcmp(name, "derivative_kick")) caseDerivativeKick();
  else if (!std::strcmp(name, "reset")) caseReset();
  else if (!std::strcmp(name, "bad_dt")) caseBadDt();
  else if (!std::strcmp(name, "ramp")) caseRamp();
  else if (!std::strcmp(name, "firmware")) caseFirmware(20.0f, 160.0f);
  else {
    std::fprintf(stderr, "unknown case: %s\n", name);
    return 2;
  }
  return 0;
}
