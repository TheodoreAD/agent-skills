---
status: idea
updated: 2026-12-29
source_repo: ~/plans
source_session: 5f51a623-1d91-46b7-a6a5-44caa2621db9.jsonl
source_moment: 2026-12-29T14:44:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# Session wait costs processor time

## Context

The game's driver, 2026-12-29 16:40, with eight agents running: one `sessions.py wait` used 315 s of
processor time in 20 minutes, since it starts programs again and again, and starting any program was
slow on that machine then (Defender used about two cores). Several drivers each keep one, and more
than one can pile up in one session.

Measured again by the same driver (main-6), 2026-12-30 06:13, at `bd5fe42`: its
`wait --context 97 --window 75` used about a third of a processor core all the time, 7.9 s in 25 s
right after a restart and 1,473 s in two hours before that. In the same 25 s the head office's
`wait --window 92 --context 96 --hours 16 --reset` used 0.05 s, and three `wait --own` used 0.05 to
0.16 s. The user cares about heat.

[UNVERIFIED: main-6 guesses that this wait reads the driver's long transcript, or its sessions'
transcripts, whole on every round. Nobody has looked. If so, read only what was added since the last
round, and test it on a large transcript.]

## Recommended direction

Measure what one look costs, then look less often or start fewer programs for each look. A second
wait from the same session should end the first or refuse.
