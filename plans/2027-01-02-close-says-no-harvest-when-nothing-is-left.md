---
status: landed
updated: 2027-01-02
source_repo: ~/plans
source_session: 5f51a623-1d91-46b7-a6a5-44caa2621db9.jsonl
source_moment: 2027-01-01T23:34:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# Close says no harvest when nothing is left

## Context

Reported 2027-01-01 by a session that drives others. `sessions.py close` said a session "has not run
session-harvest" although it had: it had answered for all its files, then got one more request to
harvest, ran `harvest.py sweep` and `closing.py list`, and the list had nothing open, so it gave no
new `closing.py answer`. `harvested()` in `sessions.py` wants both a look and an answer after the
last message, and the printed advice ends the same way again.

## Recommended direction

A look after the last request counts when `closing.py` has nothing left to answer, or
`closing.py
list` with nothing open counts as the answer. A test for the second round.

## Migrated to

`harvest_steps()` and `harvested()` in `skills/parallel-agents-taudelta/scripts/sessions.py`, the
skill's `Harvest before the
close` paragraph, and the two cases in `tests/unit/test_sessions.py`.
