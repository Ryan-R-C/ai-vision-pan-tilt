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
    "bbox": [0.68, 0.37, 0.78, 0.47]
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
| `detections` | array | All tracked objects |
| `primary_target` | object/null | Currently selected tracking target |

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
| `keypoints` | array/null | - | 17x [x, y, conf] (pose only); `null` when no pose matched the track |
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

Annotated camera image as an MJPEG stream (`multipart/x-mixed-replace; boundary=frame`), used by the dashboard.

- Only answers requests from the server machine itself (`127.0.0.1` or `::1`). Any other client gets `403` with `{"error": "Video feed restricted to localhost"}`.
- The stream ends when the last frame is older than 2 s (camera signal lost); requested before the first frame, it ends at once with no image. Clients must open a new request once `/state` answers 200 again; the dashboard does this by itself.

### Example
```bash
# on the server machine
curl -s http://localhost:8000/video_feed --output - | head -c 200
```

---

## GET /dashboard

Web dashboard (HTML page): live video, detection list, target lock and unlock. It polls `/state` and uses `/video_feed`, `POST /target/{track_id}` and `DELETE /target`.

Opened from another machine on the network, the page loads and the state, list and lock buttons work, but the video does not (see `/video_feed`).

```
http://localhost:8000/dashboard
```

Files in `dashboard/` are also served as static files under `/dashboard_static/<filename>`.

---

## POST /target/{track_id}

Lock tracking onto a specific object by track ID. The lock holds until `DELETE /target`.

`POST /target/{track_id}` and `DELETE /target` have no authentication, and the server listens on `0.0.0.0` by default (`--host`), so any device that can reach the port can change the target. Only `/video_feed` is restricted to localhost. Use `--host 127.0.0.1` to keep the whole API local.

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
    "health": "GET /health",
    "dashboard": "GET /dashboard"
  }
}
```

---

## ESP32 State Interpretation

The ESP32 expects `primary_target` from `/state`:

```cpp
// Pseudocode for ESP32 HTTP parsing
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
| 403 | Forbidden | `/video_feed` requested from another machine |
| 503 | Service Unavailable | `/state` with no frame yet (startup) or camera signal lost (last frame older than 2 s) |
| 404 | Not Found | Invalid endpoint, or a non-integer `track_id` in `POST /target/{track_id}` |
| 405 | Method Not Allowed | Wrong method for an endpoint (e.g. `GET /target`) |
| 500 | Internal Server Error | Unhandled server error |
