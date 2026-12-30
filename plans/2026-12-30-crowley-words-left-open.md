---
status: idea
updated: 2026-12-30
---

# Crowley words left open

## Context

"Similar questions" on Crowley and four mends (close missing a harvest run, the sweep's scan timing
out, `absorb` not scanning, pr-scribe's "nothing to skip") are on `main` at `8481919`, with both CI
runs green, and installed. These were seen on the way and not done.

- **A piece's pictures are kept outside git** (the Reading part, built 2026-12-30), so another
  computer shows the piece without them. No project's research is written as pieces yet.
- **An answer to a question changed before any session reads it** keeps only the newest words in the
  record; the earlier ones stay in the desk's `done/` folder.
- **`inv ai.update-skills` cannot be run from this repo** by name: its `inv` finds no `ai` tasks,
  and pointed at the other repo with `-r` it fails to import them on an older Python. That repo's
  own `.venv` `inv` with `-r` works.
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

Have the sweep compare only the files the source holds. The rest waits for it to happen again.
