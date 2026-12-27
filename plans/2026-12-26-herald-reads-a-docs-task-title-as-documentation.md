---
status: landed
updated: 2026-12-26
source_repo: personal/repo-tasks
source_session: 0a2ba35e-9546-45ad-8028-4e919eecbc77.jsonl
source_moment: 2026-12-26T02:55:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# Herald reads a docs task title as documentation

## Context

repo-tasks 0.16.1, 2026-12-26: release-herald listed "docs.link-check takes any URI scheme as
external (#9)", a bug fix in shipped code (`Shipped: code`, `Impact: patch`), under
**Documentation**. `change_type` in `release-herald/scripts/herald.py` found no other word for it,
and `TITLE_VERBS` has `^(document(s|ed)?|docs)\b`, which matches the invoke namespace in
`docs.link-check`. Every task of a `docs.*` namespace gets the same.

## Open questions

None.

## Recommended direction

Do not take `docs` for the verb when a dot and a word follow it (`\bdocs\b(?!\.\w)`), with a test on
that title. An item that reaches `code` should also not be typed as documentation by its title
alone.

## Migrated to

`change_type` and `TITLE_VERBS` in `skills/release-herald/scripts/herald.py`, cases in
`tests/unit/test_herald.py`.
