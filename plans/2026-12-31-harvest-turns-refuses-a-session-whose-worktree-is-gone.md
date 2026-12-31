---
status: landed
---

# `harvest.py turns` refuses a session whose worktree is gone

2026-12-31: a session started in a worktree of this repo, and the worktree was removed after its
branch was merged while the session stayed open. Its later `session-harvest` close-out ran
`harvest.py turns` from the main checkout, which refused: the transcript "belongs to" the worktree's
project folder, whose words may not be quoted into this repo ("a project no classified root
explains"). It is this repo's own transcript, so the close-out could not reread the user's words.

Likely direction, not checked against the code: classify a `--claude-worktrees-<name>` project
folder by the repo it was made from, also when the folder on disk is gone. It must stay a refusal
where that repo itself may not be quoted.

## Migrated to

- `Compartments._fold` in the three transcript readers, held together by
  `tests/unit/test_compartments.py`.
