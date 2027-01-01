---
status: abandoned
updated: 2027-01-01
---

# The gate fails on the pictures of decision records

## Context

Seen 2027-01-01: `inv quality.related` stops at `docs.link-check` with 16 broken links, every one a
`pic:<name>.png` link in `docs/decisions/` (cards 16, 21 to 24). Such a link names a picture that
Crowley keeps outside git, so it is not broken. The steps after the link check do not run, and the
gate stays red for every session.

## Open questions

- [UNVERIFIED: `docs.link-check` is repo-tasks' task. It may take a scheme to skip in
  `repo-tasks.toml`; else the change belongs in repo-tasks and is filed there.]

## Recommended direction

Have the link check pass over `pic:` links.

## Migrated to

Nowhere: there is nothing to change. The pinned repo-tasks (v0.20.0) already passes over `pic:`
links (`_SCHEME_RE` in its `docs.py`), and `inv docs.link-check` exits 0 in a worktree synced to the
pin. It failed where the environment held another repo-tasks build without that line; `uv sync`
there ends it.
