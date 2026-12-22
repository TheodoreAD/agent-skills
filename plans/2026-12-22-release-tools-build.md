---
status: in-progress
updated: 2026-12-22
---

# Release tools build

The working plan of one session's job: what pr-scribe and release-herald must offer so that
repo-tasks' gitflow tasks can cut a release with them. The four designs it builds stay in their own
plans; this one holds the order, the progress, and the choices made on the way.

## Context

A driver session in power-user-linux-setup coordinates several repositories and owns the contract
between them (a brief in the plans store, version 1, 2026-12-22, which only the driver edits). The
owner approved changing, committing and pushing here by this repo's rules, without asking them. Open
choices take the option that is easiest to undo and are recorded below. The driver is messaged when
a piece is on `origin/main`, with its commits and anything that differs from the contract.

Work happens in the git worktree `.claude/worktrees/release-tools`, branch `worktree-release-tools`,
pushed to `origin/main` by fast-forward (`git push origin HEAD:main`). The installed skills on the
machine are the driver's to update. `skills/parallel-agents-taudelta` belongs to another session.

## Pieces, in order

1. **Back-merge guarantee** (`plans/2026-12-22-pr-scribe-formats-by-merge-intent.md`): a
   `describe --kind back-merge` description passes `check` exactly as written, always. **Merged.**
2. **Ranked changelog, Internal group, hidden data block, a stricter `check`**
   (`plans/2026-12-22-release-herald-ranked-changelog-and-data-block.md`): built before the
   proposal, whose computed part it is. **Merged.**
3. **The proposal comment** (`plans/2026-12-22-release-pr-carries-the-release-note-proposal.md`):
   `collect --proposed`, `propose`, `propose --refresh`, `publish --notes-from-pr`; and
   `pr_scribe.py refresh`. First look at what Kubernetes, Rust, Home Assistant and GitHub's
   generated notes do and record what was taken from each. **The proposal is merged; `refresh` is
   next.**
4. **The kinds** hotfix, revert, dependency bump and regeneration, same plan as piece 1.
5. **Folded empty sections, the bundle shape**, and a release description under about 500 visible
   words, its list of new files included
   (`plans/2026-12-22-pr-scribe-short-descriptions-and-folded-empty-sections.md`).
6. **Close-out**: retire the four plans and this one through `guide retire`, then tell the driver
   everything but the last item of the brief is merged, and stop. The last item, naming
   herdr-tsukimori as where mods are authored in
   `skills/herdr-mods-taudelta/references/power-user-linux-setup.md`, waits for the driver.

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

## Progress

- 2026-12-22: piece 1 merged (`de80f04`), reported to the driver.
- 2026-12-22: piece 2 and the proposal half of piece 3 built and merged, one commit each, both
  titled `release-herald: …`. Not verified on a live host: posting and editing the comment, and
  publishing from it. The driver's rehearsal does that.
- Next: `pr_scribe.py refresh N`, then pieces 4 and 5, which share one design: every kind names its
  computed blocks, and `describe`, `seal` and `refresh` write them through one function.
