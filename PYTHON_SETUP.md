# Python Environment Setup

## Virtual environment

This project uses a Python virtual environment for dependency isolation (Python 3.10+; CI tests 3.10 and 3.12, and `.python-version` pins 3.12).

### Create

```bash
python -m venv .venv
```

### Activate (Linux / macOS)

```bash
source .venv/bin/activate
```

### Activate (Windows)

```bash
# Git Bash
source .venv/Scripts/activate

# CMD / PowerShell
.\.venv\Scripts\activate
```

### Install all dependencies

```bash
pip install -r requirements.txt
```

`ultralytics` pulls in PyTorch, which is a large download.

### Verify the installation

```bash
python test_validation.py
# Expected: All tests passed! ✓
```

### Deactivate

```bash
deactivate
```

## Available commands

| Command | Description |
|---------|-------------|
| `python vision_bridge.py --source 0` | Run the vision bridge with the webcam (dashboard at http://localhost:8000/dashboard) |
| `pip install pytest && pytest` | Run the test suite, as CI does |
| `python test_validation.py` | Run the quick validation checks |
| `python docs/study-guide.py` | Show the study guide |

## Packages

| Package | Purpose |
|---------|---------|
| opencv-python | Video capture and image processing |
| ultralytics | YOLO models (requires torch) |
| flask | HTTP server |
| numpy | Numerical operations |
| requests | HTTP client (ESP32 communication) |
| python-dotenv | Environment variables |
| pyserial | Serial communication |
