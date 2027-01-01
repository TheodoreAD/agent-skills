---
status: abandoned
updated: 2027-01-01
---

# pr-scribe: further kinds of merge

## Context

The owner (2026-12-22): "the prs that are not features should have their own format, and judged on
the intent of the merge. [...] I haven't thought about other combos, add these to plans."

Seven kinds are built: feature, back merge, release, hotfix, revert, dependency bump and
regeneration (`skills/pr-scribe/references/format.md`, "The kind of change"). This plan holds the
ones that were proposed with them and left out, for the owner to decide.

## Candidates

- **Support patch** (`support/X.Y`, or a hotfix into one): the line it patches, the tag it makes,
  that no back merge follows. A hotfix into `support/*` already says the last of these.
- **Internal** (CI, tests, plans, tooling): impact `none` stated once and what it protects, without
  breaking changes, actions or release notes. Folding the sections that declare nothing already
  removed most of what this would save.
- **Conflict fix** (a branch that no longer merges): the conflicting files, the side kept in each,
  and what could now behave differently from either parent.
- **Others named as possible**: a merge from a long-lived integration branch, a rollback of a whole
  release, a pull request that only moves files.

A replay of another repository's history was on the list too. It is no kind of its own:
`--synthetic` marks it, and it takes the bundle shape.

## Open questions

- [NEEDS CLARIFICATION: Which other combinations need their own kind? Not yet thought through by the
  owner.]

## Recommended direction

Add none until one shows up in real use and its description reads wrong. A new kind is an entry in
`CHANGE_KINDS`, a branch name in `HEAD_KINDS` if one says it, and one function that returns its
computed blocks.

## Migrated to

- `skills/pr-scribe/references/format.md`, "The kind of change": the rule (decision 20), how a kind
  is added, and the candidates left out.
