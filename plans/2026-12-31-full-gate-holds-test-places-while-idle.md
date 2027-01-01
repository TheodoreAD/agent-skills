---
status: idea
updated: 2026-12-31
source_repo: ~/plans
source_session: 5f51a623-1d91-46b7-a6a5-44caa2621db9.jsonl
source_moment: 2026-12-31T12:01:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# Full gate holds test places while idle

## Context

Seen 2026-12-31 14:01 on the Windows PC by the game's sessions: three worktrees each inside `pytest` of the full gate for 15 to 50 minutes, with 295, 284 and 201 s of processor time (0.1 to 0.4 s a second), machine load about 0 %, each starting `git` over and over; two ran `-n 0`. Together they held 3 to 4 of the test queue's 5 places, so another repo's session waited. Not stuck: they wait on starting programs one after another.

## Open questions

- [UNVERIFIED: why starting git is this slow here (antivirus, many tests that each build a repository, something else). Measure one run alone first.]

## Recommended direction

Measure the slowest tests with one run alone. Then: fewer git processes per test (a repository built once and copied), and a run that got no workers should not hold its place for 40 minutes (wait for workers, or run related tests only).

One full run measured 2026-12-31, `-n 0`: 3780 passed, 131 skipped, 51 min 41 s, machine load 8 %.
