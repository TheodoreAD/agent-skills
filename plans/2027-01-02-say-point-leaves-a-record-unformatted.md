---
status: landed
updated: 2027-01-02
---

# A ticked wish leaves the record unformatted

## Context

Seen 2027-01-02 on decision 19: `crowley.py say 19 --point 1 --went-to <plan>` writes the ticked
line in one piece, past 100 columns, and `dprint check` then fails on the record. `decisions.py` was
fixed the same day for recorded answers; this write was not.

## Recommended direction

Wrap the ticked line as the rest of a record is wrapped, with a test like the one for answers.

## Migrated to

- `skills/plan-conveyor/scripts/desk_questions.py` (`point_line`) and its test in
  `tests/unit/test_desk.py`
