# CLAUDE.md

## Conventions

- Write commit messages, pull request titles and pull request descriptions in English,
  even when the conversation is in another language.
- Commit messages follow Conventional Commits: `type(scope): summary`
  (e.g. `fix: reconnect camera on signal loss`, `feat(dashboard): ...`).

## Tests

```bash
python -m pytest -q test_camera_signal_loss.py test_validation.py
```

The tests stub `ultralytics`, so they run without a camera, YOLO models or torch.
