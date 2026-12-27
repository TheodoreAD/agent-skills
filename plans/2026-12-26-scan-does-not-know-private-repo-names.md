---
status: landed
updated: 2026-12-28
---

# The name scan does not know the user's own private repos, nor the skills in them

## Context

`plans.py scan` derives its forbidden names from the project roots, so it knows clients and
employers. A private repo of the user's sits under a root of their own, beside the public ones, and
its name passes. So does the name of a skill that exists only in such a repo.

## Evidence

2026-12-26: three lines of a plan on an unpushed branch held the name of such a skill.
`scan --mode
outgoing` and `--mode history` both exited 0 with no hit. It was found by hand right
before the push, by searching the outgoing patch for the names of all private repos and their
skills, and the branch was rewritten.

## Recommended direction

- For a push to a public repo, ask the host once for the names of the user's private repos and keep
  them in the cache, never in a file of the repo. Without a sign-in at the host, say that this part
  was not checked.
- Report only names in added lines that the remote's branch does not hold yet.
- Leave out names that are ordinary words, by a list in the user's own config.
- A test with an invented private repo and a skill in it.

## Migrated to

- Built in: d7cb7d1 (`scan` asks gh for private repositories).
- Still open: plans/2026-12-28-loose-ends-from-retired-plans.md, under plans.
- Not migrated: the reasoning and rejected alternatives above, read back with `plans.py archive`.
