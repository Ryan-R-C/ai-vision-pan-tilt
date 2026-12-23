#!/usr/bin/env python3
"""
Study Guide: AI Vision Pan/Tilt
=================================
This guide breaks down the project into learnable modules.
Complete each module before moving to the next.

Estimated time: 4-6 hours for beginners
"""

# ============== MODULE 1: Computer Vision Basics ==============
"""
KEYWORDS: OpenCV, YOLO, Object Detection, Keypoints

1.1 Frame Capture
- OpenCV VideoCapture class
- Different sources: webcam (0), file, RTSP stream
- Exercise: Capture 100 frames, display in window

1.2 Object Detection
- YOLO (You Only Look Once) architecture
- Bounding boxes: [x, y, width, height]
- Confidence scores: 0.0-1.0
- Exercise: Run YOLO on sample images, examine outputs

1.3 Keypoint Detection (Pose Estimation)
- 17 COCO keypoints (human body joints)
- Normalized coordinates (0.0-1.0)
- Exercise: Draw keypoints on detected poses
"""


# ============== MODULE 2: Tracking & Persistence ==============
"""
KEYWORDS: ByteTrack, Track ID, Object Persistence

2.1 What is Tracking?
- Following same object across frames
- Assign persistent ID to each object
- Why not just detect? (occlusions, lighting changes)

2.2 ByteTrack Algorithm
- Uses Kalman Filter + Hungarian Algorithm
- Associates detections between frames
- Produces track_id for each object
- Exercise: Count unique track_ids in video

2.3 Normalized Coordinates
- cx, cy = 0.0 to 1.0 (relative to image size)
- Easy to map to different resolutions
- cx > 0.5 = right half of image
"""


# ============== MODULE 3: HTTP Server & JSON ==============
"""
KEYWORDS: Flask, REST API, JSON, Threading

3.1 Flask Basics
- @app.route decorator
- jsonify() for JSON responses
- Threading for concurrent requests
- Exercise: Create /health endpoint

3.2 JSON Response Structure
{
    "present": true,        // Is target visible?
    "label": "person",      // Object class
    "confidence": 0.94,     // Detection confidence
    "track_id": 1,          // Persistent identifier
    "cx": 0.73,             // Normalized center X
    "cy": 0.42              // Normalized center Y
}
- Practice writing JSON by hand
- Exercise: Parse JSON response in Python

3.3 Client-Server Pattern
- Computer (server) provides data
- ESP32 (client) requests data
- HTTP GET request every ~100ms
- Exercise: curl / state endpoint
"""


# ============== MODULE 4: Servo Control ==============
"""
KEYWORDS: PWM, Servo angles, Pan/Tilt, Smoothing

4.1 How Servos Work
- PWM signal: 50Hz, 1-2ms pulse width
- 0° = 0.5ms, 180° = 2.5ms
- ESP32Servo library abstracts this
- Exercise: Move servo 0° -> 180° -> 0°

4.2 Pan/Tilt Mechanics
- Pan: horizontal rotation (GPIO 18)
- Tilt: vertical rotation (GPIO 19)
- Mechanical stops limit travel
- Exercise: Find servo limits

4.3 Coordinate Conversion
pan_angle = 90 + (cx - 0.5) * 110
tilt_angle = 90 + (0.5 - cy) * 80
- cx,cy normalized (0-1)
- pan centered at 90°
- Y axis inverted (image top = tilt up)
- Exercise: Convert (0.5, 0.5) -> (90, 90)

4.4 Smoothing (with USE_PID 0; the default is PID, see 6.1)
- Linear interpolation: new = old + (target - old) * factor
- factor = 0.15 means 15% toward target per frame
- Prevents jitter and mechanical shock
- Exercise: Test factor values 0.05 vs 0.5
"""


# ============== MODULE 5: Integration ==============
"""
KEYWORDS: HTTP Client, JSON parsing, State machine

5.1 HTTP Client (ESP32)
- WiFi.begin(ssid, pass)
- HTTPClient http; http.begin(url);
- http.GET(), http.getString()
- Exercise: Fetch /state endpoint

5.2 State Machine
- DEMO_MODE: synthetic target
- LIVE_MODE: real tracking
- State transitions on mode change
- Exercise: Toggle modes in Wokwi

5.3 LED Indicators
- Green: confidence > 0.6
- Yellow: confidence 0.3-0.6
- Red: no target
- Exercise: Observe LED changes during tracking
"""


# ============== MODULE 6: Advanced Topics ==============
"""
6.1 PID Control
- Proportional, Integral, Derivative
- The firmware's default servo control (pid_controller.h, USE_PID 1)
- Output is a speed (deg/s), integrated into the servo angle
- Anti-windup, derivative on measurement, reset when a target appears or is lost
- See docs/pid-control.md
- Exercise: Change PID_KP / PID_KI in sketch.ino and run pytest
  test_pid_controller.py to see the step response change

6.2 Calibration
- Camera FoV measurement
- Servo angle limits
- See docs/calibration.md
- Exercise: Calibrate your webcam
"""

if __name__ == "__main__":
    print(__doc__)
    print("\nStart with Module 1, complete each before moving on.")
    print("Reference files:")
    print("  - vision_bridge.py  (Python server)")
    print("  - sketch.ino        (ESP32 firmware)")
    print("  - README.md         (Quick start)")
    print("  - docs/              (Detailed guides)")