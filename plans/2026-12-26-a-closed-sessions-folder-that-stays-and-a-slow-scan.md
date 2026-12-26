---
status: idea
updated: 2026-12-26
source_repo: personal/ataraxia
source_session: dfdd6449-a4f3-4f4d-aeee-d966b59813dc.jsonl
source_moment: 2026-12-26T00:52:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# A closed session's folder stays behind half deleted, and a scan that takes minutes on a new branch

## Goal

`sessions.py close` leaves no folder behind, or says truly what is left and who holds it. The outgoing scan costs a second on every branch.

## 1. The folder that stays (2026-12-26, twice in one night)

- **Seen**: `close` ended with "worktree kept at <folder>: fatal: '<folder>' is not a working tree". Git no longer knew the folder and the session's branch was still there. One folder held 15,498 files (296 MB), the other 31,849 (2.7 GB). Neither held anything that cannot be built again.
- **Why, from `remove_worktree` in sessions.py**: `git worktree remove` first signs the worktree off and then deletes. When the deleting fails (a file in use) or outlasts the runner's time limit [UNVERIFIED which of the two at 2.7 GB], the next of the five attempts finds no working tree, and its error is the one reported. The return before `branch -D` leaves the branch as well.
- **One cause was the driver itself**: its shell had its current folder inside the worktree (a `Set-Location` there), and its background commands' shells too. On Windows an open current folder cannot be deleted, not even an empty one. A `python` run from there also starts that worktree's `.venv`, and then holds it.
- **Proposed**:
  1. After a failed attempt look whether git still lists the folder. If not, delete the rest by hand, after the same check that it holds nothing unsaved (made before the first attempt), then go on to the branch.
  2. If something holds it, name the process by its id, name and start, and say when it is the driver's own shell.
  3. A sentence in the skill: read another session's worktree by its path or with `git -C`; never change the shell's folder into it.
  4. `tidy` looks for folders below `.claude/worktrees/` that git does not list.
- **Check**: a test in which the first `worktree remove` signs off and then fails; one with a folder in use.

## 2. The scan on a branch that was never pushed

- **Seen**: `plans.py scan --mode outgoing` takes 1 s on develop and 134 to 146 s on a new `pr/` branch of a repository with a long history, cut from a develop that is pushed.
- **Likely** [UNVERIFIED]: without an upstream it takes every commit for outgoing.
- **Proposed**: outgoing is what no remote branch holds (`git rev-list HEAD --not --remotes`), also without an upstream; the same for a detached head.
- **Check**: the count of commits it scans on such a branch, in a test.
