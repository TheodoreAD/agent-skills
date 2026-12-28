---
status: in-progress
updated: 2026-12-28
source_repo: personal/power-user-linux-setup
source_session: 8bac6bda-943f-4d94-a72b-0844c5844359.jsonl
source_moment: 2026-12-25T13:35:00Z
source_plan:
---

# Scan friction on a worktree branch

## Context

A session on a worktree branch, which has no upstream, pushes with `git push origin HEAD:master`.
Two things went wrong with the confidentiality scan there.

## Evidence

- `plans.py scan --mode outgoing` answered `(outgoing: 2105 commit(s), --all)` and exited 1 on hits
  from already published history, for a push of one commit.
  `scan --mode history --range origin/master..HEAD` scanned exactly that commit and passed. The
  global rule asks for one scan of exactly what the push publishes, which `outgoing` cannot give
  here.
- `harvest.py sweep` then reported `0 scan call(s) naming it` and "no scan ran before these commits
  went out". The scans had run, in the `--mode history --range` form, each before its push.

## Open questions

## Recommended direction

With no upstream, have `outgoing` take the range from the remote's default branch. Have the sweep
count a `--range` scan.

## 2026-12-26: the scan half is fixed, the sweep half is open

`outgoing` on a branch without an upstream now takes what no branch of the push remote holds (commit
7329bd1). Still open: `harvest.py sweep` should count a `scan --mode history --range` call as the
scan before a push. It is session-harvest's, where a branch was unmerged on this day.
