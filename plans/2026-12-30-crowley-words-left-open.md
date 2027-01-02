---
status: idea
updated: 2027-01-02
---

# Crowley words left open

## Context

"Similar questions" on Crowley and four mends (close missing a harvest run, the sweep's scan timing
out, `absorb` not scanning, pr-scribe's "nothing to skip") are on `main` at `8481919`, with both CI
runs green, and installed. These were seen on the way and not done.

Closed on 2027-01-02, and so no longer listed: words given before another answer are kept in the
record, notes and reading pieces pushed from a removed worktree stay on the page, and a question
read from the default branch shows its pictures.

- **A piece's pictures are kept outside git** (the Reading part, built 2026-12-30), so another
  computer shows the piece without them. No project's research is written as pieces yet.
- **`inv ai.update-skills` cannot be run from this repo** by name: its `inv` finds no `ai` tasks,
  and pointed at the other repo with `-r` it fails to import them on an older Python. That repo's
  own `.venv` `inv` with `-r` works.
- **Not tried on real input:** the new harvest count against the transcripts of the two sessions
  that were reported, and the sweep's scan on a long session with merges (it ran clean here, over 6
  commits).
- **The unit tests have no trial port by default**: a test that runs `open` without setting
  `PLAN_CONVEYOR_DESK_PORT`, from a copy outside a linked worktree, aims at the person's live page
  on 8790 and would replace its listener. One such test was written on 2027-01-01 and refused before
  it ran. A guard in `tests/unit/conftest.py` would close it; two tests that compare the default
  ports would have to unset the variable.

## Recommended direction

Leave each until it gets in somebody's way.
