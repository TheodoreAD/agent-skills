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

- **Notes and reading pieces are still read from checkouts alone**, so those pushed from a worktree
  that is then removed leave the page until the main checkout is brought up to date. Questions no
  longer do (`desk_questions._on_the_default_branch`, 2027-01-01).
- **A question read from the default branch shows no picture that is a file of the repo**: it is
  listed as not shown until the main checkout has the files.
- **The unit tests have no trial port by default**: a test that runs `open` without setting
  `PLAN_CONVEYOR_DESK_PORT`, from a copy outside a linked worktree, aims at the person's live page
  on 8790 and would replace its listener. One such test was written on 2027-01-01 and refused before
  it ran. A guard in `tests/unit/conftest.py` would close it; two tests that compare the default
  ports would have to unset the variable.

## Recommended direction

Leave each until it gets in somebody's way.
