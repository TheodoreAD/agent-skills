---
status: landed
updated: 2026-12-26
source_repo: personal/herdr-tsukimori
source_session: d347580a-439a-4516-a33f-b567891699c1.jsonl
source_moment: 2026-12-23T11:41:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# Session harvest: how it does things, and making it faster

## Context

The user, 2026-12-23, while a harvest ran: "add a plan to review how the sessions harvest does
things, it might need some parallelism to make it faster."

`2026-12-23-session-harvest-complete-review.md`, filed the same day from another session, already
plans the review of the whole skill: what it is worth, what to keep, what to cut. It says nothing
about speed. This plan is that part, and is best done with it: what the review cuts need not be made
faster. The two can be joined by whoever picks them up.

## Evidence

Measured on the Windows PC on 2026-12-23, in a harvest of a herdr-tsukimori session that had touched
two repos with a remote. One run each, other sessions were working at the time.

**The script's steps**: `sweep` 25 s, `filed` 3.1 s, `skills-state` 1.4 s, `turns` 0.4 s, `boundary`
0.2 s. `harvest.py` uses no threads.

**Inside `sweep`** (24.6 s): 135 programs, one after the other, take 23.5 s of it. Python's own work
is 1.1 s.

- `plans.py absorb`: 6.4 s in 2 calls, one of them 6.0 s.
- `git rev-parse`: 5.1 s in 106 calls of about 50 ms.
- `gh run list`: 4.2 s in 4 calls, the longest 1.6 s.
- `git fetch`: 4.1 s in 2 calls, the longest 2.0 s.
- The other 21 calls: 3.7 s, the longest 0.7 s.

**Writing down what was found** took longer than the sweep: eight plans were committed with
`plans.py commit`, one after the other, at 7 to 9 s each, about a minute. Each call scans and pushes
by itself.

**The agent's own reading** was not timed. `sweep.md` and `reporting.md` together are 52 KB, and the
sweep printed about 150 lines on sockets, Windows' own processes and scratch files, of which none
needed anything.

## Open questions

- [UNVERIFIED: why one `absorb` takes 6 s. It was not looked into.]
- [UNVERIFIED: the same figures on the Linux machine. Starting a program is cheaper there, so the
  106 `rev-parse` calls may not matter.]

## Recommended direction

In this order, since the first two need no parallel work:

1. **Ask less.** Keep the answer of `git rev-parse` for each folder within a run. Find out what the
   106 calls ask; most should be the same few.
2. **Look into `absorb`'s 6 s** in `plan-conveyor`. Parallel work cannot make the sweep shorter than
   its longest call.
3. **Run what only waits side by side**: the sections of `sweep` that don't need each other (absorb,
   fetch, `gh`, processes, sockets, docker, scans) in a small thread pool, about 8 at once. Two
   orders must stay: a repo is fetched before its state is read, and nothing runs two git commands
   that write in the same repo at once. Collect each section's result and print in today's order, so
   the output does not change.
4. **One push for several plans**: let `plans.py commit` take several files, each still its own
   commit with its own message, with one scan over all of them before one push. The scan before the
   push stays.
5. **Let the procedure say what can go together**: after `boundary`, the calls `skills-state`,
   `turns`, `sweep` and the reading of the references don't depend on each other and can go out in
   one step.
6. **Less to read** is item 4 of the review plan (this session's rows in full, the rest as a count).
   It saves the agent's time, not the script's.

With 1 to 3 the sweep should come down to about its longest call, so 6 s, and less if `absorb` gets
faster. That is reckoned, not tried.

**How to know it worked**: the output of `sweep --json` is the same before and after on the same
session, apart from times and processes; a test counts how often the fake runner is asked the same
thing; and the sweep is timed again on both machines.

## Migrated to

The sweep takes 8 to 9 seconds where it took 25: it asks git once for each folder and has fewer
sections.

- **`absorb`'s 6 seconds, and one push for several plans** -
  `plans/2026-12-26-filing-a-plan-faster-and-never-uncommitted.md`.
- Not migrated: running the sections side by side. It was not needed for this, and two commands
  writing in one repo at once is a risk of its own. Nothing was measured on the Linux machine.
