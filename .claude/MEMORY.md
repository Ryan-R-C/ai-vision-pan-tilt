Session memory - ai-vision-pan-tilt
===================================

Read this at the start of every session (see CLAUDE.md). Check it against
GitHub first: what actually landed in `main`, and whether any stacked pull
request was merged into an old branch instead. Update it at the end of
every plan step.

Last updated: 2027-01-02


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
- /health reports the capture loop as stopped after a processing error (#36)

Open roadmap item:
- [ ] Calibration routine for physical hardware: the software (sweep and
  guide) is in `main`. Running it on the physical rig is the owner's job;
  the owner ticks the box.

Every roadmap item that only needs code is done.


Open pull requests (stack and merge order)
------------------------------------------

#37, #38 and #39 were merged into old branches; #40 brings them to main.

1. #40 fix: rescue of #37, #38 and #39 into main. Branch
   claude/land-37-39-on-main, base main. Merge first.

2. #41 fix(trama): run the project check as one command without a shell
   (tools/check.py, code_paths). Branch claude/trama-check-command, base
   claude/land-37-39-on-main. Switch its base to main after item 1.

3. #42 docs(spec): move the invariants to docs/spec/rules.md (RN-001 to
   RN-009) and hash only rules. Branch claude/trama-rules-file, base
   claude/trama-check-command. Switch its base to main after item 2.

4. #43 test: check the spec index hashes (test_spec_hashes.py). Branch
   claude/trama-hash-test, base claude/trama-rules-file. Switch its base
   to main after item 3.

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
- Approve the Trama spec (`/trama-agent:approve spec
  docs/spec/02-rules.md`) once the Trama tag trama-agent-v0.1.0 exists:
  it has never been approved. Since #42 the gate hashes only
  docs/spec/rules.md and docs/api.md, so AGENTS.md edits no longer
  reopen it.
- Run the calibration sweep on the physical rig (docs/calibration.md,
  Step 7), then tick the roadmap box.
- Record the Wokwi demo GIF (any text in it in English).
- Close #17 and delete `master` if wanted (`master` holds only the
  initial commit).


Notes
-----

- Trama here is a partial adoption (owner's choice, 2027-01-02): spec gate
  over the rules and the /state contract, check_command, no plan gate per
  task, no trama-agent:implement.
- The Trama CLI is not installed in cloud sessions; follow AGENTS.md and
  never treat a gate as approved.
- Tests need node and g++ (both present in the cloud image); ruff is
  installed as a uv tool.
- A real run of vision_bridge.py needs a camera or video file; the
  dashboard's click-to-lock has not been checked in a real browser.
