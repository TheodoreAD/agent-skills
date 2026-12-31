---
status: landed
updated: 2026-12-29
---

# Pr scribe deleted config makes every key a candidate

## Context

pr-scribe on repo-tasks PR #36 and release PR #37 (both public), 2026-12-28. Deleting one shipped
`pyrightconfig.json` made 35 breaking-change candidates, one per key, each needing its own answer.
The dismissed list then filled both descriptions: "the description is 937 visible words; a reviewer
reads about 500" (873 on #37).

## Recommended direction

A surface file deleted whole is one candidate, not one per key.

## Migrated to

- `find_candidates` in `skills/pr-scribe/scripts/pr_scribe.py`, with its test.
