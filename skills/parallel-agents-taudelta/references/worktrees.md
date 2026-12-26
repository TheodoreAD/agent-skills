# Worktrees and merging

## Worktrees

Pass `isolation: "worktree"` to the Agent tool.

- **It starts from the default branch on the remote, not from your work.** Your unpushed commits are
  missing, and so is `develop` in a repo that uses gitflow. Commit first, then make the brief's
  first step `git merge <your branch>`. The setting `worktree.baseRef: "head"` starts from your
  current commit instead. Uncommitted changes never arrive either way.
- **An agent started from another agent's unmerged branch counts that branch's files as its own
  changes**, and tests them. Start it after the merge, or tell it to merge main the moment the
  branch lands.
- **Ignored files are missing**: the virtual environment, `.env`, downloaded tools. In Python, a
  project installed as editable in the main checkout's environment is imported from there, so
  without its own environment the worktree's tests check the wrong code. Name the setup command in
  the brief, or list the files in `.worktreeinclude`.
- **Stashes, branches, git config and hooks are shared** with the main checkout. One agent's stash
  shows up in another's list, and a branch can be checked out in only one place.
- **A worktree with commits or changes stays behind** when the agent finishes. **A command removes
  one only after it has checked that nothing is lost with it**: `sessions.py close` a session's own,
  and the checkpoint of `session-harvest` one that is merged, clean, unlocked, used by nobody and a
  day old. Where the checks pass, the user is not asked first. Where one fails, the worktree is kept
  and named with the reason: settle that, and never go around it with `--force`. Without
  `session-harvest`, list them with `git worktree list` after the merges and remove by the same
  rule. **An ignored file can go with its worktree**, so have the agent commit or report what is
  worth keeping.

## Merging what they made

One merger, one branch at a time:

1. **Read the diff**, not the report.
2. **Look for conflicts without touching the checkout**:
   `git merge-tree --write-tree --name-only <base> <branch>` exits 1 and names the files.
3. **Merge, then run the related tests on the merged result, once.** Two branches can each pass and
   fail together.
4. **If it is red, run the failed test alone and fix it** before the next merge. Not the whole suite
   again.
5. **Run the full gate once, after the last merge** and before the push.

For Python, the `python-testing-conventions-taudelta` skill, where installed, says what each run
holds.

Regenerate generated files instead of merging them by hand. When the same thing breaks a merge
twice, make it a check in that repo.

**In a repo with pull requests, keep one open at a time.** The next piece waits for the merge, or is
stacked on the first; it is not opened beside it.
