---
status: landed
updated: 2026-12-27
source_repo: a private repository
source_session: e8906978-410e-442f-b156-2c71666f3d97.jsonl
source_moment: 2026-12-27T15:39:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# Pr scribe describe makes its folder

pr-scribe's `describe --out <dir>/pr.md` ends in a FileNotFoundError traceback when the folder does
not exist (seen 2026-12-27). The job rules of at least one repo tell each job to write to a folder
of its own under `.cache/`, which is new every time. Make the parent folder before writing.

## Migrated to

`cmd_describe` writes through `write`.
