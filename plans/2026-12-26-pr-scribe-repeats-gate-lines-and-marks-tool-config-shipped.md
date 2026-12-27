---
status: landed
updated: 2026-12-26
source_repo: a private repository
source_session: 91f90cc4-dbef-4a37-b6ad-7b8c2aaa3be9.jsonl
source_moment: 2026-12-26T13:33:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# Pr scribe repeats gate lines and marks tool config shipped

Seen once, on the first pull request of a private repo switched to gitflow (2026-12-26, its number
1). To be mended when a second reading finds it too.

- Verification, "Ran", built from commit trailers, lists three near-identical lines: "inv
  quality.precommit on the swept tree", "inv quality.precommit; inv doctor, which says each tool
  loads its base", "inv quality.precommit".
- The squash message says "Shipped: config, deps" and the impact floor is minor, for a change to
  lint and formatter configs, a tool pin and a development version. Nothing of it reaches a user of
  the package.

## Migrated to

`_without_repeats`, `ROOT_TOOL_CONFIGS`, `DEV_TOOL_TABLES` and `dev_only_manifests` in
`skills/pr-scribe/scripts/pr_scribe.py`; the rule in `skills/pr-scribe/references/format.md`. Not
waited for: the second sighting the plan asked for, since the faults were assigned to be fixed.
