---
status: landed
updated: 2026-12-26
source_repo: personal/herdr-tsukimori
source_session: 93c698c5-674f-49a2-81bf-c3f13596a70a.jsonl
source_moment: 2026-12-22T15:30:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# pr-scribe: `describe --base` reads a stale local branch

## Context

`describe --base develop` hands the name to git as it is, so it means the clone's **local**
`develop`: in `gather_facts`, `git("merge-base", base_ref, head)`. When pull requests are merged on
the host one after another, the local branch stays where it was, and the next description covers the
earlier ones too. Nothing warns.

**What happened** (herdr-tsukimori, 2026-12-22): #40 was merged through `merge`. The branch for #41
was then made from `origin/develop`, and described with `--base develop` while the local `develop`
was one merge behind. The description of #41 repeated #40's summary and counted its files. `seal`
and `check` passed, since both recompute from the commits the description records. `open` pushed it,
and `merge` wrote it into the squash commit 42cb25a. The code was right. The description on GitHub
could be corrected, the commit message could not without a force push.

[PITFALL: `check` cannot see this. A description that is about too much is consistent with itself,
so it needs a comparison with the host.]

`refresh` does not have the problem: it takes the base from the host's tips (`remote_tips`) and
fetches it. `gitflow.release-finalize` in repo-tasks passes `origin/<target>`, so it doesn't either.

## Open questions

[DECISION: No. describe and seal stay offline and warn from the last fetch; open and update ask the
host and refuse. Decided by the session that built it, 2026-12-26, not by the user. (decided
2026-12-26)]

The question as it stood: should `describe` contact the host by default? It runs offline today. A
comparison with `origin/<base>` as last fetched needs no network, and would have caught #41, where
`origin/develop` was current.

## Recommended direction

1. In `describe`, when `--base` is a bare branch name and `origin/<name>` exists and is ahead of the
   local one, warn and name both commits, or use `origin/<name>`. The warning is the smaller change,
   and the documented meaning stays.
2. In `open` and `update`, compare the recorded base with the merge base against the branch on the
   host, and refuse with the command that repairs it. `open` already talks to the host.
3. A test with a clone whose local base is one merge behind: today the description takes in the
   earlier change.

Until then: `git fetch`, and pass `--base origin/develop`, or move the local branch first.

## Migrated to

`skills/pr-scribe/scripts/pr_scribe.py`: `warn_of_stale_base` and `refuse_base_behind_host`; the
procedure in `skills/pr-scribe/SKILL.md` (commit 7be4366). The open question is settled: `describe`
stays offline and warns from the last fetch, `open` and `update` ask the host.
