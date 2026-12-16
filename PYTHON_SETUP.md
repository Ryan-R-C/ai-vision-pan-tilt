# Python Environment Setup

## Virtual Environment

This project uses Python virtual environment for dependency isolation.

### Activate (Windows - Git Bash / CMD)
```bash
# Bash
source .venv/bin/activate

# CMD/PowerShell
.\.venv\Scripts\activate
```

### Activate (Linux / macOS)
```bash
source .venv/bin/activate
```

### Verify Installation
```bash
python test_validation.py
# Expected: All tests passed! ✓
```

### Install All Dependencies
```bash
pip install -r requirements.txt
```

### Deactivate
```bash
deactivate
```

## Available Commands

| Command | Description |
|---------|-------------|
| `python vision_bridge.py --source 0` | Run vision bridge with webcam |
| `python test_validation.py` | Run validation tests |
| `python docs/study-guide.py` | Show study guide |

## Package Versions

| Package | Purpose |
|---------|---------|
| opencv-python | Video capture & image processing |
| ultralytics | YOLO models (torch required) |
| flask | HTTP server |
| numpy | Numerical operations |
| requests | HTTP client (ESP32 communication) |
| python-dotenv | Environment variables |
| pyserial | Serial communication |