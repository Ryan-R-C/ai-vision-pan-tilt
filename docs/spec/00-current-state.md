# Current state (adoption)

Map of AI Vision Pan/Tilt when it adopted Trama (2026-12-23), without changing app code, as Trama's adoption mode requires.

## Stack

Python vision bridge (`vision_bridge.py`: YOLO11 detection and pose, ByteTrack, Flask on port 8000), a static web dashboard (`dashboard/index.html`), and ESP32 firmware in Arduino C++ (`sketch.ino`) simulated in Wokwi (`diagram.json`, `libraries.txt`).

## Check

`ruff check --isolated --select E4,E7,E9,F . && pytest` at adoption. Since then `python tools/check.py` runs the same two steps as one command, because Trama's end-of-turn hook runs `check_command` without a shell.

## Tests

`pytest` runs the Flask API tests, the logic checks and the dashboard tests (these need `node` and are skipped without it). CI runs pytest (`.github/workflows/tests.yml`), ruff (`lint.yml`) and a firmware compile (`firmware.yml`). The tests need no camera, model weights or network.

## Sources of truth

- `AGENTS.md`: layout, verified commands, conventions and workflow
- `docs/spec/rules.md`: the invariants, RN-001 to RN-009 (moved out of `AGENTS.md` on 2027-01-02)
- `docs/api.md`: the `/state` JSON contract shared by the bridge, the dashboard and the firmware
- Plan: the "Roadmap" section of `README.md`.

## Project skills and hooks

None.

## Known gaps

Running the bridge for real needs a camera or video file and downloads the YOLO weights; the ESP32 network mode needs the paid Wokwi gateway. There is no automated firmware test beyond the compile.
