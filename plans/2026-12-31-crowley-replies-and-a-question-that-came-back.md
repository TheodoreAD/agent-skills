---
status: planned
---

# Crowley: enforce that an answer which settles nothing changes its question

## Where it stands

Shipped on 2026-12-31 (`2d56f2c` and the commit before it), installed, and served by the running
desk:

- a text box on every shown thing, `show --part`, `unshow`;
- a question put off by `take --still-open` no longer returns when a decision it rests on is
  answered;
- older running processes read newer records, and a `wait` ends when the code changes.

## Left to build

Asked for on 2026-12-31 by the session that drives the game's work, after the question came back:

1. `take --still-open` asks for what the card says now (new advice, `will`, what is awaited) or for
   its withdrawal, and refuses otherwise. Today the sentence in `references/decisions.md` asks for
   it and nothing enforces it.
2. A question asked a second time carries `--new "<one line>"`, shown on top beside the user's last
   words, and is not shown without it.

The trap to test with: a record that only side worktrees hold, with a `depends-on`, where the first
worktree in `git worktree list` has merged the taken copy.

## Known limits of what shipped

- `show --part` needs one name for each `--file`; things shown before it have no marks.
- A put-off written before this still has the states of `depends-on` in its mark, so an answer to
  one of those can still bring it back, once.
