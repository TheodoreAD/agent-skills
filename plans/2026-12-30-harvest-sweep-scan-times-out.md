---
status: landed
updated: 2026-12-30
source_repo: # a private repo
source_session: 50261c91-9082-41a0-9b6a-2f6dd6e26803.jsonl
source_moment: 2026-12-30T06:22:00Z
source_plan:
---

# Harvest sweep's confidentiality scan times out on a long session

## Context

`session-harvest`'s `harvest.py sweep` scans the session's own commits to each public repo. In a
session that ran for two days and merged a busy integration branch several times, the range held
1167 commits (about 23 of them the session's), and the scan was stopped after 90 s: no result for
that repo.

## Evidence

- Output, verbatim:
  `scan of <first commit>^..HEAD FAILED: timed out after 90s — not a clean result`, after
  `<a private repo>: 1167 commit(s), 0 scan call(s) naming it`.

## Open questions

- Should the sweep scan only the session's commits (merged ones arrived already scanned by whoever
  pushed them), or give the scan a time limit that grows with the range?

## Recommended direction

Scan the session's commits, and what its merge commits changed against both parents, rather than the
whole first-to-HEAD range.
