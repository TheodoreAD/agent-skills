---
status: idea
updated: 2027-01-02
repo: github.com/TheodoreAD/agent-skills
source_repo: ~/plans
source_session: 5f51a623-1d91-46b7-a6a5-44caa2621db9.jsonl
source_moment: 2026-12-31T12:01:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# Full gate holds test places while idle

## Context

Seen 2026-12-31 14:01 on the Windows PC by the game's sessions: three worktrees each inside `pytest`
of the full gate for 15 to 50 minutes, with 295, 284 and 201 s of processor time (0.1 to 0.4 s a
second), machine load about 0 %, each starting `git` over and over; two ran `-n 0`. Together they
held 3 to 4 of the test queue's 5 places, so another repo's session waited. Not stuck: they wait on
starting programs one after another.

One full run measured 2026-12-31, `-n 0`: 3780 passed, 131 skipped, 51 min 41 s, machine load 8 %.

## Measured 2027-01-02

Windows, 20 cores, a budget of 5 workers, with other sessions' runs beside it. Programs were counted
by a pytest plugin wrapping `subprocess.Popen`; the times are the programs' own, and do not include
what the test's process did. The plugin is
[`proccount.py`](2026-12-31-full-gate-holds-test-places-while-idle/proccount.py): put its folder on
`PYTHONPATH` and pass `-p proccount`.

- **Starting git is slow as such**: 50 to 70 ms for `git rev-parse`. Scoop's `bin\git.exe` is a shim
  that starts `ucrt64\libexec\git-core\git.exe`, which called directly saves about 15 ms of it.
- **A run on one worker is not idle, it is serial.** The whole suite on one worker was at 32 % after
  30 minutes. The processor time of `pytest` itself (208 s) leaves out its children, and one core of
  20 reads as no load.

| file                     | tests | programs | in those programs | the run     |
| ------------------------ | ----- | -------- | ----------------- | ----------- |
| **`test_desk.py`**       | 372   | 20,423   | 1,277 s           | 22 min 26 s |
| **`test_plan_store.py`** | 522   | 8,533    | 562 s             | 9 min 47 s  |
| **`test_sessions.py`**   | 352   | 2,436    | 204 s             | 4 min 36 s  |
| **`test_plan_check.py`** | 31    | 96       | 8 s               | 8 s         |

## Done

`test_plan_store.py` copies one empty repository instead of starting git four times for each: 5,061
programs, 6 min 22 s.

## Left

- [DEFERRED: Crowley's own code starts git for nearly all of `test_desk.py`'s time: 10,607
  `rev-parse`, 4,916 `rev-list`, 2,875 `worktree` and 1,043 `for-each-ref`, the slowest test 36 s.
  Asking once per request would make the page faster too. Not looked into: which calls ask for the
  same thing. It belongs to whoever works on Crowley.]
- [UNVERIFIED: whether antivirus makes the start of a program slow here. Nothing on the machine was
  changed to try.]
- A run granted one worker keeps one for its whole time: filed for repo-tasks, whose ledger grants
  them.
