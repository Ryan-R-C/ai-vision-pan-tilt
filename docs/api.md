# HTTP API Reference

Base URL: `http://localhost:8000`

## GET /state

Returns current tracking state as JSON.

### Response
```json
{
  "timestamp": 1234567890.123,
  "frame_width": 640,
  "frame_height": 480,
  "fps": 24.5,
  "locked_track_id": null,
  "aim_part": "body",
  "detections": [
    {
      "present": true,
      "label": "person",
      "kind": "person",
      "confidence": 0.94,
      "track_id": 1,
      "cx": 0.73,
      "cy": 0.42,
      "keypoints": [
        [0.23, 0.15, 0.91],
        [0.21, 0.14, 0.88],
        ...
      ],
      "bbox": [0.68, 0.37, 0.78, 0.47]
    }
  ],
  "primary_target": {
    "present": true,
    "label": "person",
    "kind": "person",
    "confidence": 0.94,
    "track_id": 1,
    "cx": 0.73,
    "cy": 0.42,
    "keypoints": [[...]],
    "bbox": [0.68, 0.37, 0.78, 0.47],
    "aim": "body",
    "aim_held": false
  }
}
```

### Response Fields

| Field | Type | Description |
|-------|------|-------------|
| `timestamp` | float | Unix timestamp (seconds) |
| `frame_width` | int | Image width in pixels |
| `frame_height` | int | Image height in pixels |
| `fps` | float | Current processing FPS |
| `locked_track_id` | int/null | Track ID manually locked with `POST /target/{track_id}`; `null` when selection is automatic. The lock stays until `DELETE /target`, even if that ID leaves the frame (then `primary_target` is `null`) |
| `aim_part` | string | Body part chosen with `PUT /aim/{part}` or `--aim` (`body`, `head`, `shoulders`, `hips`, `hands`); present even when `primary_target` is `null` |
| `detections` | array | All tracked objects |
| `primary_target` | object/null | Currently selected tracking target, a Detection Object with its aim point applied (see below) |

`primary_target.cx` / `cy` are the **aim point**: the point on the target that the servos should point at, worked out from its pose keypoints for the chosen `aim_part` (see `GET /aim`). `primary_target` also has an extra field `aim` (string) naming the part actually used; it is `body` when the chosen part is `body` or when the aim fell back to the box center. It also has `aim_held` (boolean): `true` when the aim point is the part's last confident position held for a moment while its keypoints are unsure (see "How the aim point is computed" under `GET /aim`), `false` otherwise. `detections[].cx` / `cy` are always box centers. Both changes only add or reinterpret fields, so a client that reads `cx` / `cy` (like `sketch.ino`) needs no change.

### Detection Object Fields

| Field | Type | Range | Description |
|-------|------|-------|-------------|
| `present` | bool | - | Target visibility |
| `label` | string | - | Class name (e.g., "person", "cat") |
| `kind` | string | - | Category: "person", "animal", "object" |
| `confidence` | float | 0.0-1.0 | Detection confidence |
| `track_id` | int | - | Persistent unique ID |
| `cx` | float | 0.0-1.0 | Normalized center X |
| `cy` | float | 0.0-1.0 | Normalized center Y |
| `keypoints` | array/null | - | 17x [x, y, conf] (pose only); `null` when no pose matched the track. A keypoint the model returns with a non-finite value is sent as `[0, 0, 0]`, so the JSON stays valid |
| `bbox` | array | 0.0-1.0 | [x1, y1, x2, y2] normalized corners |

### Errors

`/state` never returns an old state. When there is no fresh frame it answers 503 with a JSON body and no tracking data:

| Body | When |
|------|------|
| `{"error": "No frame processed yet"}` | Startup, before the first frame |
| `{"error": "Camera signal lost"}` | The last processed frame is older than 2 s (`STALE_AFTER_S`), e.g. the camera was unplugged or a stream stopped delivering frames (a video file rewinds at its end instead) |

`sketch.ino` counts any non-200 answer (and a 200 whose `primary_target` is `null`) as a failed poll: it keeps the last target for up to 2 s and then sets `present = false`.

### Example
```bash
curl http://localhost:8000/state | jq
```

---

## GET /video_feed

Camera image as an MJPEG stream (`multipart/x-mixed-replace; boundary=frame`), used by the dashboard. The frames are sent as captured, without boxes drawn.

- Only answers requests from the server machine itself (`127.0.0.1` or `::1`). Any other client gets `403` with `{"error": "Video feed restricted to localhost"}`.
- The stream ends when the last frame is older than 2 s (camera signal lost); requested before the first frame, it ends at once with no image. Clients must open a new request once `/state` answers 200 again; the dashboard does this by itself.

### Example
```bash
# on the server machine
curl -s http://localhost:8000/video_feed --output - | head -c 200
```

---

## GET /dashboard

Web dashboard (HTML page): live video, detection list, target lock and unlock. Each tracked detection's `bbox` is drawn as a clickable box over the video (scaled to the letterboxed image): clicking a box sends `POST /target/{track_id}`, clicking the locked box sends `DELETE /target`, and the page then polls `/state` at once. No boxes are drawn while there is no video (signal loss, a failed stream, or a viewer on another machine, where `/video_feed` is not served). It polls `/state` and uses `/video_feed`, `POST /target/{track_id}`, `DELETE /target` and `PUT /aim/{part}` (the "Aim at" selector). At load it also reads `GET /aim` once, so the selector shows the part in use even while `/state` answers `503` (before the first frame or during camera signal loss); if the server could not be reached for that request, it reads `GET /aim` once more on the first poll that reaches the server again. After that the selector follows `aim_part` from `/state`.

Opened from another machine on the network, the page loads and the state, list and lock buttons work, but the video does not (see `/video_feed`).

```
http://localhost:8000/dashboard
```

Files in `dashboard/` are also served as static files under `/dashboard_static/<filename>`.

---

## POST /target/{track_id}

Lock tracking onto a specific object by track ID. The lock holds until `DELETE /target`.

`POST /target/{track_id}`, `DELETE /target` and `PUT /aim/{part}` have no authentication, and the server listens on `0.0.0.0` by default (`--host`), so any device that can reach the port can change the target or the aim part. Only `/video_feed` is restricted to localhost. Use `--host 127.0.0.1` to keep the whole API local.

### Example
```bash
curl -X POST http://localhost:8000/target/1
```

### Response
```json
{
  "locked": true,
  "track_id": 1
}
```

---

## DELETE /target

Release manual lock and return to automatic target selection.

### Example
```bash
curl -X DELETE http://localhost:8000/target
```

### Response
```json
{
  "locked": false
}
```

---

## GET /aim

The body part `primary_target` aims at, and the parts that can be chosen.

### Example
```bash
curl http://localhost:8000/aim
```

### Response
```json
{
  "aim_part": "body",
  "parts": ["body", "head", "shoulders", "hips", "hands"]
}
```

### How the aim point is computed

Each part maps to COCO pose keypoints (indices into `keypoints`):

| Part | Keypoints |
|------|-----------|
| `body` | none: the bounding-box center (default; the behaviour before aim parts existed) |
| `head` | 0-4: nose, left/right eye, left/right ear |
| `shoulders` | 5, 6: left/right shoulder |
| `hips` | 11, 12: left/right hip |
| `hands` | 9, 10: left/right wrist (both hands averaged) |

Only keypoints with confidence `c >= 0.5` (`AIM_MIN_KEYPOINT_CONF`) are used. The aim point is their confidence-weighted mean, clamped to 0.0-1.0:

```
cx = Σ(c_i · x_i) / Σ c_i        cy = Σ(c_i · y_i) / Σ c_i
```

If the part is `body`, the target has no keypoints (`keypoints` is `null`, e.g. a non-person or no matched pose), or none of the part's keypoints reaches 0.5, the aim falls back to the box center and `primary_target.aim` is `body`. Keypoints with a non-finite value are skipped.

To avoid jumps when a part's confidence hovers around 0.5, the bridge remembers the part's last confident position relative to the primary target's bounding box (`AIM_HOLD_S` = 0.5 s). While that part's keypoints are below 0.5, the aim keeps that offset and moves with the box; `aim` still names the part and `aim_held` is `true`. The hold is not renewed: after 0.5 s without a confident frame, or when the target's track ID or the aim part changes, the aim falls back to the box center. A part that is confident only in brief spikes can still alternate (about 0.5 s on the part per spike); use `body` or a part that stays visible.

---

## PUT /aim/{part}

Choose the body part to aim at; `part` is one of the names listed by `GET /aim`. The setting applies to the next `/state` answer and lasts until changed or the bridge restarts (the start value comes from `--aim`, default `body`).

Like the target lock, `PUT /aim/{part}` has no authentication (see `POST /target/{track_id}`).

### Example
```bash
curl -X PUT http://localhost:8000/aim/head
```

### Response
```json
{
  "aim_part": "head"
}
```

An unknown part answers `400` and leaves the setting unchanged:

```json
{
  "error": "Unknown aim part",
  "parts": ["body", "head", "shoulders", "hips", "hands"]
}
```

---

## GET /health

Health check endpoint.

### Example
```bash
curl http://localhost:8000/health
```

### Response
```json
{
  "status": "ok",
  "running": true
}
```

`running` is `true` while the capture loop runs. It is `false` before the
bridge starts, after it is stopped, and after the loop ended by itself: a
video file that ran out of frames, or an unhandled processing error (the
error is printed to the console).

---

## GET /

Root endpoint with API documentation.

### Example
```bash
curl http://localhost:8000/
```

### Response
```json
{
  "name": "AI Vision Pan/Tilt Bridge",
  "version": "1.1.0",
  "endpoints": {
    "state": "GET /state",
    "video_feed": "GET /video_feed",
    "lock_target": "POST /target/<track_id>",
    "unlock_target": "DELETE /target",
    "aim": "GET /aim",
    "set_aim": "PUT /aim/<part>",
    "health": "GET /health",
    "dashboard": "GET /dashboard"
  }
}
```

---

## ESP32 State Interpretation

The ESP32 expects `primary_target` from `/state`:

```cpp
// Pseudocode for ESP32 HTTP parsing (cx/cy are the aim point, see GET /aim)
JsonObject target = json["primary_target"];
if (target["present"].as<bool>()) {
    float cx = target["cx"].as<float>();
    float cy = target["cy"].as<float>();
    // Convert to servo angles
    pan = 90 + (cx - 0.5) * 110;
    tilt = 90 + (0.5 - cy) * 80;
}
```

---

## Status Code Reference

| Code | Meaning | When |
|------|---------|------|
| 200 | OK | Request successful |
| 400 | Bad Request | `PUT /aim/{part}` with an unknown part |
| 403 | Forbidden | `/video_feed` requested from another machine |
| 503 | Service Unavailable | `/state` with no frame yet (startup) or camera signal lost (last frame older than 2 s) |
| 404 | Not Found | Invalid endpoint, or a non-integer `track_id` in `POST /target/{track_id}` |
| 405 | Method Not Allowed | Wrong method for an endpoint (e.g. `GET /target`, `POST /aim/{part}`) |
| 500 | Internal Server Error | Unhandled server error |
