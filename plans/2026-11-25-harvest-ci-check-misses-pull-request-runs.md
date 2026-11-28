---
status: idea
updated: 2026-11-25
source_repo: github.com-personal/hekate
source_session: 5f84bc91-7291-42b4-9474-846d42d45b23.jsonl
source_moment: 2026-11-25T17:18:00Z
source_plan:
---

# session-harvest's CI check reports "no runs" for a session whose runs were all on PR branches

## Context

`harvest.py sweep` printed, for the hekate repo:

```text
== CI /home/tdumitrescu/projects/github.com-personal/hekate ==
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
  `gh run list --repo TheodoreAD/hekate --json headBranch,event,conclusion` listing six runs since
  session start on `feature/ci` (twice), `feature/hekate-core`, `feature/settings`,
  `feature/process-per-task` and `feature/app-retries`, all `pull_request`, all `success`.
- `gh run watch` calls in the same transcript, one per PR, which the sweep could have used to find
  the run ids.
- Twice more in the same session: the second harvest (seven runs, PRs #14 to #18) and the third
  (2026-11-25T18:29Z, three more runs, `feature/system-retries`, `feature/outbox` and
  `feature/migration-lock`, all `success`). Each harvest printed "no runs since this session began"
  for hekate. All ten runs were read as JSON by `gh run view` in the session itself.

## Recommended direction

- List runs since session start on every branch the session pushed (the transcript holds each
  `git push -u origin <branch>`, including through `inv gitflow.feature-finish`), or all runs since
  session start for the repo, attributing by `headSha` to commits this session made.
- When a branch the session pushed no longer exists, still report its runs, and say it was deleted.
