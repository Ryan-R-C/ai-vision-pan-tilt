# CLAUDE.md

@AGENTS.md
@docs/spec/rules.md

## Claude-specific notes

- `docs/spec/rules.md` holds the rules (RN-001 to RN-009) and `AGENTS.md` the layout, commands, conventions and workflow; change them there, not here.
- Talk to the owner in Portuguese; everything committed stays in English (see Conventions in `AGENTS.md`).
- Run `pytest` before you say a change works; the dashboard tests need `node` and are skipped without it, so say so if it was missing.
- `vision_bridge.py --source ...` needs a real camera or video file and downloads model weights on first run; in a sandbox without either, rely on the tests and say what you could not run.

## Session memory

- `.claude/MEMORY.md` is plain text and is committed: the current plan step, the next step, the open pull requests with their merge order, and the owner's decisions (taken and pending). Cloud sessions lose whatever is not in the repository.
- Read it at the start of every session, before any other work, and check it against GitHub (what actually landed in `main`).
- Update it at the end of every plan step, in the same pull request as the step or in the next one of the stack.

## Orchestration with worktrees

- The main session coordinates and reviews; it does not write the feature itself. Each task goes to subagents in an isolated git worktree (the Agent tool with `isolation: "worktree"`): one worktree and one branch per task, stacked as the Workflow in `AGENTS.md` says.
- The roles are the planner, implementer and reviewer of the Workflow in `AGENTS.md`; the implementer works in the worktree. At most two subagents at a time.
- The main session verifies the result itself (`pytest`, `ruff check --isolated --select E4,E7,E9,F .`, hashes), commits, pushes, opens the pull request and checks its CI.

## Compaction

- After each plan step (pull request open, CI green, `.claude/MEMORY.md` updated), compact the session (`/compact`) with a summary focused on the next step. The memory file, not the conversation, is what carries the work forward.

## Trama (trama-agent plugin)

This repository adopted Trama in `ADOPTION` mode (`.trama/config.toml`). With the `trama-agent` plugin, the entry skill `using-trama` runs at the start of each session, reads the state and calls the skill for the current step.

- **Install:** when you trust the folder, Claude Code offers the plugin declared in `.claude/settings.json`. By hand: `/plugin marketplace add Ryan-R-C/trama#trama-agent-v0.1.0` (the same ref as `.claude/settings.json`; Claude Code refuses another one) and `/plugin install trama-agent@trama`. The skills call `uv run trama`, so the CLI must be on the PATH: `uv tool install "git+https://github.com/Ryan-R-C/trama@trama-agent-v0.1.0#subdirectory=tools/trama"`, the same version as the plugin. It only works once the tag `trama-agent-v0.1.0`, which pins the plugin version, exists in the trama repository.
- **Gates:** only the owner types `/trama-agent:approve spec docs/spec/02-rules.md` and `/trama-agent:approve plan <plan>`. No session runs `trama approve` or edits `.trama/approvals/`.
- **Sources:** rules in `docs/spec/rules.md` and the `/state` contract in `docs/api.md`, indexed with their hashes in `docs/spec/02-rules.md`. `AGENTS.md` (layout, commands, workflow) is not hashed, so a new test file no longer reopens the gate. Plan: the "Roadmap" section of `README.md`. Changed a rule? Update its hash in the same commit; that reopens the spec gate.
- **Plan:** when Trama calls `trama-agent:plan`, turn only the next piece of the roadmap into tasks in `docs/plans/`. Do not replan the project.
- **Implement:** a task, or a card in Approved or In Progress, is implemented as the "Workflow" in `AGENTS.md` says: one branch and one PR per task, stacked with the merge order in the description, no merge, CI green. Do not use `trama-agent:implement`, which generates Python skeletons in the Trama scaffold format.
- **Architecture:** ADR `docs/adr/0001` points to the decisions that already exist; do not call `trama-agent:architecture` to redesign.
- **Without the CLI:** if `uv run trama` fails (CLI not installed), follow `AGENTS.md` and this file as before and tell the owner. Never treat a gate as approved.
- **Review:** `python tools/check.py` (ruff errors only, then `pytest`), then the PR's CI; then `trama-agent:review <ID>` writes `docs/reviews/<ID>.md`.

## Branch names

- Name every branch in English, as `<type>/<short-description>` in lowercase kebab-case: `feat/spec-index`, `fix/lost-queue-reservation`, `docs/rule-traceability`.
- Types: `feat`, `fix`, `docs`, `test`, `refactor`, `chore`, `ci`, `style`, and `swarm` for parallel swarm tasks.
- A stage or roadmap task goes in the description, after the type: `feat/stage-04-presidio-anonymizer`, `feat/t-11-trama-plan`.
- No Portuguese words, no generated names such as `claude/modest-shannon-m98ybh`, and no bare numbers such as `pr-8`. If a tool creates a branch with such a name, rename it before the first push (`git branch -m <new-name>`).
