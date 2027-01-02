Session memory - ai-vision-pan-tilt
===================================

Read this at the start of every session (see CLAUDE.md). Check it against
GitHub first: what actually landed in `main`, and whether any stacked pull
request was merged into an old branch instead. Update it at the end of
every plan step.

Last updated: 2027-01-01


Plan
----

The plan is the "Roadmap" section of README.md.

Done and in `main`:
- Real-time dashboard, manual target lock, multi-target list (#16)
- PID servo control (#20)
- Target loss/recovery, simulated in demo mode (#21)
- Keypoint aim point (#22, landed by #23) and its short hold (#25, #27)
- Dashboard aim selector before the first frame (#26, #27)
- test_validation script output and doc fixes (#28)
- Calibration sweep (CALIBRATION_MODE) and corrected calibration guide
  (#29, landed by #31)
- Click a box on the video to lock/unlock (#32, landed by #33)
- Dashboard re-reads GET /aim when the server comes back (#34)
- Session memory, worktree orchestration, stacked-PR workflow (#35)

Open roadmap item:
- [ ] Calibration routine for physical hardware: the software (sweep and
  guide) is in `main`. Running it on the physical rig is the owner's job;
  the owner ticks the box.

Every roadmap item that only needs code is done.


Open pull requests (stack and merge order)
------------------------------------------

1. #36 fix: report the capture loop as stopped after a processing
   error. Branch claude/modest-shannon-m98ybh-10, base main.
   Stack: 1 of 3. Merge first.

2. #37 fix: keep /state valid JSON when a pose keypoint is not
   finite. Branch claude/modest-shannon-m98ybh-11, base
   claude/modest-shannon-m98ybh-10. Merge after item 1, after switching
   its base to main.

3. docs: list every test file in AGENTS.md and README, fix stale
   wording, ignore agent worktrees. Branch claude/modest-shannon-m98ybh-12,
   base claude/modest-shannon-m98ybh-11. Merge after item 2, after
   switching its base to main.

Head branches are not deleted on merge. Switch the next pull request's
base to `main` right after each merge.


Next step
---------

- After the stack above: no roadmap code is left. Candidates that need no
  owner decision, if the owner asks to go on: reviewer nits (the
  click-to-lock remote-viewer guard is only covered through the hidden
  feed; resize redraw is untested). Ask before starting new features.


Owner decisions
---------------

Taken:
- Everything committed is in English; talk to the owner in Portuguese.
- Stacked pull requests with the merge order in the description; the
  owner merges, never a session.
- Swarm: planner, implementer, reviewer; tasks delegated to subagents in
  git worktrees; compact the session after each plan step.
- This memory file is committed and read at the start of each session.

Pending (only the owner can do these):
- Approve the Trama spec again (`/trama-agent:approve spec
  docs/spec/02-rules.md`): the hashes of AGENTS.md and docs/api.md
  changed in several pull requests, which reopens the gate.
- Run the calibration sweep on the physical rig (docs/calibration.md,
  Step 7), then tick the roadmap box.
- Record the Wokwi demo GIF (any text in it in English).
- Close #17 and delete `master` if wanted (`master` holds only the
  initial commit).


Notes
-----

- The Trama CLI is not installed in cloud sessions; follow AGENTS.md and
  never treat a gate as approved.
- Tests need node and g++ (both present in the cloud image); ruff is
  installed as a uv tool.
- A real run of vision_bridge.py needs a camera or video file; the
  dashboard's click-to-lock has not been checked in a real browser.
