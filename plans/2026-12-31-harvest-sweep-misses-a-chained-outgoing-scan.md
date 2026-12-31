---
status: landed
updated: 2026-12-31
---

# Harvest sweep misses a chained outgoing scan

## Context

`harvest.py sweep` said "0 scan call(s) naming it" and "no scan ran before these commits went out"
on 2026-12-31. `plans.py scan --mode outgoing` had run twice before the two pushes, each time in one
PowerShell call that also held other commands
(`git commit …; …; python3 …/plans.py scan --mode
outgoing`, then
`…; python3 …/plans.py scan --mode outgoing && git push …`), from the repo's directory with no path
naming the repo. Both printed 0 hits.

## Recommended direction

Count a scan by the directory the call ran in, not only by the repo's name in the command. Not
looked into in the code.

## Migrated to

- `SCAN_CALL_RE` in `skills/session-harvest/scripts/harvest.py`. The cause was the quoted script
  path, not the chaining.
