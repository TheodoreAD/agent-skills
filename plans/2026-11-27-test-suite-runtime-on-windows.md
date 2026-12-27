---
status: landed
updated: 2026-12-28
---

# Test suite runtime on Windows

## Context

On 2026-11-25, a session handing work over from another repo reported this repo's test suite as slow
on the Windows machine. Nobody acted on it then. The measurements below were taken 2026-11-27 on
that machine. Each is from a single run, all of them local:

- `uv run inv quality.precommit` takes 7.5–8.5 minutes, nearly all of it pytest: 1477 passed and 17
  skipped, in 453–506 s.
- `tests/unit/test_plan_store.py` and `tests/unit/test_compartments.py` together take 392 s for 415
  tests, so about 0.95 s per test. The store tests create real git repositories and run `git` in
  subprocesses for each test.
- Every commit runs the gate, and the global rules ask for small single-concern commits, so this
  cost is paid several times in one task. One retirement here paid it four times in a row.

## Open questions

Measured 2026-11-29, on 20 logical cores, all local:

- **Where the time goes: git process start-up, spread evenly.** `--durations=40` shows no outlier.
  The slowest 40 tests are 2.7–5.9 s each, all plan-store and plan-sync tests driving `plans.py` end
  to end against real repositories, at 35–140 git subprocesses per test. One git call costs about 30
  ms from Python here, while git's own trace puts the work at 1.3 ms. So the cost is starting the
  process, not the work. PowerShell's own pipeline adds more on top, which made an early probe read
  151 ms.
- **Fixtures:** repository-building was not the lever. Most calls come from `plans.py` itself.
- **A memo of read-only git answers inside `plans.py` was built and reverted.** It cut 15–25% of
  calls per real invocation (`doctor` 38 → 29, `list` 20 → 16) and 8% of suite time, too little for
  a cache that could serve a stale answer.
- **Parallelism is the lever:** `uv run --with pytest-xdist pytest -n auto` passes all 1571 tests in
  94 s, against 390–530 s serially. About 5×, and every test passes in parallel.

The CI-versus-Linux comparison is not needed to choose the fix, so it was not made.

Enabling xdist is repo-tasks' decision, because the gate's pytest invocation and the canonical
`pytest.ini` both come from there, and `configs.pull` overwrites the local copy. Filed for
repo-tasks 2026-11-29 as `2026-11-29-pytest-xdist-for-a-consumer-with-a-slow-gate.md`, which is also
the consumer evidence its `contributing/test-tiers.md` said it was waiting for.

## Recommended direction

Profile first (`--durations`, then one slow test under a profiler). The likely options, cheapest
first:

- build one git repository template per session and copy it per test, rather than `git init` and
  commit each time;
- `pytest-xdist` for the gate run;
- a Defender exclusion for the pytest temp root on this machine. That is machine configuration, so
  it belongs in win-configs rather than here.

Keep the default suite complete. Moving tests into a slower marked tier would hide exactly the store
behaviour the gate exists to check.

## Migrated to

- Built in: f5e42cf (pytest-xdist in the dev group).
- Still open: nothing.
- Not migrated: the reasoning and rejected alternatives above, read back with `plans.py archive`.
