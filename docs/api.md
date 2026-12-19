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
| `keypoints` | array | - | 17x [x, y, conf] (pose only) |
| `bbox` | array | 0.0-1.0 | [x1, y1, x2, y2] normalized corners |

### Example
```bash
curl http://localhost:8000/state | jq
```

---

## POST /target/{track_id}

Lock tracking onto a specific object by track ID.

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
  "running": true,
  "camera": "ok"
}
```

`camera` is `"lost"` while the bridge is reconnecting to a webcam or stream that stopped sending frames.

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
  "version": "1.0.0",
  "endpoints": {
    "state": "GET /state",
    "lock_target": "POST /target/<track_id>",
    "unlock_target": "DELETE /target",
    "health": "GET /health"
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
| 503 | Service Unavailable | No frame processed yet (startup) |
| 503 | Service Unavailable | `{"error": "Camera signal lost"}`: camera disconnected or no new frame for 2 s; the bridge keeps trying to reconnect |
| 404 | Not Found | Invalid endpoint |
| 500 | Internal Error | JSON parsing failure |