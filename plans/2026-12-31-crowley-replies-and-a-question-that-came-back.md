---
status: doing
---

# Crowley: replies on shown things, and a question that came back

Asked for by the user on 2026-12-31: a shown thing offered only Fine and Wrong, with no way to type
a reply although its note asked "which ones do you like?". Two faults and `unshow` were added by the
session that drives this one, the same day.

## Built

- The text box stands open on every shown thing; words alone, Fine with words, Wrong with words.
- `show --part "<name>"` gives each file a Like and a No. `unshow <id>` takes a shown thing off.
- A process of an older version reads newer records, and a `wait` ends when the code changes.
- A question that waits for more (`take --still-open`) no longer comes back when a decision it rests
  on is answered. That was the cause: a record in side worktrees only, answered in words, stood in
  the Inbox again seven minutes later because its `depends-on` had been decided in between.

## Next

1. Gate, commit, push, CI, install, verify the installed copy and the running desk.
2. `unshow` the two shown things that are now asked as questions; the third stays.

## Not built

Asked with the second fault, and left for a later batch:

- `take --still-open` asks for what the card says now (new advice, `will`, what is awaited) or for
  its withdrawal, and refuses otherwise.
- A question asked a second time carries `--new "<one line>"`, shown on top beside the user's last
  words, and is not shown without it.

`references/decisions.md` already says that an answer which settles nothing changes the question or
ends it; nothing enforces it.
