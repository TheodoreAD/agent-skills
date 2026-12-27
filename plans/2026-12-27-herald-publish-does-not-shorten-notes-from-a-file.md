---
status: landed
updated: 2026-12-27
source_repo: personal/power-user-linux-setup
source_session: 6064be50-647e-4d6d-b16f-55427ad069dc.jsonl
source_moment: 2026-12-27T11:59:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# release-herald: publish with --notes-file does not shorten long notes

## Context

2026-12-27, the first release of `power-user-linux-setup` with a version: 277 changes, notes of
235,795 characters. `check` said "clean", then `publish --notes-file` ended with GitHub's HTTP 422,
"body is too long (maximum is 125000 characters)". Nothing was created, so a second try was safe.

The shortening exists: `seal_notes(..., limit=RELEASE_LIMIT)`. Only `notes_from_proposal` calls it,
so only `--notes-from-pr` gets it. Done by hand by calling that function from a script; `check` then
passed, and `publish` worked at 123,715 characters.

## Recommended direction

- `publish --notes-file` shortens the same way when the text is over `RELEASE_LIMIT`, and says how
  many changes it left out.
- `check` warns when a draft is over the limit.

## Also seen

- A pull request was listed under Breaking in the computed part with nothing in it that breaks a
  user: "agents-md: merging one's own pull request, and closing sessions". It was not sealed with a
  declared impact in the commit that carries it.
- In commits mode, 230 of the 277 lines were steps of a feature that has since moved to another
  repo. A longer way of grouping them would help a reader more than a list of 124,000 characters.

## Migrated to

`fit_for_release` and `check_notes` in `skills/release-herald/scripts/herald.py`, step 8 of its
`SKILL.md`; the wrong Breaking entry is `_reads_as_breaking`. The grouping wish is now
`plans/2026-12-27-herald-groups-the-steps-of-one-feature.md`.
