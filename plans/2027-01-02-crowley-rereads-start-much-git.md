---
status: landed
updated: 2027-01-02
---

# Crowley rereads start much git

## Context

An open Crowley page has each desk read again every 30 s (`FRESH` in `desk_listen.py`), by running
`crowley.py subjects` in a process of its own (`look_again`). Measured on 2027-01-02 with git's
trace (`GIT_TRACE2_EVENT`) on the made-up one-repo desk of `tests/browser/conftest.py`, ten
questions, on a loaded Windows machine: 64 `git` processes and about 10 s per re-read, the same on
the second run. The code had the default-branch and finished-plans reading of this date in it.

- 20 `rev-parse --verify`
- 18 `rev-parse --show-toplevel`
- 8 `rev-list --max-parents=0`
- 5 each of `worktree list`, `symbolic-ref --quiet`, `merge-base --is-ancestor`

Page requests do not wait on it, but with several desks it is a few hundred processes each half
minute for as long as the page is open. The tests pay the same:
`plans/2026-12-31-full-gate-holds-test-places-while-idle.md` has their figures.

## Open questions

## Recommended direction

Most of these ask the same thing of the same repo several times in one short-lived process. Remember
the answers for the length of one `subjects` run only (never in the listener, which lives for
hours), starting with `--show-toplevel` and `--max-parents=0`, and count again with the same trace.
A test that caps the count for one re-read keeps it down.

## Migrated to

- `skills/plan-conveyor/scripts/plans.py` (`remembered`, `REMEMBERED`) and `desk.py`
  (`cmd_subjects`)
- `tests/unit/test_desk.py`, which fails when one reading asks git the same thing twice
