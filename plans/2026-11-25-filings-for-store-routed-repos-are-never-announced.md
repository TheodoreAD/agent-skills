---
status: in-progress
updated: 2026-11-29
source_repo: github.com-personal/hekate
source_session: 5f84bc91-7291-42b4-9474-846d42d45b23.jsonl
source_moment: 2026-11-25T11:35:00Z
source_plan:
---

# A plan filed --for a store-routed repo is never announced to that repo's sessions

## Context

plan-conveyor's `absorb` is the arrival signal for a plan another session files with
`new --for <repo>`. For a repo that keeps its own plans, the filing sits in that repo's store mirror
as in transit, and `absorb` offers it. For a repo routed to the store, the mirror is the plan's
permanent home, so `absorb` treats nothing there as in transit and stays silent by design.

That makes a filing for a store-routed repo invisible as an arrival. It lands in the very directory
that holds the repo's own plans, looks like one of them, and `list` shows it in the idea group with
nothing marking it as new or as coming from elsewhere.

Observed on hekate, which is store-routed:

- A power-user-linux-setup session filed
  `2026-11-08-pulse-prerequisites-landed-for-the-kind-stack.md` for hekate at 2026-11-08 20:25
  (store commit `416406a`). It was a fact report asking hekate to correct a stale line and point its
  doctor task at a new PULSE task.
- The hekate session had run `absorb` at its start, hours before the filing, and the session-harvest
  sweep ran `absorb` again 17 days later. Both were silent.
- It was found only because the harvest ran `list` for another reason and a title looked unfamiliar.
  Its content was then folded into the owning plan and the report retired.

The cost is a correction that a filer believes delivered and that nobody receives. It is the same
failure the `absorb` mechanism exists to prevent, on the route that most needs it: on a corporate
machine every repo is store-routed.

## Evidence

- Store commit `416406a`, the filing.
- The cited hekate session at `source_moment`: `list` showing the filing among ideas, after two
  silent `absorb` runs.
- Store commits `70999ba`, `b0d7f15` and `cd49ce2`, the fold-in and retirement.

## Open questions

Answered 2026-11-29 the way the question proposed: a store plan whose `source_repo` names a repo
other than this one. `new --for` writes it, and a native plan never has one. For "not yet touched",
the store's history settles it with no state to keep: only the filing commit has touched the plan,
or no commit has.

## Recommended direction

- Have `absorb`, for a store-routed repo, report plans whose `source_repo` names another repo and
  that this repo's history has not yet touched, as "filed for this repo", with the same one-question
  prompt as an absorption.
- Or have `list` mark those rows, so they stand out from the repo's own ideas.

## Done 2026-11-29

The first option. In a store-routed repo, `plans.py absorb` prints "N plan(s) filed for <repo> by
another repo's session, unread here", naming each plan's `source_repo`. `--json` carries them as
`filed_unread`. The first committed edit to a plan stops it being reported. `list` is unchanged:
`absorb` is the once-per-session call, so it is where an arrival is seen. plan-conveyor's SKILL.md
says so.

Verified by `test_absorb_announces_a_filing_for_a_store_routed_repo_until_it_is_touched`. It files
for a store-routed client repo, gets it announced while a native plan beside it is not, then commits
an edit and gets silence.

Verified 2026-11-29 on Linux, end to end, in a disposable WSL machine (local evidence). A fresh
`new --for` filing for a store-routed repo, once committed, was announced by `absorb` there, which
is the check this block asked for. The same run found an uncommitted filing announced too. That is
fixed in `44a44ac`, which holds it back as the repo-routed path already did.
