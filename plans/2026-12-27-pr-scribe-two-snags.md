---
status: landed
updated: 2026-12-27
source_repo: a private repository
source_session: b145eb55-8254-4ad9-b20f-253556416084.jsonl
source_moment: 2026-12-27T03:26:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# Pr scribe two snags

## Context

Met 2026-12-27 writing a pull request's description with pr-scribe.

- `describe --out .cache/<job>/pr.md` crashes with a `FileNotFoundError` traceback in `cmd_describe`
  when the folder does not exist yet. Make the parent folder.
- A dismissed candidate written with a colon after its backticked id is refused with "a dismissed
  candidate needs its id in backticks", though the id is in backticks: `CANDIDATE_RE` wants a space.
  Accept the colon, or say the form in the message.

## Migrated to

`cmd_describe` writes through `write`; `CANDIDATE_RE`.
