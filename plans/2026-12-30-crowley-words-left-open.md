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
- **Not tried on real input:** the new harvest count against the transcripts of the two sessions
  that were reported, and the sweep's scan on a long session with merges (it ran clean here, over 6
  commits).

- **`crowley.py open` run from a worktree's copy replaces the shared listener** with the branch's
  code, for every project on the page, until somebody runs `open --stop` and `open` from the
  installed copy (seen 2026-12-31). Removing that worktree first would take the files from under it.

## Recommended direction

Leave each until it gets in somebody's way.
