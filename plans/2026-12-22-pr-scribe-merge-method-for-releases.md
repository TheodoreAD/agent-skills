---
status: landed
updated: 2026-12-22
source_repo: personal/power-user-linux-setup
source_session: d08021eb-9bff-4355-9e88-ca29b37a2357.jsonl
source_moment: 2026-12-21T23:12:00Z
source_plan: plans/2026-12-21-herdr-tsukimori-move-as-pull-requests.md
---

# pr-scribe merge: a method for release pull requests

## Context

`pr_scribe.py merge` squashes every pull request. A gitflow repository that squash-merges its
release pull request into `main` cannot merge the next one: the squash commit is not an ancestor of
`develop`, the merge base stays at the first commit, and the second release comes out `CONFLICTING`
as soon as `develop` touches a file `main` holds. A rehearsal on a throwaway repository (2026-12-22)
showed it, and showed that merging the release with a merge commit leaves `develop` 0 ahead and 1
behind with equal trees and the next release pull request `MERGEABLE`.

## Evidence

- Release 0.2.0 after a squash release 0.1.0: `mergeable=CONFLICTING state=DIRTY`, merge base the
  seed commit. A plain back-merge conflicted too; `git merge -s ours origin/main` on `develop` was
  the only one that worked.
- Release 0.2.1 by `gh pr merge --merge`: clean, then release 0.3.1 `MERGEABLE`.
- With "require branches to be up to date" on `main`, the release after a merge-commit release shows
  `BEHIND`, so `main` should require its checks without `strict`.
- **A third head needs the merge commit too: `sync/*` into `develop`** (found 2026-12-22 by
  repo-tasks' real-git lab, which now builds the sync). A sync pull request merged as a squash
  leaves `main` outside `develop`, so the next release conflicts on its version line, and
  repo-tasks' `release-start` refuses to begin from such a `develop`. A ruleset sees the target
  branch, not the head, so `develop` must allow both methods and the choice is the merger's: this
  skill is where it can be made for them.
- GitHub itself enforces `allowed_merge_methods` per target branch (verified on a throwaway
  repository: a merge commit into a squash-only branch and a squash into a merge-only branch were
  both refused), so the rule the skill follows and the rule the host enforces can be the same one.

## Open questions

- [DECISION: DECIDED 2026-12-22 by the owner: keep the head-based rule (release/_, hotfix/_ and
  sync/* merge by commit, everything else squashes; --method overrides). Built in agent-skills
  9e65774. (decided 2026-12-22)]
  - The question as it stood: Should `merge` take `--method squash|merge` with the squash as the
    default, or read the method from the base branch (`release/*` and `hotfix/*` heads into the
    production branch merge by commit, everything else by squash)?
- [DECISION: DECIDED 2026-12-22 by the owner: a release and a back merge carry their own
  merge-commit subject (for example Merge v0.1.0 into develop); the rollup stays as the pull request
  body. (decided 2026-12-22)]
  - The question as it stood: A merge commit has no use for the sealed rollup as its message; is the
    rollup kept only as the pull request body, with the default "Merge pull request" subject?

## Recommended direction

Read the method from the pull request: a head named `release/*`, `hotfix/*` or `sync/*` merges by
commit (into the production branch, or for `sync/*` into the development branch or an open release),
anything else by squash, with `--method` to override. It keeps the one command, needs no setting,
and matches the rule a ruleset can enforce on the host (`allowed_merge_methods` per branch, to
verify), so the skill and the repository agree.

## Built, 2026-12-22

The recommended direction is built in agent-skills commit `9e65774`: `merge` reads the method from
the head (`release/*`, `hotfix/*`, `sync/*` by merge commit, anything else squashed), `--method`
overrides, and the pull-ref fetch retries a ref GitHub has not made yet. The owner allowed fixing
anything from that session in other repositories ("you may solve anything you like from this
session"), which is approval to build it, not an answer to the two questions above: they stay open
for the owner's veto, and the plan stays until they are answered or dropped.

## Migrated to

- Which pull requests are merged by commit, why, and what the branch rules must allow:
  `skills/pr-scribe/references/format.md`, "Which pull requests are not squashed".
- Both questions were answered by the owner on 2026-12-22, so the paragraph above that calls them
  open is out of date.
