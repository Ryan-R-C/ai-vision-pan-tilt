# ADR 0001: existing architecture

Status: record of decisions made before Trama (2026-12-23).

## Context

AI Vision Pan/Tilt adopted Trama with its architecture already decided. Trama looks for an ADR in `docs/adr/` before planning; without one, it would send sessions to redesign the stack.

## Decision

The architecture is the one already written in:

- `docs/architecture.md`: the vision bridge, the HTTP/JSON link and the ESP32 side
- `docs/api.md`: the `/state` contract
- `docs/spec/rules.md`: the invariants, RN-001 to RN-009 (until 2027-01-02 the section "Things to keep consistent" of `AGENTS.md`)

Adopting Trama changes none of it.

## Consequences

Changing the architecture means changing those sources, in a PR the owner reviews, and adding a new ADR here that says what changed and why.
