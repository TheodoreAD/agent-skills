---
status: in-progress
updated: 2026-11-29
source_repo: github.com-personal/power-user-linux-setup
source_session: 31253bba-1d3a-497b-a728-4ee3002b5a97.jsonl
source_moment: 2026-11-08T15:46:00Z
source_plan:
---

# `absorb --apply` takes a filing its author is still writing

## Context

Rule shape: **followed and still produced the wrong outcome.** A power-user-linux-setup session ran
`plans.py absorb --apply` as `plan-conveyor` says, moments after another session (in hekate) had run
`plans.py new … --for github.com-personal/power-user-linux-setup` and before it had written the
body. `absorb` moved the untracked, empty skeleton `2026-11-08-ctlptl-analytics-opt-out.md` into the
repo's `plans/`.

The hekate session then wrote its full plan with `Write` to the store path — exactly the
resurrection `plan-conveyor`'s `Edit`-versus-`Write` PITFALL describes — and committed it
(`5fa498b`). So the store held the real plan and the repo an empty skeleton under the same name.
Nothing was lost, because the absorbing session noticed the skeleton was blank, checked `git log` on
the store path (never committed), deleted its copy, waited for the commit, and absorbed again. Every
one of those steps was a judgement call nothing prompted.

`links fix --yes` already refuses a dirty store ("another session may be holding a file there",
`_refuse_dirty_stores` in `scripts/plans.py`); `absorb` has no equivalent.

## Evidence

- This session's transcript, around 2026-11-08T15:45–15:46Z: the second `absorb --apply` listing
  `absorbed: 2026-11-08-ctlptl-analytics-opt-out.md`, then `git -C ~/plans log` on that path
  returning nothing, then `move … --to store` failing with `already exists`.
- Store commit `5fa498b` ("power-user-linux-setup: Opt ctlptl out of usage analytics when installing
  it"), 17:45:56 local, after the absorb.

## Open questions

Decided by the user 2026-11-29, on the recommendation: **skip it.** That matches `links fix`. A
filing whose author crashed before committing still shows in `pending`.

## Done 2026-11-29

`split_still_being_written` in `scripts/plans.py` reads one
`git status --porcelain --untracked-files=all` over the store mirror. Any filing it lists as
untracked or modified is left out of the report and of `--apply`, and is printed under "not offered:
uncommitted in the store". `--json` carries it as `not_offered_uncommitted`. SKILL.md says so beside
the absorb rules. Verified by `test_absorb_holds_back_a_filing_its_author_has_not_committed`: an
uncommitted filing is held and stays put, and once committed the next `--apply` absorbs it.

Verified 2026-11-29 on Linux, end to end, in a disposable WSL machine (local evidence). One clone's
`new --for` left an uncommitted skeleton for another, repo-routed clone, whose `absorb --apply`
printed "not offered" and left the file in the store. After `commit`, the next `--apply` absorbed
it. That is the race's shape through the real CLI, not the original two live sessions. The same hold
now covers store-routed announcements (`44a44ac`).

## Recommended direction

Have `absorb` treat an untracked or modified store file as not yet filed: list it under its own
heading in the report and leave it out of `--apply`. The filing commits within minutes in the normal
case, and the next `absorb` picks it up.
