---
status: in-progress
updated: 2026-12-28
---

# The orchestration measures itself

## Context

The user, 2026-12-28: "make sure you keep working on the latest things we do in the tooling,
measure, self analyse, self improve". A loop that shows whether the head office and the drivers
work, and makes them better: measure from what exists, name the costliest faults, change what causes
them, measure again.

First run over 27 and 28 December, on one Windows PC. Numbers and shapes only: this repo is public.

## Progress

- [x] A script that measures any span of days: `skills/parallel-agents-taudelta/scripts/measure.py`
- [x] The numbers of 27 to 28 December, below
- [x] The faults, checked against the numbers
- [x] Three acted on: the pace, the home path, and the slow test slots (filed for repo-tasks)
- [x] The gate green on top of main, pushed
- [ ] The second run, after a day with the pace in use and the test priority settled: compare. Run
      `measure.py --since 2026-12-28T06:00 --requests <the requests file>`, and beside it the two
      probes the script does not cover, attached to the store's plan on what this setup uses and
      costs: `cost-beyond-context-size.py` and `test-minutes-by-repo.py`. The pace is in use only
      once `by-pace = true` stands in the machine's config, which is the user's to allow.
- [ ] Close-out: retire this plan into `references/rationale.md` once that is done

## The numbers, 2026-12-27 00:00 to 2026-12-28 01:30

91 sessions, $695 at list price, 77 compactions. By hand beside the script: the head office's record
of the usage limits for the pace, and pytest's summaries for the tests.

- **Who spent it**: sessions started by another 71%, those that drive others 23%, the user's own 6%.
  One driver on Opus alone was a fifth of everything.
- **What it is made of**: 62% is contexts read again, 27% written to the cache, 11% answers.
- **Queued for a test slot**: at least 4 hours over 47 sessions, nearly all of it behind a full
  gate.
- **The pace**: 4% of the week in the hour from 19:00, with 2.1% allowed. Then 1 to 2% an hour for
  six hours, with 1.9 to 2.6% allowed.
- **Agents on the machine**: above the limit of 8 in 33 of 70 looks, at most 21. The user had lifted
  the limit that evening, so this is no breach, but nothing took the limit's place.

**The eight requests on record**, in hours until delivered or until now. "Nobody" is time in which
no session of the job worked, queued or waited for the user.

| **Request**                       | **Took**  | **Working** | **Queued** | **The user** | **Nobody** | **Cost**  |
| --------------------------------- | --------- | ----------- | ---------- | ------------ | ---------- | --------- |
| **One inbox on the desk**         | open, 9.0 | 2.4         | 0          | 1.4          | 5.3        | $29       |
| **What needs the user, proposal** | 2.5       | 0.1         | 0          | 0            | 2.4        | $2        |
| **Tooling first, 6 jobs**         | open, 6.8 | 1.0         | 0.5        | 0            | 5.3        | $20       |
| **Power measured**                | 0.7       | 0.4         | 0.05       | 0            | 0.3        | $2        |
| **Harvest and the limit**         | 0.7       | 0.4         | 0          | 0            | 0.2        | $6        |
| **Systems and tooling first**     | open, 2.7 | 1.0         | 0          | 0.5          | 1.2        | $23       |
| **Trial of a package manager**    | open, 0.5 | 0.4         | 0          | 0            | 0          | not known |
| **This review**                   | open      |             |            |              |            |           |

"Nobody" was mostly waiting for another session (some 8.8 h) and for tests in the background (some
5.2 h). None was done again by a verdict. **The first row is worse than it was**: the inbox was live
at 22:40, after about 6 hours, and its session never sent a report that ends in LEFT, which is what
the script takes for a delivery. A `done` time in the requests file settles that.

## The faults

1. **The pace overshot, then undershot.** No script knew it. Changed: `room` says it, and `by-pace`
   in the config makes `start`, `room` and `wait` go by it.
2. **Test slots held by waiting.** A full gate of this repo takes some 15 minutes on two workers and
   uses the processor for a small part of that. A process start below normal priority took 20 to 40
   times as long as at normal, measured in turns, and this suite starts git thousands of times. It
   was 766 of 794 test minutes seen. Filed for repo-tasks, whose ledger sets the priority.
   [UNVERIFIED: that the whole suite gets faster by as much.]
3. **A home path kept the plans store off its remote, twice in a day**, over an hour the second
   time. That time `plans.py new --for` had written the path itself, run from the store, and
   `commit` took it, for the push to refuse. Changed: neither does. What wrote the first is not
   known; `commit` refuses it whoever wrote it.

**Checked, and not changed**

- **A refused skill update, said once and not asked**: true. Merged about 16:00, installed 00:46.
  What it cost: one line on record for some 40 closed jobs, which `review` can fill in. The rule to
  ask exists, so a second wording would not help.
- **Messages that changed nothing**: small, under 2% of the cost.
- **Over-limit agents**: goes with the pace.
- **Large contexts**: 11% of the cost lies beyond 300,000 tokens. The plan on compaction limits in
  the store has the experiment.
- [UNVERIFIED: desk cards with too little context. Not measured; another session is rebuilding the
  desk.]
