# SOLID Principles for AI Vision Pan/Tilt

## Overview
This project applies SOLID principles to ensure maintainable, extensible code for the AI Vision Pan/Tilt system. Each principle is implemented consciously in the codebase.

## S - Single Responsibility Principle

### Principle
A class should have only one reason to change — it should do one thing and do it well.

### Implementation

#### `VisionBridge` class (`vision_bridge.py`)
**Responsibility**: Bridge capture → YOLO → Tracking → HTTP exposure
- Loads models (`load_models()`)
- Opens video source (`open_source()`)
- Processes frames (`process_frame()`, `run_loop()`)
- Exposes state via HTTP (`_setup_routes()`, `start()`)

**What it DOES NOT do**:
- Does not handle UI rendering (handled by dashboard HTML)
- Does not handle file I/O beyond video capture
- Does not handle hardware interaction (ESP32 communication is separate)

#### `Detection` dataclass (`vision_bridge.py`)
**Responsibility**: Hold detection data only
- Stores detection metadata (bbox, confidence, track_id, keypoints)
- No logic, no processing, no HTTP concerns

#### `FrameState` dataclass (`vision_bridge.py`)
**Responsibility**: Hold frame state snapshot
- timestamp, frame dimensions, detections, primary_target, fps
- Pure data container, no methods

#### Separation of Concerns
- **Model loading**: `load_models()` — YOLO instantiation and setup
- **Frame processing**: `process_frame()` — detection + pose + tracking logic
- **State management**: Shared `_state_lock` + `_current_state` — thread-safe exposure
- **HTTP serving**: Flask routes — purely network/HTTP concerns
- **Dashboard UI**: `dashboard/index.html` — purely frontend concerns

### Violation to Avoid
```python
# ❌ BAD: Mixing concerns
class BadExample:
    def process_frame(self, frame):
        # Detection logic
        # DB save
        # HTTP response
        # File write
        pass
```

---

## O - Open/Closed Principle

### Principle
Software entities should be open for extension but closed for modification.

### Implementation

#### Extension via Configuration, Not Modification

##### Model Configuration
```python
# ✅ GOOD: Add new models without modifying VisionBridge
bridge = VisionBridge(model_det="yolo11n.pt", model_pose="yolo11n-pose.pt")
# vs
# ❌ BAD: Modifying __init__ every time a new model is added
```

##### New Detection Kind
```python
# ✅ GOOD: Add new kind via classification, not code changes
def _classify_kind(self, class_id, class_name):
    person_classes = {"person"}
    animal_classes = {"bird", "cat", "dog"}  # Add "elephant" later without code change
    if class_name in person_classes:
        return "person"
    elif class_name in animal_classes:
        return "animal"
    return "object"
```

##### New API Endpoints
```python
# ✅ GOOD: Add route without touching existing logic
@self.app.route("/new-endpoint")
def new_endpoint():
    # Use existing _state_lock, _current_state
    pass

# ❌ BAD: Modifying _setup_routes() signature each time
```

#### Open for Extension
- New detection types via `_classify_kind()` returning new strings
- New models via constructor parameters
- New dashboard features via HTML/JS (no Python changes needed)
- WebSocket events via `SOCKETIO_AVAILABLE` flag

#### Closed for Modification
- Core `process_frame()` signature unchanged
- `Detection`/`FrameState` dataclass fields — adding new fields requires updating `_state_to_dict()`, but the method is designed to iterate over dataclass fields dynamically
- Flask app routes — adding new endpoints adds, doesn't modify existing

---

## L — Liskov Substitution Principle

### Principle
Subtypes must be substitutable for their base types without altering correctness.

### Implementation

#### Interface Consistency
All models follow the same YOLO API pattern:
```python
# All YOLO models support .track(), .(), with consistent params
det_results = self.model_det.track(frame, conf=..., iou=..., persist=..., verbose=..., device=...)
pose_results = self.model_pose(frame, conf=..., verbose=..., device=...)
```

#### Substitution Example
```python
# ✅ GOOD: Any YOLO model can substitute another
bridge = VisionBridge(model_det="yolo11n.pt")  # Could be "yolo8n.pt" or custom model
bridge.load_models()  # Works identically

# ✅ GOOD: Device substitution
# bridge = VisionBridge(..., device="cpu")  # vs "cuda" — same code path
```

#### Violation to Avoid
```python
# ❌ BAD: Model with different API
class BadModel:
    def detect(self, frame):  # Different name signature
        pass

# Can't substitute into VisionBridge.process_frame()
```

---

## I — Interface Segregation Principle

### Principle
Clients should not be forced to depend on interfaces they don't use.

### Implementation

#### Fine-Grained Endpoints (Flask Routes)
Users can hit only the endpoints they need:

| User Type | Endpoints Used |
|---|---|
| Dashboard UI | `/dashboard`, `/state`, `/health` |
| Target Locking | `/target/<id>` (POST), `/target` (DELETE) |
| Health Monitoring | `/health` |
| API Consumers | `/` (auto-documented) |

#### Optional Features
```python
# ✅ GOOD: WebSocket optional — don't force dependency
self.socketio = None  # Default: disabled
if SOCKETIO_AVAILABLE:
    self.socketio = SocketIO(self.app, cors_allowed_origins="*")
# Users without flask-socketio still get full HTTP API

# ✅ GOOD: Device optional — default to cpu
self.device = device if device != "auto" else "cpu"
# Users without GPU still run the system

# ✅ GOOD: Model paths optional — defaults provided
model_det: str = "yolo11n.pt"  # Works out-of-the-box
```

#### Segregated Interfaces
- **HTTP-only client**: Uses `/state`, `/target`, `/health` — never needs WebSocket
- **Real-time client**: Can opt into WebSocket via `flask-socketio`
- **Dashboard user**: Sees live data via polling or WebSocket (optional)
- **Programmatic user**: Calls REST endpoints directly

---

## D — Dependency Inversion Principle

### Principle
High-level modules should not depend on low-level modules. Both should depend on abstractions.

### Implementation

#### Abstraction: `FrameState` dataclass
```python
# High-level module (VisionBridge) depends on abstraction
class VisionBridge:
    def _state_to_dict(self, state: FrameState) -> Dict[str, Any]:
        # Uses FrameState structure, not dict details
        return {
            "timestamp": state.timestamp,
            "detections": [asdict(d) for d in state.detections],
            "primary_target": asdict(state.primary_target) if state.primary_target else None,
        }
```

#### Implementation: `Detection` dataclass
```python
# Low-level module implements the abstraction
@dataclass
class Detection:
    present: bool
    label: str
    kind: str
    confidence: float
    track_id: int
    cx: float
    cy: float
    keypoints: Optional[List[List[float]]] = None
    bbox: Optional[List[float]] = None
```

#### Dependency Direction
```
┌─────────────────────────────────────────┐
│         FrameState / Detection          │  ← Abstraction (depended upon)
├─────────────────────────────────────────┤
│        VisionBridge _state_to_dict()    │  ← High-level uses abstraction
├─────────────────────────────────────────┤
│  YOLO model results → Detection objects │  ← Low-level implements
└─────────────────────────────────────────┘
```

#### Inversion Example
```python
# ✅ GOOD: VisionBridge depends on FrameState abstraction
# It doesn't care how Detection is constructed internally
# It only knows the fields it needs via asdict()

# ❌ BAD: VisionBridge constructs dicts directly
# def bad_method(self):
#     return {"cx": ..., "cy": ...}  # Hardcoded fields, fragile
```

#### Benefits
- Can swap `Detection` structure without changing `_state_to_dict()` signature
- Can add fields to dataclasses and update `_state_to_dict()` in one place
- Tests depend on abstractions (`FrameState`), not concrete dict shapes

---

## Summary Table

| Principle | Key Implementation | Violation Example |
|---|---|---|
| **S** | `VisionBridge` has one job: bridge capture→tracking→HTTP | Mixing DB/file/HTTP logic in one class |
| **O** | Add models/kinds/API via config, not code changes | Modifying `__init__` every time |
| **L** | All YOLO models follow same API; device substitution works | Model with different method signatures |
| **I** | Clients choose endpoints; WebSocket optional | Forcing all clients to use WebSocket |
| **D** | `FrameState`/`Detection` as abstractions | Hardcoded dict construction throughout |

---

## Quick Checklist

- [ ] Does `VisionBridge` have only one reason to change? (S)
- [ ] Can I add a new model without modifying `VisionBridge.__init__`? (O)
- [ ] Can I substitute one YOLO model for another without code changes? (L)
- [ ] Do clients depend only on endpoints they use? (I)
- [ ] Do high-level modules depend on abstractions (`FrameState`), not low-level dict construction? (D)