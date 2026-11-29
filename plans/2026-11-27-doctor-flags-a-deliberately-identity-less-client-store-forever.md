---
status: in-progress
updated: 2026-11-29
source_repo: github.com-personal/power-user-linux-setup
source_session: 8cc35a74-7667-47a4-92d5-5a1f26a0896e.jsonl
source_moment: 2026-11-26T10:58:00Z
source_plan:
---

# `doctor` flags a client store left without a git identity on purpose, on every run

## Context

`plans.py install` on a contractor machine created one store per client root under
`~/plans-clients/`, each without a git identity, and `doctor` now lists every one of them under
`problems` as "has no git identity and cannot commit — git -C … config user.name/user.email".

On this machine that state is a decision, not a fault. The user, 2026-11-26, when the six were
reported: _"leave the client stores as they are, they are mostly an archive, so having a barrier to
push is a good thing at this point."_ A store that cannot commit is a store nothing gets pushed
from, which is the property they wanted for client material.

The cost is that `doctor`'s problem list is now permanently six rows long on this machine. A later
session reading it will reasonably "fix" the stores by setting an identity, undoing the barrier
without knowing it was chosen, and a reader who learns to skip the six rows also skips the next real
problem beside them.

## Evidence

- `plans.py doctor` on this machine, 2026-11-27: six `no git identity` rows, one per
  `~/plans-clients/<root>`, and no other problem.

## Open questions

Decided by the user 2026-11-29, on the lean: **a key naming each store**, set through `config set`,
not a new default. An identity lost by accident stays a problem.

## Done 2026-11-29

- **The key:** `archive_stores = ["<root>", …]` in the config (`Config.archive_stores`).
- **`doctor`:** `store_problems` skips the no-identity row for a listed store, and `doctor` prints
  the listed stores under "archived by choice".
- **Docs:** plan-conveyor's SKILL.md says to record the choice rather than set an identity.

Verified by `test_an_archived_client_store_is_a_recorded_choice_not_a_problem`. Unlisted, the store
is a problem; listed, it moves to "archived by choice".

Verified 2026-11-29 on Linux, end to end, in a disposable WSL machine (local evidence). `install`
created two client stores without an identity. `doctor` listed both under `problems`. After
`config set archive_stores '[…both…]'` they left `problems` and appeared under "archived by choice".
Setting the key for the six real roots is a config step on the Linux machine, filed for
power-user-linux-setup in its `2026-11-29-decisions-from-agent-skills-2026-11-29.md`.

## Recommended direction

Let the user record the choice once, through `config set`, and have `doctor` print a recorded
"archive, cannot commit by choice" line instead of a problem. Keep the problem row for a store
nobody has decided about, since an identity lost by accident is still worth catching.
