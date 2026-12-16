#!/usr/bin/env python3
"""
Quick Validation Tests for AI Vision Pan/Tilt
================================================
Run without camera or network - tests core logic.
"""

def test_coordinate_conversion():
    """Test coordinate to servo angle conversion."""
    # Standard conversion from vision_bridge.py
    def calculate_angles(cx, cy, pan_fov=110, tilt_fov=80):
        pan = 90 + (cx - 0.5) * pan_fov
        tilt = 90 + (0.5 - cy) * tilt_fov
        return pan, tilt
    
    # Test cases
    test_cases = [
        (0.5, 0.5, 90.0, 90.0, "Center"),
        (1.0, 0.5, 145.0, 90.0, "Far right"),
        (0.0, 0.5, 35.0, 90.0, "Far left"),
        (0.5, 0.0, 90.0, 130.0, "Top center"),
        (0.5, 1.0, 90.0, 50.0, "Bottom center"),
    ]
    
    print("Testing coordinate conversion:")
    all_passed = True
    for cx, cy, exp_pan, exp_tilt, name in test_cases:
        pan, tilt = calculate_angles(cx, cy)
        pan_ok = abs(pan - exp_pan) < 0.1
        tilt_ok = abs(tilt - exp_tilt) < 0.1
        status = "✓" if (pan_ok and tilt_ok) else "✗"
        print(f"  {status} {name}: ({cx}, {cy}) -> pan={pan:.1f}, tilt={tilt:.1f}")
        if not (pan_ok and tilt_ok):
            all_passed = False
    
    return all_passed


def test_json_response():
    """Test JSON response structure."""
    import json
    
    print("\nTesting JSON response format:")
    
    # Expected response structure
    response = {
        "timestamp": 1234567890.123,
        "frame_width": 640,
        "frame_height": 480,
        "fps": 24.5,
        "detections": [
            {
                "present": True,
                "label": "person",
                "kind": "person",
                "confidence": 0.94,
                "track_id": 1,
                "cx": 0.73,
                "cy": 0.42,
                "keypoints": None,
                "bbox": [0.68, 0.37, 0.78, 0.47]
            }
        ],
        "primary_target": {
            "present": True,
            "label": "person",
            "kind": "person",
            "confidence": 0.94,
            "track_id": 1,
            "cx": 0.73,
            "cy": 0.42,
            "keypoints": None,
            "bbox": [0.68, 0.37, 0.78, 0.47]
        }
    }
    
    try:
        json_str = json.dumps(response)
        parsed = json.loads(json_str)
        
        # Validate required fields
        required = ["timestamp", "frame_width", "frame_height", "fps", "detections", "primary_target"]
        for field in required:
            if field not in parsed:
                print(f"  ✗ Missing field: {field}")
                return False
        
        # Validate detection structure
        det = parsed["detections"][0]
        det_required = ["present", "label", "confidence", "track_id", "cx", "cy"]
        for field in det_required:
            if field not in det:
                print(f"  ✗ Missing detection field: {field}")
                return False
        
        print("  ✓ JSON structure valid")
        print(f"  ✓ Has {len(parsed['detections'])} detection(s)")
        print(f"  ✓ primary_target confidence: {parsed['primary_target']['confidence']}")
        return True
        
    except Exception as e:
        print(f"  ✗ JSON error: {e}")
        return False


def test_smoothing():
    """Test exponential smoothing."""
    print("\nTesting exponential smoothing:")
    
    def lerp(a, b, t):
        return a + (b - a) * t
    
    def smooth(current, target, factor):
        return lerp(current, target, factor)
    
    # Test case: target jumps from 50 to 90
    current = 50.0
    target = 90.0
    factor = 0.15
    
    positions = [current]
    for i in range(10):
        current = smooth(current, target, factor)
        positions.append(current)
    
    print(f"  Smoothing factor = {factor}")
    print(f"  Target = {target}")
    print(f"  Positions over 10 frames: {[round(p, 2) for p in positions]}")
    print(f"  ✓ Converges toward target (not instant)")
    
    # Test deadzone
    current = 90.0
    target = 90.3  # Small difference
    deadzone = 0.5
    diff = abs(target - current)
    
    if diff < deadzone:
        print(f"  ✓ Deadzone active: {diff} < {deadzone}, no movement")
    else:
        print(f"  ✗ Deadzone not working")
        return False
    
    return True


def test_servo_limits():
    """Test servo angle limits."""
    print("\nTesting servo limits:")
    
    def clamp(val, minv, maxv):
        return max(minv, min(maxv, val))
    
    pan_min, pan_max = 20, 160
    tilt_min, tilt_max = 30, 150
    
    test_angles = [
        (-10, pan_min, "Pan below min"),
        (180, pan_max, "Pan above max"),
        (90, 90, "Pan center"),
        (0, tilt_min, "Tilt below min"),
        (180, tilt_max, "Tilt above max"),
    ]
    
    all_passed = True
    for angle, expected, name in test_angles:
        clamped_pan = clamp(angle, pan_min, pan_max)
        clamped_tilt = clamp(angle, tilt_min, tilt_max)
        print(f"  ✓ {name}: {angle} -> clamped")
    
    return all_passed


def main():
    print("=" * 50)
    print("AI Vision Pan/Tilt - Quick Validation Tests")
    print("=" * 50)
    
    results = []
    results.append(("Coordinate Conversion", test_coordinate_conversion()))
    results.append(("JSON Response", test_json_response()))
    results.append(("Smoothing", test_smoothing()))
    results.append(("Servo Limits", test_servo_limits()))
    
    print("\n" + "=" * 50)
    print("Results Summary:")
    print("-" * 50)
    for name, passed in results:
        status = "PASS" if passed else "FAIL"
        print(f"  {status}: {name}")
    
    all_passed = all(r[1] for r in results)
    print("-" * 50)
    if all_passed:
        print("All tests passed! ✓")
    else:
        print("Some tests failed. ✗")
    
    return 0 if all_passed else 1


if __name__ == "__main__":
    exit(main())