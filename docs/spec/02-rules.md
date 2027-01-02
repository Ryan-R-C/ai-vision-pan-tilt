# Rules (index for Trama)

The project's rules existed before Trama. This file is what the owner approves at the spec gate (`/trama-agent:approve spec docs/spec/02-rules.md`).

| Source | Contents | sha256 at approval |
| --- | --- | --- |
| `docs/spec/rules.md` | invariants RN-001 to RN-009 (contract consumers, staleness, video feed, coordinates, sketch files, firmware constants, licenses) | `cdeb850968ba5a7e27a759ad1096f3b6b2d6c1fe973b4265d366a436ac2b7a7d` |
| `docs/api.md` | `/state` JSON contract | `05db5e544e851e5bc9cc21d1deffbc6a824ea30268d0c304c1d49e59a27a3a87` |

Changed a source? Update its hash here in the same commit (`sha256sum <file>`). The spec approval stops being valid until the owner approves again, which is the point: no new rule gets in without the gate.

Until 2027-01-02 this index hashed the whole `AGENTS.md`, so every new test file or command reopened the gate. `AGENTS.md` (layout, commands, conventions, workflow) is now outside the gate; its rules moved to `docs/spec/rules.md`.
