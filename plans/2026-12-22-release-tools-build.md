---
status: landed
updated: 2026-12-22
---

# Release tools build

The working plan of one session's job: what pr-scribe and release-herald must offer so that
repo-tasks' gitflow tasks can cut a release with them. The four designs it built are retired, each
into the reference files it names; this one holds what is left and the choices made on the way.

## Context

A driver session in power-user-linux-setup coordinates several repositories and owns the contract
between them (a brief in the plans store, version 1, 2026-12-22, which only the driver edits). The
owner approved changing, committing and pushing here by this repo's rules, without asking them. Open
choices take the option that is easiest to undo and are recorded below. The driver is messaged when
a piece is on `origin/main`, with its commits and anything that differs from the contract.

Work happens in the git worktree `.claude/worktrees/release-tools`, branch `worktree-release-tools`,
pushed to `origin/main` by fast-forward (`git push origin HEAD:main`). The installed skills on the
machine are the driver's to update. `skills/parallel-agents-taudelta` belongs to another session.

## Pieces

All are built:

1. The back merge that passes `check` as written (`de80f04`).
2. The ranked changelog, the Internal group, the hidden data block and a stricter `check`
   (`fac3368`).
3. The proposal comment (`87a15ce`) and `pr_scribe.py refresh` (`4a59d06`).
4. The kinds hotfix, revert, dependency bump and regeneration (`9ccbe6d`).
5. Folded sections and the bundle shape (`4d65021`).
6. `skills/herdr-mods-taudelta/references/herdr-tsukimori.md` says where the mods are authored and
   how a release of them reaches a machine.

## What the rehearsals proved

The driver ran a full release and a candidate cycle on a live repository, 2026-12-22. Proven there:
the proposal comment posted and edited, its refresh after every push and candidate, its freeze at
the merge, a draft published from it, `pr_scribe.py refresh` on a live pull request, a back merge
with a conflict settled by hand, and a hotfix that syncs into an open release branch.

Two findings, both fixed: a back merge was listed as a change of the next release when commits are
listed (`herald.py`), and a direct commit's declared impact was missing from the release description
(`pr_scribe.py`).

- [DECISION: the limit of about 500 visible words leaves out a release's one-line-per-member list,
  as `check` counts it. The driver, 2026-12-22.]

What is still untried is in `plans/2026-12-22-pr-scribe-after-the-first-release.md`.

The driver also sent what a review of the mods found; it is in `skills/herdr-mods-taudelta` and
`skills/javascript-testing-conventions-taudelta`.

## The contract, as far as it binds this repo

- Exit codes: 0 done or nothing to do; 1 it ran and someone has to act, one finding per line; 2 it
  could not run, one line on stderr.
- `describe --kind` takes `auto`, `feature`, `back-merge`, `release`, `hotfix`, `revert`,
  `dependency-bump`, `regeneration`. `auto` reads the head: `sync/*`, `release/*`, `hotfix/*`,
  `revert-*`, `dependabot/*` and `renovate/*`; anything else is a feature. `release` implies
  `--rollup`. The kind is on the first visible line and in `prs:data`.
- A back merge leaves no `<TODO>`, whatever the range holds, and claims nothing that has not
  happened. `seal` re-reads the head, so a description written before a last commit is right after
  it.
- `merge` gives a `release/*`, `hotfix/*` or `sync/*` head the subject "pull request title (#N)".
- `refresh N`: 0 current or updated and `check` passes; 1 updated but the author's words need work;
  2 when N is closed, merged or not pr-scribe's.
- `collect --proposed VERSION --head BRANCH [--previous TAG] [--pulls-repo SLUG]`.
- `propose --pr N --notes-file F`: checks F, creates or updates the one comment found by a hidden
  marker, visible title `Release notes proposal for vX.Y.Z` with the head and, in a candidate cycle,
  the candidate. 1 when `check` finds errors, nothing posted; 2 when N is merged or closed.
- `propose --pr N --refresh`: 0 current, updated, or no proposal; 1 when the words miss something
  now in the range, naming it; 2 as above.
- `publish --tag T --notes-from-pr N`: the draft's body is the proposal without its marker and
  title, links pointing at the tag; collects for T itself when nothing is cached; a draft unless
  `--live`.
- A proposal over 65,536 characters is shortened from the least important end of the ranking and
  says what it left out, never cut mid-text.

## Choices made while building

- [DECISION: a computed part of a description's prose sits between hidden `prs:auto` markers, so
  `seal` and `refresh` can rewrite it and leave the author's words around it alone. The markers are
  dropped from a squash message.]
- [DECISION: a back merge raises no candidates. What crossed was answered in the pull request that
  made it, and what the branch itself changed is its residue. It also needs no `Co-Authored-By:`,
  since code writes all of it.]
- [DECISION: the residue is computed from the two sides (the target commit the branch last took, and
  the tag its name carries), not from the merge commit's parents, so a second merge on the branch
  cannot hide how the first was resolved.]
- [DECISION: a changelog line uses the pull request's title as it stands. Its group comes from a
  `Type:` trailer when the author wrote one, else from what the change declares and touches. The
  Internal group lists what users never see, one line each, never described; a label such as
  `skip-changelog` still leaves a change out.]
- [DECISION: a proposal names authors without `@`, because a mention in a comment notifies that
  person; the release page writes `@login`.]
- [DECISION: a proposal counts only from an owner, member or collaborator, since `publish` turns the
  comment into a release and anybody may comment on a public pull request.]
- [DECISION: `propose --refresh` exits 1 once for a declared break, action or feature that arrived
  and that the words do not mention. The range's options (`--previous`, `--source`, `--pulls-repo`)
  are kept in the hidden block, so a refresh needs nothing but the comment.]
- [DECISION: neither skill's `description` changed, since a reworded one has to be measured first.]
- [DECISION: a release's `breaking` and `actions` are computed from its members, so a fix merged for
  a later candidate reaches the description on `refresh`. Its members are only ever added to.]
- [DECISION: a regeneration keeps its breaking candidates, because a generated schema that lost a
  key breaks its readers whoever wrote the file.]
- [DECISION: folding waits until no placeholder is left, and a folded section keeps its tag.]

## Migrated to

- The kinds, the computed parts, folding and the bundle shape:
  `skills/pr-scribe/references/format.md`.
- The proposal, its marker, who may write it and why it names nobody with `@`:
  `skills/release-herald/SKILL.md` and `skills/release-herald/references/research.md`.
- What is untried or open after the first real release:
  `plans/2026-12-22-pr-scribe-after-the-first-release.md`. Further kinds of merge:
  `plans/2026-12-22-pr-scribe-further-kinds.md`.
- Not migrated: the contract between the repositories, which each script's `--help` and tests now
  hold, and the order of the work.
