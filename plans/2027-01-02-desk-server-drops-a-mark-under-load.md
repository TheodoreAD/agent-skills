---
status: idea
updated: 2027-01-02
---

# The desk drops a request when its screen file cannot be replaced

## Context

Seen 2027-01-02 in `inv quality.precommit` on Windows:
`tests/unit/test_desk.py::test_a_piece_stays_unread_until_they_mark_it` failed once with
`RemoteDisconnected`, and passed alone. The server thread had raised `FileNotFoundError` replacing
`screens.json.<random>.part` over `screens.json`, and closed the connection without an answer.

## Open questions

- [UNVERIFIED: what removes the part file before it is moved, and whether a person's press can meet
  the same thing or only the test.]

## Recommended direction

Reproduce under load; the press should be kept or answered with an error, never dropped.
