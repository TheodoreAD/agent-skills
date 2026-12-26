---
status: abandoned
updated: 2026-12-26
source_repo: github.com-personal/hekate
source_session: 5f84bc91-7291-42b4-9474-846d42d45b23.jsonl
source_moment: 2026-11-27T18:49:00Z
source_plan:
---

# session-harvest's "this repo's open plans naming a file this session changed" skips the store mirror

## Context

Step 5's check lists this repo's open plans that name source files this session wrote. It exists for
the failure where a session lands what a plan designed and never touches the plan.

hekate keeps every plan in the store mirror `github.com/TheodoreAD/hekate/`, not in a `plans/`
directory. So the sweep sorted the repo's own design plan into "plans elsewhere naming a source file
this session changed". This repo's own section printed `none`.

Kind: the rule was **followed and still produced the wrong outcome**. The check ran as written,
aimed at a repo layout this repo does not have.

## Evidence

The harvest sweep ran at boundary 2026-11-27T20:48:25+02:00 in hekate session
`5f84bc91-7291-42b4-9474-846d42d45b23`. It printed:

- `== this repo's open plans naming a file this session changed ==` → `none`
- under "plans elsewhere":
  `/home/me/plans/github.com/TheodoreAD/hekate/2026-11-08-hekate-framework-design.md`, naming
  `codec.py, messages.py, settings.py, test_codec.py, test_whole_system.py`

That plan was this repo's, and it was stale in exactly the way the check exists to catch.

- **Status:** it read `status: idea`, though six of its pieces had been built and merged (PRs #7 to
  #35).
- **Date:** it read `updated: 2026-11-08`, though the session had edited it three times.

`plans.py list` showed it; the harvest caught it only by reading that listing. Fixed by
`set-status … in-progress` (store commit 9416f22).

## Open questions

## Recommended direction

Treat the repo's store mirror as "this repo's own plans" for this check, and keep it out of the
"plans elsewhere" check. `plans.py where` already resolves which store directory a repo routes to.
Also flag an own plan whose `updated:` is older than this session's last write to it.

## Done 2026-11-29

- **`own_plan_dirs`:** `harvest.py` now returns `<repo>/plans` plus every `read_dirs` entry from
  `plans.py where --path <repo> --json`, parsed even when `where` exits 3.
- **Both checks use it:** `plans_this_session_may_have_landed` reads those directories, and
  `superseded_candidates` skips any plan inside them.
- **Unstamped plans:** an own plan this session edited whose `updated:` predates the session is
  listed whatever it names, and is never folded into the vocabulary count. That is the second half
  of the recommendation, compared against the session start rather than against the last write,
  because `updated:` is a date.
- **Docs:** session-harvest's SKILL.md says both.

## Verification

- `test_a_store_routed_repos_mirror_is_its_own_plans_and_not_somebody_elses` reproduces the
  2026-11-27 shape: the mirror plan is a candidate here and absent from "plans elsewhere".
- `test_own_plan_dirs_reads_the_mirror_from_plans_py_where` and
  `test_an_own_plan_edited_this_session_but_never_restamped_is_listed` cover the other two parts.
- `harvest.py sweep --only plans` ran clean against this session.

[UNVERIFIED: the original repro, `harvest.py sweep --only plans` in a hekate session on the Linux
machine after `skills update -g` there. That repo is not cloned on the Windows machine where this
was built, so it is the one check left before this can land.]

## Answered 2026-12-26

The check itself is gone from the sweep. Its question is `plans.py check`'s now, which reads the
repo's `plans/` and its store folder alike (`plans/2026-12-23-session-harvest-complete-review.md`).

## Migrated to

- **The check** - `plans.py check`, which reads a repo's `plans/` and its store folder alike.
- Nothing else to migrate.
