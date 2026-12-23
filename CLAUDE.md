# CLAUDE.md

@AGENTS.md

## Claude-specific notes

- `AGENTS.md` is the source of the rules; change rules there, not here.
- Run `pytest` before you say a change works; the dashboard tests need `node` and are skipped without it, so say so if it was missing.
- `vision_bridge.py --source ...` needs a real camera or video file and downloads model weights on first run; in a sandbox without either, rely on the tests and say what you could not run.

## Trama (trama-agent plugin)

This repository adopted Trama in `ADOPTION` mode (`.trama/config.toml`). With the `trama-agent` plugin, the entry skill `using-trama` runs at the start of each session, reads the state and calls the skill for the current step.

- **Install:** when you trust the folder, Claude Code offers the plugin declared in `.claude/settings.json`. By hand: `/plugin marketplace add Ryan-R-C/trama#trama-agent-v0.1.0` (the same ref as `.claude/settings.json`; Claude Code refuses another one) and `/plugin install trama-agent@trama`. The skills call `uv run trama`, so the CLI must be on the PATH: `uv tool install "git+https://github.com/Ryan-R-C/trama@trama-agent-v0.1.0#subdirectory=tools/trama"`, the same version as the plugin. It only works once the tag `trama-agent-v0.1.0`, which pins the plugin version, exists in the trama repository.
- **Gates:** only the owner types `/trama-agent:approve spec docs/spec/02-rules.md` and `/trama-agent:approve plan <plan>`. No session runs `trama approve` or edits `.trama/approvals/`.
- **Sources:** rules in `AGENTS.md` and `docs/api.md`, indexed with their hashes in `docs/spec/02-rules.md`. Plan: the "Roadmap" section of `README.md`. Changed a rule? Update its hash in the same commit; that reopens the spec gate.
- **Plan:** when Trama calls `trama-agent:plan`, turn only the next piece of the roadmap into tasks in `docs/plans/`. Do not replan the project.
- **Implement:** a task, or a card in Approved or In Progress, is implemented as the "Workflow" in `AGENTS.md` says: one branch and one PR per task, targeting `main`, no merge, CI green. Do not use `trama-agent:implement`, which generates Python skeletons in the Trama scaffold format.
- **Architecture:** ADR `docs/adr/0001` points to the decisions that already exist; do not call `trama-agent:architecture` to redesign.
- **Without the CLI:** if `uv run trama` fails (CLI not installed), follow `AGENTS.md` and this file as before and tell the owner. Never treat a gate as approved.
- **Review:** `ruff check --isolated --select E4,E7,E9,F .` and `pytest`, then the PR's CI; then `trama-agent:review <ID>` writes `docs/reviews/<ID>.md`.
