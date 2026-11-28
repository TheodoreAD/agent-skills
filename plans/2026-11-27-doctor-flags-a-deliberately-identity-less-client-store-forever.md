---
status: idea
updated: 2026-11-27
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

[NEEDS CLARIFICATION: how the choice is recorded. A config key per client store
(`[client_stores] commit = false`, or `archive = true`), set through `config set` like every other
decision, so `doctor` reports it as a stated choice rather than a fault? Or should an identity-less
client store simply be the default, since client material leaving the machine is exactly what the
tiers exist to prevent?]

## Recommended direction

Let the user record the choice once, through `config set`, and have `doctor` print a recorded
"archive, cannot commit by choice" line instead of a problem. Keep the problem row for a store
nobody has decided about, since an identity lost by accident is still worth catching.
