---
status: planned
updated: 2026-12-27
---

# No idea ends by its age, and each is checked some day

The file keeps its first name, because records and commits cite it. It proposed the opposite.

## Context

Counted on 2026-12-27 with `plans.py list --scope family --json`: 612 open plans in 20 places, 377
of them ideas, 147 of those not touched for 60 days. In 30 days five repos added 740 plan files and
retired 317. What it costs is not space: a decision of the user's was filed as an `idea` and lay
there for four weeks among the others, while every session paid for it.

[DECISION: ideas stay, whatever their age. Each has to be checked at some point for whether it is
superseded, or whether something has already done a part of it. The user, 2026-12-27, decision 14 in
`docs/decisions/14.md`.]

Looked for on the same day in every skill's text and script: nothing ends or hides an idea by its
age. `list` counts ideas in one line and names them with `--all`, all alike.

## Recommended direction

1. **A decided thing is never filed as an `idea`.** `new --for` with the user's words in it asks for
   `--status planned`, and `list` shows plans filed for this repo that are `planned` and older than
   a week first, in one line.
2. **What a check found is written on the idea**, in one line with its day: still wanted, partly
   done (by which commit or plan), or superseded (by what). Only the last one may end it, and it
   names what took its place.

[DEFERRED: when and how ideas are checked. Proposal: not on a day and not all at once, but when work
begins on a subject: `plans.py search` finds its ideas, and whoever does the work checks those few,
since they know then what has been done. `list --unchecked` would name the ones nobody has looked
at, for a quiet hour. Nothing is asked about it now.]

## Not known

- [UNVERIFIED: that the check at the start of work reaches most ideas. After a month, count how many
  carry such a line.]
