---
status: landed
updated: 2026-12-28
source_repo: # a private repo
source_session: 5f84bc91-7291-42b4-9474-846d42d45b23.jsonl
source_moment: 2026-11-25T17:18:00Z
source_plan:
---

# session-harvest's CI check reports "no runs" for a session whose runs were all on PR branches

## Context

`harvest.py sweep` printed, for a private repo:

```text
== CI /home/me/projects/github.com-personal/<repo> ==
  no runs since this session began
```

The session had six CI runs that afternoon, all `success`, every one on a `pull_request` event from
a `feature/*` branch. Each branch was deleted when its PR was squash-merged
(`gh pr merge --squash --delete-branch`, which repo-tasks' gitflow flow uses), and the repo's
workflow deliberately does not trigger on pushes to `develop`, the branch the session ended on:
squash-merged PRs were already tested by their PR run, and the repo is private, so each run spends
Actions minutes. So the check, which looks at the session's current branch, saw nothing.

The zero was right about `develop` and wrong about the session. It reads as "nothing to check" in
exactly the gitflow-with-PRs shape that every repo using repo-tasks' `gitflow.feature-finish`
follows. A red PR run that the session ignored before merging would be reported the same way.

## Evidence

- The cited session, at `source_moment`: the sweep's CI section above, and
  `gh run list --repo TheodoreAD/<repo> --json headBranch,event,conclusion` listing six runs since
  session start on `feature/ci` (twice), `feature/core`, `feature/settings`,
  `feature/process-per-task` and `feature/app-retries`, all `pull_request`, all `success`.
- `gh run watch` calls in the same transcript, one per PR, which the sweep could have used to find
  the run ids.
- Twice more in the same session: the second harvest (seven runs, PRs #14 to #18) and the third
  (2026-11-25T18:29Z, three more runs, `feature/system-retries`, `feature/outbox` and
  `feature/migration-lock`, all `success`). Each harvest printed "no runs since this session began"
  for it. All ten runs were read as JSON by `gh run view` in the session itself.

## Recommended direction

- List runs since session start on every branch the session pushed (the transcript holds each
  `git push -u origin <branch>`, including through `inv gitflow.feature-finish`), or all runs since
  session start for the repo, attributing by `headSha` to commits this session made.
- When a branch the session pushed no longer exists, still report its runs, and say it was deleted.

## Done 2026-11-29

- **Attribution by SHA:** when this session's output reported making commits (`commit_receipts`),
  `ci_runs` also lists the last 50 runs since session start on every branch. It keeps those whose
  `headSha` starts with one of those commits and whose branch is not the current one. That is the
  second of the two recommended options. Attributing by SHA needs no parsing of push commands, and
  never claims a parallel session's runs.
- **Deleted branches:** a run on a branch with no `refs/remotes/origin/<branch>` is printed as
  "deleted on origin as last fetched".
- **Red runs:** a run on any listed branch that did not succeed is counted in a line of its own, so
  a red PR run merged anyway is visible.
- **Docs:** session-harvest's SKILL.md says so in its CI bullet.

## Verification

- `test_ci_reports_this_sessions_pr_runs_on_branches_since_deleted` uses the 2026-11-25 shape:
  `develop` with no runs, PR runs on deleted feature branches, and one red. It also checks that
  another session's run is not claimed.
- `test_ci_without_session_commits_asks_only_about_the_current_branch` checks the old cost is kept
  when the session made no commits.
- `harvest.py sweep --only ci` ran against this session's two repos.

(closed here: UNVERIFIED: the original repro, the sweep of a session in that gitflow repo, on the Linux machine,
after `skills update -g` there. That repo is not cloned on the Windows machine where this was
built.]

## Answered 2026-12-26

Kept through the cuts of the review: `ci_runs` still finds runs on other branches by the commits
this session made, and those commits are now found by the time of the call that made them,
`git commit -q` included.

## Migrated to

- Built in: harvest.py `ci_runs` and tests/unit/test_harvest.py.
- Still open: plans/2026-12-28-loose-ends-from-retired-plans.md, under testing.
- Not migrated: the reasoning and rejected alternatives above, read back with `plans.py archive`.
