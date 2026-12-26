---
status: idea
updated: 2026-12-26
repo: github.com/TheodoreAD/agent-skills
source_repo: personal/repo-tasks
source_session: b80b0648-6c0c-44f0-87f1-cb5718290fb1.jsonl
source_moment: 2026-12-25T23:14:00Z
source_plan: # A worktree after a squash, and a title with two dashes

Met while repo-tasks was switched to gitflow, 2026-12-26. Read in the installed copies.

## Evidence

1. **`sessions.py` (parallel-agents-taudelta) calls squash-merged work unpushed.** `unpushed` asks
   `git log <branch> --not --remotes --branches` (lines 878, 956 and 1003). After a squash whose head
   branch was deleted on GitHub, the branch's own commits are on no remote, so closing the session is
   refused although the work is in `develop`. `pr_scribe.py merge` deletes the head by default, and
   `inv protect.apply` turns on "automatically delete head branches", so this is the usual case.
   `leftovers.py` (session-harvest) keeps such a worktree for the same reason: `merged_into` asks only
   for ancestry. Read, not run: the two squashed branches here were deleted by hand, after comparing
   the files.
2. **`pr_scribe.py describe` takes a title that `check` refuses.** `--title "protect.apply
   --develop-direct: ..."` was accepted, filled in and sealed; `check` then said "a title cannot
   contain `--` (it would end the hidden comment)". An option's name in a title is ordinary.

## Recommended direction

1. Count a branch as merged when GitHub says that a merged pull request had exactly this head commit
   (`gh pr list --state merged --head <branch> --json headRefOid`), or when merging it into the
   default branch changes no file (`git merge-tree --write-tree`). Both tools by the same rule.
2. Refuse the title in `describe`, or write the dashes in an escaped form inside the comment.
