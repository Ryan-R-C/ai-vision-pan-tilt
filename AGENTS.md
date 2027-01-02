# AGENTS.md

Rules and context for any coding agent (and human contributor) working in this repository. `CLAUDE.md` imports this file; keep the two in step.

## What this is

AI Vision Pan/Tilt: a Python "vision bridge" runs YOLO11 detection + pose estimation + ByteTrack on a local video source and serves normalized target coordinates over HTTP/JSON (Flask, port 8000), plus a web dashboard. ESP32 firmware (simulated in Wokwi) polls that JSON and drives a pan/tilt pair of servos, an SSD1306 OLED and three status LEDs. See `README.md` and `docs/architecture.md`.

## Layout

- `vision_bridge.py` - the whole Python side: `VisionBridge` (capture, YOLO, target selection, Flask routes) and the CLI (`parse_args`, `main`).
- `dashboard/index.html` - single static page with inline `<script>`, served at `/dashboard`; polls `/state`, shows `/video_feed`, locks/unlocks targets (detection list, or clickable boxes over the video).
- `sketch.ino` - ESP32 firmware (Arduino C++). `diagram.json` - Wokwi circuit. `libraries.txt` - Arduino libraries for Wokwi.
- `pid_controller.h` - the firmware's PID controller (plain C++, no Arduino dependency), included by `sketch.ino`; see `docs/pid-control.md`.
- `target_loss.h` - the firmware's target loss/recovery logic (tracking -> holding -> returning to center, demo loss cycle; plain C++, no Arduino dependency), included by `sketch.ino`; see "Target Loss and Recovery" in `docs/architecture.md`.
- `calibration.h` - the firmware's servo calibration sweep (`CALIBRATION_MODE 1`: fixed, looping schedule of center and limit poses; plain C++, no Arduino dependency), included by `sketch.ino`; see Step 7 of `docs/calibration.md`.
- `test_vision_bridge.py` - Flask API tests (no models loaded; uses dummy model paths).
- `test_api_docs.py` - checks that `docs/api.md` keeps up with the HTTP API in `vision_bridge.py` (routes, `/state` fields, error bodies) and that this file and the README name every test file; reads the files as text.
- `test_camera_reconnect.py` - what the capture loop does when the source stops giving frames (webcam/RTSP reopened with a growing wait, video file looped back to its first frame, `stop()` while waiting); capture device and models faked.
- `test_pose_keypoints.py` - pose keypoints reach the matching tracked detection, paired by box overlap (the pose model is not tracked); fake model results, no models needed.
- `test_dashboard_signal_loss.py` - runs the dashboard's inline script in Node against a scripted `/state`; skipped when `node` is missing.
- `test_dashboard_targets.py` - same Node approach for the dashboard's multi-target list (row content, order, lock/unlock buttons).
- `test_dashboard_aim.py` - same Node approach for the dashboard's "Aim at" selector (`PUT /aim/<part>`).
- `test_dashboard_click_to_lock.py` - same Node approach for click-to-lock on the video (box placement under `object-fit: contain`, lock/unlock on click, overlay cleared on signal loss, feed error and for remote viewers).
- `test_dashboard_remote_viewer.py` - same Node approach for the dashboard opened from another machine (`/video_feed` answers 403 off the server machine): the page says the video is local-only and never requests it.
- `test_aim_point.py` - `aim_point()`: the aim point from pose keypoints (part to keypoints, confidence threshold, fallback to the box center).
- `test_aim_hold.py` - `AimHold`: the brief hold of the aim offset relative to the box when the part's keypoints are unsure (`AIM_HOLD_S`, expiry, track/part change, flicker).
- `test_validation.py` - quick logic checks (coordinate conversion, JSON shape, smoothing, servo limits); also runnable as a script.
- `test_pid_controller.py` + `test_pid_controller.cpp` - compiles `pid_controller.h` with the host C++ compiler and runs it against a simulated servo axis, using the gains from `sketch.ino`; skipped when neither `g++` nor `c++` is installed.
- `test_target_loss.py` + `test_target_loss.cpp` - same approach for `target_loss.h` (phase timing, millis() wrap, return to center in closed loop with the PID), using the defines from `sketch.ino`; the compiled tests are skipped without `g++`/`c++`, the wiring checks always run.
- `test_calibration.py` + `test_calibration.cpp` - same approach for `calibration.h` (pose sequence, pose timing, millis() wrap, center clamping, ramped sweep reaching each pose in time), using the defines from `sketch.ino`; the compiled tests are skipped without `g++`/`c++`, the wiring checks always run.
- `test_trama_config.py` - `.trama/config.toml` and `tools/check.py`: `check_command` runs without a shell, `code_paths` covers every app file (the firmware headers included), and the check script stops at the first failing step.
- `test_spec_hashes.py` - the sha256 of each source in `docs/spec/02-rules.md` matches the file (a rule change without its hash update fails CI), and the RN IDs in `docs/spec/rules.md` are unique and sequential.
- `tools/check.py` - the project check (ruff errors only, then pytest), one command for `[app] check_command` in `.trama/config.toml` and for humans.
- `docs/` - `architecture.md`, `api.md`, `calibration.md`, `pid-control.md`, `study-guide.py`; `spec/` (Trama: briefing, current state, `rules.md` with the invariants, `02-rules.md` with their hashes) and `adr/`.
- `PYTHON_SETUP.md`, `STUDY_NOTES.md` - setup and study notes.
- `.github/workflows/` - CI: `tests.yml` (pytest), `firmware.yml` (compiles the sketch for the ESP32 with arduino-cli), `lint.yml` (ruff).

## Commands (verified)

```bash
# Setup (Python 3.10+; CI tests 3.10 and 3.12, .python-version pins 3.12)
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt          # ultralytics pulls in PyTorch (large)

# Tests, exactly as CI runs them
pip install -r requirements.txt pytest
pytest

# Full check: ruff (errors only, as lint.yml) then pytest; needs ruff installed
python tools/check.py

# Quick checks (runs this file with pytest)
python test_validation.py                 # prints "All tests passed! ✓"

# Run the bridge and dashboard (needs a camera, video file or RTSP URL)
python vision_bridge.py --source 0        # or --source video.mp4 / rtsp://...
python vision_bridge.py --help            # all options (--model-det, --model-pose, --conf, --iou, --device, --host, --port, --aim)
# then open http://localhost:8000/dashboard ; JSON at http://localhost:8000/state

# Study guide
python docs/study-guide.py
```

The first real run downloads `yolo11n.pt` / `yolo11n-pose.pt` (git-ignored via `*.pt`). The tests do not need the weights, a camera or network.

ESP32 simulation (manual, in the browser): open a new Wokwi ESP32 project (https://wokwi.com/projects/new/esp32), copy in `sketch.ino`, `diagram.json` and `libraries.txt`, add `pid_controller.h`, `target_loss.h` and `calibration.h` as new files, keep `#define DEMO_MODE 1` and press Play (figure-8 demo). `#define DEMO_MODE 0` makes the ESP32 poll `http://host.wokwi.internal:8000/state`, which needs the Wokwi Private IoT Gateway (paid). The firmware is compiled for the ESP32 in CI by `.github/workflows/firmware.yml` (arduino-cli); the PID controller, the target loss/recovery logic and the calibration sweep are unit-tested on the host by `test_pid_controller.py`, `test_target_loss.py` and `test_calibration.py`. There is no automated test of the rest of the firmware (display, LEDs, Wi-Fi, HTTP, servo output).

## Things to keep consistent

The invariants (the `/state` contract, the 503 on stale frames, the localhost-only video feed, the coordinate formula, the sketch-folder file lists, where the PID, target-loss and calibration constants live, and the licenses) are in `docs/spec/rules.md` as RN-001 to RN-009. Read them before any change to the bridge, the dashboard, the firmware, the workflows or the dependencies. A rule change goes there, with its hash updated in `docs/spec/02-rules.md`.

## Conventions

- Everything committed is in English: docs, comments, commit messages, PR text. Existing Portuguese comments in `sketch.ino` and `libraries.txt` predate this rule. Never rename code identifiers just to translate them.
- Commit messages follow Conventional Commits (`feat:`, `fix(dashboard):`, `docs:` ...), as in `git log`.

## Workflow

- One branch per task, one pull request per branch. `main` is the working branch; the GitHub default branch `master` holds only the initial commit.
- Pull requests are stacked: the first one targets `main`, and each new one branches from, and targets, the branch of the previous pull request that is still open. Each description states its position and the merge order, e.g. "Stack: 2 of 3, base #31; merge #31 first, then switch this PR's base to `main`".
- The repository does not delete head branches on merge, so a stacked pull request whose base was merged would land on the old branch. Right after a base pull request is merged, switch the next one's base to `main` and check its CI and conflicts again. If a pull request did land on an old branch, open a pull request from that branch to `main` to bring it over.
- Never push directly to `main`, and never merge: the owner merges.
- Definition of done: CI (`Python Tests`) is green and the pull request has no conflict with its base. Only then present it for merge.
- Work as a small team: a planner designs the step, an implementer writes it test-first, a reviewer checks it (and tries mutations) before the pull request is opened.
- Decisions that belong to the owner (merges, spec approval, hardware calibration, demo recordings) are listed for the owner, never taken.
