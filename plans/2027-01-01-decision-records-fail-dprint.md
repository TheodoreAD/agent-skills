---
status: landed
updated: 2027-01-02
---

# Decision records fail dprint

## Context

Seen 2027-01-01: after `decisions.py answer 23 --changed` and `answer 24`, `dprint check` fails on
the records. The command rewrites the front matter's quotes (`'…'` for `"…"`), collapses the padding
of the options table, and writes the effect line unwrapped, so every recorded answer needs a
`dprint fmt` before the gate passes.

## Open questions

None.

## Recommended direction

`decisions.py` leaves what it did not change as it was (front matter, tables) and writes new text as
the repo's formatter would, with a test that answers a formatted record and compares it.

## Done

[DECISION: 2027-01-02, `decisions.py` now keeps each part of a record that did not change as its
file has it, and writes new text as the formatter does: wrapped at 100 columns, double quotes,
padded tables.]

## Migrated to

- `skills/plan-conveyor/references/design-rationale.md`, "Pictures that are compared, and records
  that are answered": why unchanged parts are kept; the behaviour and its test are in
  `scripts/decisions.py` and `tests/unit/test_decisions.py`.
