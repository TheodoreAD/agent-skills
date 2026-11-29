---
status: landed
updated: 2026-11-29
---

# `cmd_move`'s "unchanged: already in" branch can never run

## Context

Found 2026-11-29 by a read-only pass over `skills/plan-conveyor/scripts/plans.py`'s writing
subcommands. In `cmd_move`, `destination.exists()` raises "already exists" before the check
`plan.path.parent.resolve() == target.resolve()` that prints "unchanged: … is already in". When the
plan is already in the target directory, the destination is the plan itself and so exists. A `move`
to where the plan already is therefore errors instead of reporting a no-op.

## Open questions

None.

## Recommended direction

Move the "already in" check above the `destination.exists()` refusal. Add a test that
`move <plan> --to repo` on a plan already in `plans/` exits 0 and prints "unchanged".
