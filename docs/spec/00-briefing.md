# Briefing (adoption)

AI Vision Pan/Tilt already existed when it adopted Trama, on 2026-12-23. In Trama, the briefing is the request as written: the passage below is the project's own description, copied from `AGENTS.md`.

> AI Vision Pan/Tilt: a Python "vision bridge" runs YOLO11 detection + pose estimation + ByteTrack on a local video source and serves normalized target coordinates over HTTP/JSON (Flask, port 8000), plus a web dashboard. ESP32 firmware (simulated in Wokwi) polls that JSON and drives a pan/tilt pair of servos, an SSD1306 OLED and three status LEDs. See `README.md` and `docs/architecture.md`.

The map of what already exists is in `00-current-state.md`, and the rules in `02-rules.md`.
