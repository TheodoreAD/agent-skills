---
status: landed
updated: 2026-12-22
source_repo: personal/power-user-linux-setup
source_session: d08021eb-9bff-4355-9e88-ca29b37a2357.jsonl
source_moment: 2026-12-22T11:20:00Z
source_plan: plans/2026-12-22-herdr-tsukimori-first-release.md
---

# pr-scribe: formats by the intent of the merge

## Context

The owner (2026-12-22): "the prs that are not features should have their own format, and judged on
the intent of the merge. a back merge is not a feature, but might contain things that influence
develop if merge conflicts occur and need to be fixed on that branch, so i don't exactly know what
should be in it. I haven't thought about other combos, add these to plans."

pr-scribe has one format, written for a change: summary, breaking changes, actions, a review guide,
verification, trailers, and the computed table of what changed. A back merge (`sync/<tag>` into
`develop`), a release, a hotfix, a revert or a dependency bump is not that, and the form makes an
author write "None" in sections that do not apply or describe a change that is not there. The merge
method already follows the head (`release/*`, `hotfix/*`, `sync/*` by commit, agent-skills
`9e65774`); the description should follow the intent the same way.

## What decides the kind

The head and base branch names say the intent first (`release/*`, `hotfix/*`, `sync/*`, `support/*`,
`revert-*`, a bot's `dependabot/*`), then the content confirms or contradicts it (a `sync/*` that
carries a feature is a mistake worth saying). `describe` picks the kind, shows it on the first line,
and `check` applies that kind's rules, so a back merge is not asked for a summary of what it merges.

## The kinds, and what each should hold

| **Kind**                  | **What is it for**                                  | **What it holds**                                                                                                                                                                                               | **What it does not**                                      |
| ------------------------- | --------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------- |
| **Feature, fix, other**   | a change a reader can review                        | today's format                                                                                                                                                                                                  | n/a                                                       |
| **Back merge (`sync/*`)** | reconverge `develop` with what shipped on `main`    | the tag merged, the version rewrite (`X.Y.Z` to the next `.dev0`), and the **residue**: every conflicted file with the side taken and why, and anything the resolution put on `develop` that neither parent had | a summary of the release's features (already shipped)     |
| **Release**               | cut a version                                       | the rollup, the upgrade verdict, the release-notes proposal (`2026-12-22-release-pr-carries-the-release-note-proposal.md`), the version and the tag it will make                                                | review guide, per-commit detail                           |
| **Hotfix**                | a fix to what shipped                               | the fix, the version line, which open release or `develop` it must also reach and how (the redirect), the conflict the version line will cause                                                                  | a feature summary                                         |
| **Support patch**         | a patch to an old line                              | the line (`support/X.Y`), the tag it makes, that no sync follows                                                                                                                                                | a back merge's residue                                    |
| **Revert**                | take a change out                                   | what it reverts (the commit or pull request), why, and whether a release or tag already contains it                                                                                                             | a fresh summary of the reverted change                    |
| **Dependency bump**       | move a pinned version                               | the old and new version, the upstream changelog link, what in this repository uses it, the gate result                                                                                                          | prose; a bot's own body is enough                         |
| **Regeneration**          | a generated file re-derived                         | the command that regenerated it (pr-scribe already needs this for "safe to skip"), and that the output is the command's, not an edit                                                                            | a review of the generated lines                           |
| **Internal**              | CI, tests, plans, tooling with no user-facing reach | impact `none` stated once, what it protects                                                                                                                                                                     | the breaking, actions and release-notes sections entirely |
| **Conflict fix**          | repair a branch that no longer merges               | the conflicting files, the side kept per file, and what behaviour could differ from either parent                                                                                                               | a restatement of the branch's own change                  |

## The back merge, which the owner asked about

A back merge's own diff is, by construction, what `main` has and `develop` lacks, so it is a copy of
the release and says nothing new. What can matter is **the residue**: anything the merge changed
that is in neither parent, which happens when a conflict was resolved by hand, the version line was
rewritten, or a hotfix's hunk was kept or dropped. That is what an agent needs to know before it
builds on `develop`. The residue is computable: the difference between the merge commit and what an
automatic merge of the two parents would have produced (`git merge-tree --write-tree` against the
actual result), file by file.

## Open questions

- [DECISION: DECIDED 2026-12-22 by the owner: the residue (what the merge changed that is in neither
  parent), with a clean merge stated as one line. (decided 2026-12-22)]
  - The question as it stood: Is "the residue" the right content for a back merge? The owner has not
    decided ("i don't exactly know what should be in it"). Recommended: yes, with an empty residue
    stated as one line ("clean: no conflicts, only the version line moved"), so the usual case costs
    one sentence.
- Which other combinations need their own kind is asked in
  `plans/2026-12-22-pr-scribe-further-kinds.md`.
- [DECISION: DECIDED 2026-12-22 by the owner: derived from the head name, overridable with describe
  --kind, shown on the first line. (decided 2026-12-22)]
  - The question as it stood: Is the kind a field the author sets (`describe --kind`) with the head
    name as the default, or only derived? Recommended: derived, overridable, and shown on the first
    line.
- [DECISION: DECIDED 2026-12-22 by the owner: a back merge and a release carry their own subject
  (Merge v0.1.0 into develop). (decided 2026-12-22)]
  - The question as it stood: A merge commit's message is the host's "Merge pull request" unless
    pr-scribe gives it one. Recommended: a back merge and a release carry their own subject
    (`Merge v0.1.0 into develop`).

## Recommended direction

Start with the two kinds the first release needs, the back merge and the release, in the rehearsal
of `plans/2026-12-22-herdr-tsukimori-first-release.md` (power-user-linux-setup), since a first
release is where both are guaranteed to appear. `describe` derives the kind from the heads, `check`
applies a per-kind section list, and the rest of the table follows one kind at a time as each shows
up in real use.

## Migrated to

- The seven kinds, what each holds and where its facts come from:
  `skills/pr-scribe/references/format.md`, "The kind of change". The back merge's residue is there
  too.
- The kinds not built, with the owner's open question:
  `plans/2026-12-22-pr-scribe-further-kinds.md`.
- Not migrated: the note that a `sync/*` branch carrying a feature is a mistake worth saying. The
  residue shows it.
