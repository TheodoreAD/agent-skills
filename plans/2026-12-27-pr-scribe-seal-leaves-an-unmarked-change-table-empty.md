---
status: landed
updated: 2026-12-27
source_repo: a private repository
source_session: 577f82fa-23f5-4c41-9d9a-09fb86faee57.jsonl
source_moment: 2026-12-27T01:37:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# Pr scribe seal leaves an unmarked change table empty

## Context

Seen 2026-12-27. A description written whole by hand (header, sections, prs:data) had a
`## What changed` section holding only its heading. `pr_scribe.py seal` reported the file sealed
with the right counts and left the section empty; `check` then failed with "the change table does
not match the diff: run `seal` (it recomputes the table)", on every repeat. Adding the line
`<!-- computed from the diff;`seal`regenerates this section -->` under the heading made the next
`seal` fill the table.

## Recommended direction

`seal` writes the table into a section that lacks the marker, or `check`'s error names the missing
marker.

## Migrated to

`replace_section` and its comment.
