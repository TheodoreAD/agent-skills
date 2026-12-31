---
status: idea
updated: 2026-12-23
source_repo: personal/herdr-tsukimori
source_session: 19c93ef0-7326-4e2a-9826-d76a594a40f1.jsonl
source_moment: 2026-12-22T22:15:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# Herdr shared state and local storage

## Context

Two facts for the skill `herdr-mods-taudelta`, `references/api-facts.md`. Both were found in the
running app on 2026-12-23, with every test green, while a second view was added to a mod.

- **`localStorage` is kept for each mod and each set of props.** Two blocks of one mod with
  different `props` do not see each other's values, and nothing says so: the read is just empty.
  Herdr's manual has it in half a line ("shared by mod and props"). What two views of a mod both
  need goes through `shared`/`setShared`, which also draws them again.
- **`shared(key)` answers `null` for a value nobody set**, not `undefined`; the type says only
  `unknown`. A check for `=== undefined` is never true. A stand-in for tests has to answer `null`
  too, or it hides exactly this.

## Recommended direction

Add both to `references/api-facts.md`, and the first to "The failures that say nothing" in
`SKILL.md`, with the date.

## Migrated to

- `skills/herdr-mods-taudelta/references/api-facts.md` and failure 12 of `skills/herdr-mods-taudelta/SKILL.md`
