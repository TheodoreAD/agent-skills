---
status: doing
---

# Crowley: replies on shown things, and a question that came back

Asked for by the user on 2026-12-31: a shown thing offered only Fine and Wrong, with no way to type
a reply although its note asked "which ones do you like?".

## Built, waiting for gate and push

- The text box stands open on every shown thing; words alone, Fine with words, Wrong with words.
- `show --part "<name>"` gives each file a Like and a No.
- `unshow <id>` takes a shown thing off the page.
- Unit tests and browser flows pass; the three open items were seen with the new page from a copy of
  the desk's state.

## Next

1. Run the gate, commit, push.
2. A running older process died on a new key
   (`Given.__init__() got an unexpected keyword argument
   'doc'`, `desk_state.py` `_in`): ignore
   unknown fields in every record read from the desk, and end or reload a long `wait` when the
   installed code changes.
3. A question answered in words and taken with `--still-open` stood in the Inbox again within
   minutes, unchanged, while three worktrees of one repo held its record and the main checkout did
   not. Find the cause with a test.
4. Asked with it: `take --still-open` wants what the card says now or a withdrawal; a question asked
   again carries `--new "<one line>"`, shown beside the user's last words; `references/decisions.md`
   says that an answer which settles nothing changes the question or ends it.
5. Install, verify the installed copy and the running desk, then `unshow` the two shown things that
   are now asked as questions (the third stays).
