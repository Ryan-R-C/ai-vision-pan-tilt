# Rules

The invariants every change must keep. They were the section "Things to keep consistent" of `AGENTS.md`; they moved here on 2027-01-02 so that the spec gate (`docs/spec/02-rules.md`) tracks the rules and not the file lists and commands around them. The wording is unchanged.

Changing a rule: edit it here, update its hash in `docs/spec/02-rules.md` in the same commit (`sha256sum docs/spec/rules.md`; `test_spec_hashes.py` fails CI if you forget), and say in the pull request which RN changed. That reopens the spec gate until the owner approves again.

## RN-001: `/state` contract shared by three consumers

The `/state` JSON shape (`docs/api.md`) is consumed by both `dashboard/index.html` and `sketch.ino`; a change to one side needs the others (and the docs and tests) updated.

## RN-002: `/state` signals staleness with 503

`/state` returns `503` before the first frame and when no frame arrived for `STALE_AFTER_S` (2 s); the dashboard relies on this to show signal loss.

## RN-003: `/video_feed` is localhost only

`/video_feed` is restricted to localhost.

## RN-004: Coordinate-to-angle formula

The coordinate-to-angle formula (110° pan FOV, 80° tilt FOV, inverted Y) is duplicated in `sketch.ino`, `test_validation.py` and the docs.

## RN-005: Sketch folder files are listed everywhere

Every file of the sketch folder (`sketch.ino` and each local header it `#include`s, such as `pid_controller.h`, `target_loss.h` and `calibration.h`) must be copied in `firmware.yml` and listed in its `paths`, and in the Wokwi copy list (README, AGENTS.md); `test_pid_controller.py` checks the workflow.

## RN-006: PID gains and limits live in `sketch.ino`

The PID gains and limits (`USE_PID`, `PID_KP`, `PID_KI`, `PID_KD`, `PID_MAX_SPEED`, `PID_MAX_DT`) live in `sketch.ino`; `test_pid_controller.py` reads them from there, and `docs/pid-control.md` and the README list them.

## RN-007: Target loss timings live in `sketch.ino`

The target loss/recovery timings (`LOST_AFTER_MS`, `LOST_HOLD_MS`, `RETURN_SPEED`) and the demo loss constants (`DEMO_SIMULATE_LOSS`, `DEMO_CYCLE_MS`, `DEMO_LOSS_MS`) live in `sketch.ino`; `test_target_loss.py` reads them from there, and `docs/architecture.md`, `docs/calibration.md` and the README list them.

## RN-008: Calibration constants live in `sketch.ino`

The calibration sweep constants (`CALIBRATION_MODE`, `CAL_HOLD_MS`, `CAL_SPEED`; `CALIBRATION_MODE` ships as `0`) live in `sketch.ino`; `test_calibration.py` reads them from there, and `docs/calibration.md` and the README list them. `PAN_CENTER`/`TILT_CENTER` are the center trims (no separate offset defines) and `PAN_MIN`/`PAN_MAX`/`TILT_MIN`/`TILT_MAX` the absolute limits; the sweep, the mapping and the return to center all use them.

## RN-009: Licenses

Ultralytics and the YOLO weights are AGPL-3.0; the repo's own code is MIT (`LICENSE`). Mention any new third-party dependency and its license in the README's License section.
