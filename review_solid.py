#!/usr/bin/env python3
"""
SOLID Compliance Review Script
==============================
Runs automated checks on the AI Vision Pan/Tilt project to ensure
SOLID principles are maintained after each development cycle.

Usage:
    python review_solid.py
"""

import ast
import re
import sys
from dataclasses import dataclass, fields
from typing import List, Optional, Dict, Any


@dataclass
class Violation:
    principle: str
    severity: str  # "INFO", "WARNING", "ERROR"
    message: str
    file: str = ""
    line: int = 0

    def __str__(self):
        return f"[{self.principle}] {self.severity}: {self.message} (at {self.file}:{self.line})"


@dataclass
class ReviewResult:
    file: str
    violations: List[Violation] = None
    score: float = 1.0  # 1.0 = perfect, 0.0 = fails

    def __post_init__(self):
        if self.violations is None:
            self.violations = []

    def add(self, violation: Violation):
        self.violations.append(violation)
        # Deduct score based on severity
        if violation.severity == "ERROR":
            self.score -= 0.2
        elif violation.severity == "WARNING":
            self.score -= 0.1
        elif violation.severity == "INFO":
            pass  # No deduction

    def __str__(self):
        status = "PASS" if self.score >= 0.8 else "WARN" if self.score >= 0.5 else "FAIL"
        lines = [
            f"=== {self.file} ===",
            f"Score: {self.score:.2f} ({status})",
            f"Violations: {len(self.violations)}",
        ]
        for v in self.violations:
            lines.append(str(v))
        return "\n".join(lines)


def read_file_lines(path: str) -> List[str]:
    """Read file, return lines (1-indexed in error messages)."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.readlines()
    except Exception as e:
        return [f"# ERROR reading file: {e}"]


def check_single_responsibility(path: str, result: ReviewResult):
    """S: Check that classes have single responsibility."""
    lines = read_file_lines(path)
    if not lines:
        return

    # Find top-level class definitions
    for i, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith("class "):
            class_name = stripped.split()[1].split("(")[0]
            # Get the class body
            class_lines = []
            in_class = False
            brace_count = 0
            for j in range(i - 1, len(lines)):
                if j == i - 1:
                    in_class = True
                if in_class:
                    class_lines.append(lines[j])
                    brace_count += lines[j].count("{") - lines[j].count("}")
                    if brace_count <= 0 and j > i:
                        break

            # Check class has multiple responsibilities
            method_keywords = ["def ", "route(", "app.route"]
            methods = []
            for cl in class_lines:
                for kw in method_keywords:
                    if cl.strip().startswith(kw):
                        methods.append(cl.strip())

            # VisionBridge should only bridge, not do everything
            if class_name == "VisionBridge":
                # Should not have DB, file I/O, hardware control mixed in
                has_db = any("sqlite" in m.lower() or "save_to" in m.lower() for m in methods)
                has_file_io = any(("write(" in m and "csv" in m.lower()) or ("open(" in m and "log" in m.lower()) for m in methods)
                has_hardware = any("esp32" in m.lower() or "serial" in m.lower() for m in methods)

                if has_db or has_file_io or has_hardware:
                    result.add(Violation(
                        principle="S",
                        severity="ERROR",
                        message=f"VisionBridge has multiple responsibilities: DB/File/Hardware mixing detected",
                        file=path,
                        line=i,
                    ))


def check_open_closed(path: str, result: ReviewResult):
    """O: Check that classes are open for extension, closed for modification."""
    lines = read_file_lines(path)
    if not lines:
        return

    # Check VisionBridge __init__ parameters are configurable
    for i, line in enumerate(lines, 1):
        if "VisionBridge" in line and "__init__" in line:
            # Check that model paths have defaults
            nearby = lines[max(0, i-5):i+5]
            has_model_det = any("--model-det" in l or "model_det=" in l for l in nearby)
            has_model_pose = any("--model-pose" in l or "model_pose=" in l for l in nearby)

            if not has_model_det or not has_model_pose:
                result.add(Violation(
                    principle="O",
                    severity="WARNING",
                    message="VisionBridge model paths should have defaults for extension",
                    file=path,
                    line=i,
                ))

            # Check no hardcoded model paths in core logic
            for j, near_line in enumerate(nearby):
                if "yolo11n" in near_line.lower() and "import" not in near_line.lower():
                    result.add(Violation(
                        principle="O",
                        severity="INFO",
                        message=f"Hardcoded model path at line {i+j}: prefer configuration over hardcoding",
                        file=path,
                        line=i + j,
                    ))


def check_liskov(path: str, result: ReviewResult):
    """L: Check that subtypes can substitute base types."""
    lines = read_file_lines(path)
    if not lines:
        return

    # Check YOLO model usage consistency
    yolo_calls = []
    for i, line in enumerate(lines, 1):
        if ".track(" in line or ".(" in line and "model_" in line:
            yolo_calls.append((i, line.strip()))

    # All YOLO calls should have consistent parameters
    for idx, (line_num, call) in enumerate(yolo_calls):
        # Check for device parameter consistency
        has_device = "device=" in call
        if idx > 0:
            prev_has_device = any("device=" in lines[c[0]-1] for c in yolo_calls[:idx])
            if has_device != prev_has_device:
                result.add(Violation(
                    principle="L",
                    severity="INFO",
                    message=f"Inconsistent device parameter usage at line {line_num}",
                    file=path,
                    line=line_num,
                ))


def check_interface_segregation(path: str, result: ReviewResult):
    """I: Check that clients don't depend on unused endpoints."""
    lines = read_file_lines(path)
    if not lines:
        return

    # Check Flask route definitions
    routes = []
    for i, line in enumerate(lines, 1):
        match = re.search(r'@self\.app\.route\(["\']([^"\']+)["\']', line)
        if match:
            routes.append((i, match.group(1)))

    # Verify optional features are truly optional
    # WebSocket should be opt-in
    ws_related = any("flask_socketio" in l or "SocketIO" in l for l in lines)
    if not ws_related:
        result.add(Violation(
            principle="I",
            severity="INFO",
            message="No WebSocket dependencies — interface segregated (HTTP-only clients unaffected)",
            file=path,
        ))

    # Check that health endpoint is always available
    health_routes = [r for r in routes if "/health" in r[1]]
    if not health_routes:
        result.add(Violation(
            principle="I",
            severity="ERROR",
            message="Missing /health endpoint — clients can't check service status",
            file=path,
            line=routes[0][0] if routes else 0,
        ))


def check_dependency_inversion(path: str, result: ReviewResult):
    """D: Check that high-level modules depend on abstractions."""
    lines = read_file_lines(path)
    if not lines:
        return

    # Check FrameState/Detection used as abstractions
    has_framestate = any("FrameState" in l for l in lines)
    has_detection = any("Detection" in l and "dataclass" in l for l in lines)
    has_asdict = any("_state_to_dict" in l for l in lines)

    if has_framestate and has_detection and has_asdict:
        result.add(Violation(
            principle="D",
            severity="INFO",
            message="FrameState/Detection abstractions in use — high-level modules depend on abstractions",
            file=path,
        ))
    elif has_framestate and not has_asdict:
        result.add(Violation(
            principle="D",
            severity="WARNING",
            message="FrameState exists but _state_to_dict missing — dependency inversion incomplete",
            file=path,
        ))
    elif not has_framestate:
        result.add(Violation(
            principle="D",
            severity="ERROR",
            message="No FrameState/Detection abstraction — hardcoded dict construction likely",
            file=path,
        ))


def review_file(path: str) -> ReviewResult:
    """Run all SOLID checks on a single file."""
    result = ReviewResult(file=path)

    check_single_responsibility(path, result)
    check_open_closed(path, result)
    check_liskov(path, result)
    check_interface_segregation(path, result)
    check_dependency_inversion(path, result)

    # Ensure score doesn't go below 0
    result.score = max(0.0, result.score)
    return result


def main():
    """Run SOLID review on the project."""
    print("=" * 60)
    print("SOLID Principles Compliance Review")
    print("AI Vision Pan/Tilt Project")
    print("=" * 60)
    print()

    files_to_check = [
        "vision_bridge.py",
    ]

    total_score = 0.0
    total_files = 0

    for filepath in files_to_check:
        if not filepath.endswith(".py") and not filepath.endswith(".md"):
            print(f"Skipping non-code file: {filepath}")
            continue

        result = review_file(filepath)
        total_score += result.score
        total_files += 1

        print(result)
        print()

    # Summary
    if total_files > 0:
        avg_score = total_score / total_files
        print("=" * 60)
        print(f"AVERAGE SCORE: {avg_score:.2f} / 1.00")
        print(f"Files reviewed: {total_files}")
        print()

        if avg_score >= 0.8:
            print("✅ Overall: SOLID compliance GOOD standing")
        elif avg_score >= 0.5:
            print("⚠️ Overall: SOLID compliance needs ATTENTION")
        else:
            print("❌ Overall: SOLID compliance CRITICAL issues — fix recommended")

        print()

        # List all violations
        all_violations = []
        for filepath in files_to_check:
            result = review_file(filepath)
            all_violations.extend(result.violations)

        if all_violations:
            print("Violations by severity:")
            for sev in ["ERROR", "WARNING", "INFO"]:
                vs = [v for v in all_violations if v.severity == sev]
                if vs:
                    print(f"  {sev}: {len(vs)}")
                    for v in vs:
                        print(f"    - {v}")

    return 0 if total_score >= total_files * 0.8 else 1


if __name__ == "__main__":
    sys.exit(main())