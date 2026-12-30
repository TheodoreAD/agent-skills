---
status: idea
updated: 2026-12-30
---

# Crowley words left open

## Context

"Similar questions" on Crowley and four mends (close missing a harvest run, the sweep's scan timing
out, `absorb` not scanning, pr-scribe's "nothing to skip") are on `main` at `8481919`, with both CI
runs green, and installed. These were seen on the way and not done.

- **The browser tests may launch Edge.** `tests/browser/conftest.py` tries `chrome`, then `msedge`,
  and `AGENTS.md` says "Chrome or Edge". Agents are to drive Chrome or Chromium only.
- **`test_a_film_plays_by_itself_unless_the_system_asks_for_rest` errored once in its setup**
  ("Response has been disposed", from the `**/status` route) in a run of the whole browser tier, and
  passed when run again with its neighbours.
- **`harvest.py sweep` says an installed skill is "another version"** when the two differ only by
  the `LICENSE` that the installer adds and by `__pycache__`: four of four skills, 2026-12-30.
- **Not tried on real input:** the new harvest count against the transcripts of the two sessions
  that were reported, and the sweep's scan on a long session with merges (it ran clean here, over 6
  commits).
- **The screen still says "N questions of one kind."** above its lines, while the list row says "N
  similar questions".

## Recommended direction

Drop `msedge` from the browser tests' channels and from `AGENTS.md`, and have the sweep compare only
the files the source holds. The rest waits for it to happen again.
