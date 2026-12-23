# CLAUDE.md

@AGENTS.md

## Claude-specific notes

- `AGENTS.md` is the source of the rules; change rules there, not here.
- Run `pytest` before you say a change works; the dashboard tests need `node` and are skipped without it, so say so if it was missing.
- `vision_bridge.py --source ...` needs a real camera or video file and downloads model weights on first run; in a sandbox without either, rely on the tests and say what you could not run.
