---
status: landed
updated: 2026-12-30
source_repo: ~/plans
source_session: 5f51a623-1d91-46b7-a6a5-44caa2621db9.jsonl
source_moment: 2026-12-30T06:39:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# Close misses a harvest run from a loaded skill

## Context

Reported by the game's driver (main-6), 2026-12-30: `sessions.py close` says "has not run
session-harvest since its last work" for a session that did, when the skill was already loaded in
it. `harvested()` counts only a Skill call or a typed `/session-harvest`. Two sessions were asked by
message, ran the harvest's own scripts (`closing.py`, `checkpoint.py`) from the text they already
had, and committed what they found, without a second Skill call. Both were closed with
`--unharvested` and that reason.

## Recommended direction

Count a run of the harvest's own scripts after the last request, or have the message say to call the
Skill tool again.
