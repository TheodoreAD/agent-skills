---
status: idea
updated: 2026-12-26
---

# `new --for` writes an absolute path its own push scan refuses

## Context

`plans.py new <topic> --for <repo>`, run in a repository outside the projects root, fills
`source_repo` with the absolute path of that repository: `source.rel or str(source.repo_root)` in
the command's code. The path holds the home folder and can hold the computer's name.
`plans.py commit` then commits the plan, and the push scan refuses the push, so the commit has to be
redacted and amended by hand.

## Evidence

Seen on 2026-12-10 while filing a plan from a scratch repository under the temp folder, with no
remote. The line was still there on 2026-12-26, read and not run again. Carried over from the
store's `2026-12-10-harvest-filed-misses-quoted-boundary-call.md`, whose own subject is gone.

## Recommended direction

Outside the projects root, write the folder's name alone, or `a repo outside the projects root`. A
test that files from such a repository and runs the scan over the result.
