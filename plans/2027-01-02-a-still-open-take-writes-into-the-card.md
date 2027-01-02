---
status: landed
updated: 2027-01-02
---

# Taking an answer as still open writes into the card

## Context

Met twice on 2027-01-01, on decisions 21 and 18, with
`crowley.py take <n> --still-open --new ...
--understood ...`:

- The `--understood` line is appended to the card's `## Asked` text, so the person reads the agent's
  note as part of the question. It was removed by hand both times.
- After that edit the page still showed the old text, also after `crowley.py check`, until
  `crowley.py open --no-browser` was run.

## Recommended direction

Keep the understanding line out of what the card shows, and have `check` refresh the page or say
that it did not.

## Migrated to

- `skills/plan-conveyor/scripts/desk.py` (`_with_answer`, `cmd_check`) and their tests in
  `tests/unit/test_desk.py`
- `skills/plan-conveyor/references/decisions.md`, step 4 of the round trip
