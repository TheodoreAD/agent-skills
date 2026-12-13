---
status: landed
updated: 2026-12-13
source_repo: personal/repo-tasks
source_session: 84081ab1-d8d6-4570-9a3a-c910b1adc7d9.jsonl
source_moment: 2026-12-13T15:39:00Z
source_plan:
---

# Type-check `skills/*/scripts`

## Context

`skills/` is still not type-checked: `repo-tasks.toml` lists `skills*` under `[pyright] unchecked`
and `pyrefly.toml` covers `src*`, `tests*` and `tasks*`. The user decided on 2026-09-29 to check
`skills/*/scripts` with the `Any`/Unknown rules relaxed for them, the way `tests` has its own tier,
and to leave `skills/*/references/snippets/` out. What blocked it was repo-tasks deriving the
checker's config. pyrefly removed the block: this repo owns `pyrefly.toml`, so it needs nothing from
repo-tasks.

## Evidence

Measured 2026-12-13 on a scratch clone with pyrefly 1.5.3: `skills*` added to `project-includes`
gave 740 findings (581 `explicit-any`). With a `skills/**` sub-config setting the `Any` family to
`ignore` and the tests tier restated, 109: `missing-import` (20, the snippets' uninstalled
packages), `unnecessary-type-conversion`, `bad-argument-type`, `missing-override-decorator`.

## Open questions

## Recommended direction

1. In `pyrefly.toml`: add `skills*` to `project-includes`, exclude `skills/*/references/**`, and add
   a `[[sub-config]]` for `skills/**` with the `Any` family off. A declared `[[sub-config]]` replaces
   the shipped list, so restate the `tests/**` tier.
2. Drop `skills*` from `[pyright] unchecked` in `repo-tasks.toml`.
3. Fix what remains, then run the gate.

## Migrated to

- The tiers and their reasons: `pyrefly.toml`. The decision: `plans/2026-09-13-repo-tasks-consumer-sweep.md`.
- Not migrated: the measured counts.
