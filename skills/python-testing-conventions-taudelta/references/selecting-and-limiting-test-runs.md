# Selecting and limiting test runs

Read when a suite has grown slow, when several agents or sessions test on one machine, or before
running "the whole suite" to check a small change. The defaults are from one large game repo
(thousands of tests, many parallel agents, 2026-12) and each carries what it measured.

## Contents

- [Run what the diff reaches, the whole suite once](#run-what-the-diff-reaches-the-whole-suite-once)
- [Keep a list of the heavy files](#keep-a-list-of-the-heavy-files)
- [Share the machine through a ledger](#share-the-machine-through-a-ledger)
- [What the selection cannot see](#what-the-selection-cannot-see)
- [Smaller habits that paid](#smaller-habits-that-paid)

## Run what the diff reaches, the whole suite once

**Selection picks tests from the change, and one full gate runs before a push.** The selector reads
the changed files and picks: the tests that import them (through the import graph), the tests that
name them, and a few smoke tests.

**A changed shared file** (the config, a loader, a `conftest.py`) can be answered two ways:

- **Run the whole fast tier**, because anything may depend on it. The safe default, and right where
  such files change rarely, one session tests at a time, or the full run before a push is not
  certain to happen.
- **Leave it to the full run before a push, and say so in the output.** Right where that run is a
  fixed step, several agents share the machine and the file changes often (a config that every new
  setting edits). The cost: a break from it is found later and takes longer to trace.

The game repo used the first until 2026-12-22 and then the second.

[`repo-tasks`](https://github.com/TheodoreAD/repo-tasks) has a selector and a ledger of this kind to
use instead of writing one; its `contributing/related-tests.md` says what they do.

Measured on the game repo: a docs-only diff selected 3% of the fast tests, a dialogue file 8%, a
rule module 26%, the flight module 40%. A real one-line change ran its branch gate in 79 seconds
over 92 test files, where the whole suite took 12 minutes 23 seconds on two workers. A merge of a
branch ran about 200 of 340 fast test files in about 5 minutes, against 10 for the whole suite.

The same trap in a small repo: a plain `pytest` of the whole serial suite (34 files, a `git` process
spawned per test) ran over six minutes at 5% CPU to check a two-markdown-file change whose four
covering test files take one second. Running the whole suite for a small change is the default
mistake, and it hides behind "to be safe".

### The three sizes of run

- **A branch** runs the changed tests, the tests named for a changed file, the declared couplings
  and the smoke tests, follows only a unit test's direct import (and not for a module that very many
  import), and runs no heavy file.
- **A merge** runs every related test once, the heavy ones of its own area included. A red merge is
  answered by the failed test run alone and then its fix, not by the tier again.
- **A push** runs everything once. A full run between these repeats what the next step runs.

The narrowing came from a failure. On 2026-12-22 four agents on one machine each ran nearly the
whole suite believing they ran only the related tests: one 18-file change picked 163 of about 600
test files, 22 after narrowing; two others went from 390 to 49 and from 437 to 61. Part of the cause
was two agents started from a third's unmerged branch, whose files counted as their own.

**The cost, stated:** a break that only a skipped heavy file shows is caught at the final gate, not
at the change. Accept it; the gate is cheaper than running everything every time.

## Keep a list of the heavy files

A list file (`tests/heavy.toml`) names the slow test files. Selection skips them unless asked
(`--all-heavy`), and the full gate runs them. Twenty files were 87% of the integration time in the
game repo, and the five worst ran 87 to 300 seconds each. Find them with `--durations`, not by
guessing, and put each in the list with a one-line reason.

## Share the machine through a ledger

When several agents or sessions test at once, a fixed worker count either idles the machine or
starves it. Nothing in the run should hard-code slots or workers.

- **The budget comes from the OS:** a ceiling of logical cores, or of physical memory at a measured
  cost per worker (here 1 GiB), whichever is fewer. The core ceiling was 80% until 2026-12-22, when
  four agents testing at once kept the machine stalling, and 40% from then.
- **A ledger of grants:** each run writes the workers it was granted into a file in a shared folder;
  the next run reads what is left and takes up to half the budget, and waits when too little
  remains. A lone run takes the maximum.
- **`-n` and `--workers` are wishes**, not demands: the grant decides, and the test config reads it
  before it starts workers.
- **A run that is not through the ledger is not counted.** Route every heavy command (the gate, the
  merge tool, direct `pytest`) through the one entry point, or the budget is a fiction.
- **Reap orphans:** a killed run leaves idle worker processes whose parent is gone. Seventeen of
  them sat for over ten hours holding 351 MB. Stop only what you started, and make the ledger able
  to notice a dead holder.

## Make slow tests small, so the workers can share them

**Wall time on N workers is the larger of the total divided by N and the longest single unit of
work.** A test that loops over thirty cases in one function is one unit of its whole length, and no
dispatch mode can split it: the game repo's slowest file ran about 300 seconds as a handful of tests
while the other workers idled at 95% of the run. The cure is to make the units small.

- **Parametrize the loop.** One case per stage, screen, sound, file or seed, each with a readable
  `id`, so xdist deals the cases out and `-k <id>` runs one. A case should take seconds, not
  minutes; split anything over about ten.
- **Put the expensive setup in a fixture**, and decide its scope on purpose. A `session` or `module`
  fixture is built once **per worker**, so on N workers it is paid N times: cheap to share by scope,
  costly to recompute on a worker that gets one test. Measure before widening a scope, and prefer a
  small per-test fixture over a shared mutable one, which is also what makes a test safe to run in
  any order on any worker.
- **Dispatch with `--dist worksteal`**, never `loadfile` for a repo with one very large file (an
  idle worker takes queued tests from a busy one: 307 s with `loadfile`, 81 s with `worksteal` on
  the same 2,227 tests). It helps only once the units are small; it cannot split a long test.
- **Start the longest first, but only with `--dist worksteal`.** xdist deals tests out in collection
  order, so a collection hook that sorts the known-slow files (the heavy list, with their recorded
  durations) to the front starts the long ones at minute zero and not as the tail. Sort by a key
  that depends only on the file names, since every worker collects on its own and must come to the
  same order. **Measured on the game repo's integration tier (5,124 tests, 8 workers, one run each,
  idle machine): `load` in collection order 362 s; `worksteal` alone 305 s; longest-first with
  `load` 561 s; longest-first with `worksteal` 260 s.** The 561 s is why the two travel together:
  under `load` each worker gets one contiguous chunk up front, so sorting the slow files first piles
  a file's consecutive long cases onto one or two workers and nothing takes them back, which is
  worse than no sorting at all. Put `--dist worksteal` in `addopts` (it is read only with `-n`) so
  the unsafe pair cannot be reached by accident, and keep the recorded durations current, since they
  drive the order.
- **A unit must not share state with another**: no ordering assumption, no writing next to the
  source, every path from `tmp_path`. That is what lets any worker run any case.

## What the selection cannot see

Couplings through data files or strings, a registry that something loads by name, a golden image
that changes because a colour table changed. Two answers: declare the coupling (a small map of path
prefixes that count as reaching a test), and let the full gate be the net. A selection that silently
misses is worse than one that over-selects, so when in doubt add the prefix.

A merge's own report can undercount: one reported 8 failures and its log held 22. Read the failure
list from the log.

## Smaller habits that paid

- **Unit tests build their own inputs; integration tests use real content.** A unit conftest that
  refuses to read the content directory enforces it, and the selection stays honest because a unit
  test cannot depend on a data file.
- **A layering test with a shrinking allowlist.** A test that fails on a forbidden import, with the
  existing violations listed and only allowed to shrink, stops hubs growing. A guard test that a
  layer never imports the settings object keeps rules from reading a config mid-run.
- **A strict `xfail` for a known collision** (`xfail(strict=True, reason=...)`) keeps it visible and
  fails by itself when the fix lands, so the mark must come off. A bare skip is forgotten.
- **Goldens: one command regenerates, after reading the diff.** Read the old, new and difference
  images before accepting; a binary golden that conflicts in a merge is taken from main and
  regenerated, never merged by hand.
- **A generated page is regenerated by its task and committed alone**, so its commit says nothing
  but "regenerated".
- **Do not hand-roll a slow check as a test.** A property that needs minutes belongs in the heavy
  list, and a probe that spawns a process per case belongs in one process.
