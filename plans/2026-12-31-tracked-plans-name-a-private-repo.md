---
status: idea
updated: 2026-12-31
---

# Tracked plans name a private repo

## Context

`plans.py scan` over the whole tree found 11 lines on 2026-12-31 that name one private repository,
in tracked plans dated 2026-11-27 to 2026-12-29. `scan --mode outgoing` and `staged` were clean, so
a push does not show them. Run `python3 skills/plan-conveyor/scripts/plans.py scan` for the lines.

## Open questions

- [NEEDS CLARIFICATION: redacting the files is cheap. Whether the history is purged is the user's.]
