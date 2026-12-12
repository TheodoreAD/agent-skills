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
name them, and a few smoke tests. When a shared file changes (a config, a loader, a `conftest.py`)
it falls back to the whole fast tier, because anything may depend on it. Everything else runs only
what is related.

Measured on the game repo: a docs-only diff selected 3% of the fast tests, a dialogue file 8%, a
rule module 26%, the flight module 40%. A real one-line change ran its branch gate in 79 seconds
over 92 test files, where the whole suite took 12 minutes 23 seconds on two workers. A merge of a
branch ran about 200 of 340 fast test files in about 5 minutes, against 10 for the whole suite.

The same trap in a small repo: a plain `pytest` of the whole serial suite (34 files, a `git` process
spawned per test) ran over six minutes at 5% CPU to check a two-markdown-file change whose four
covering test files take one second. Running the whole suite for a small change is the default
mistake, and it hides behind "to be safe".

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

- **The budget comes from the OS:** a ceiling (here 80%) of logical cores, or of physical memory at
  a measured cost per worker (here 1 GiB), whichever is fewer.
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
