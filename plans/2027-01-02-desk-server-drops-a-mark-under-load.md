---
status: landed
updated: 2027-01-02
---

# The desk drops a request when its screen file cannot be replaced

## Context

Seen 2027-01-02 in `inv quality.precommit` on Windows:
`tests/unit/test_desk.py::test_a_piece_stays_unread_until_they_mark_it` failed once with
`RemoteDisconnected`, and passed alone. The server thread had raised `FileNotFoundError` replacing
`screens.json.<random>.part` over `screens.json`, and closed the connection without an answer.

## Open questions

- Found: nothing removed it. Two writers took one part name, so a person's press could meet it as a
  test did.

## Recommended direction

Reproduce under load; the press should be kept or answered with an error, never dropped.

## Migrated to

- `skills/plan-conveyor/scripts/desk_state.py` (`write_json`) and `desk_listen.py` (`do_POST`), with
  the reason at each
- `tests/unit/test_desk.py`, the two tests of a write and of a press
