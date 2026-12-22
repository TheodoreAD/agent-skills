# Splitting a module into several

Read when the pass moves code between files. The loop and the oracle rules in `SKILL.md` still
apply.

**What this rests on:** one split in a game repo, 2026-12-19. The source module with the most fix
commits went from 1278 to 914 lines in one commit per move, with 14 files importing it. Each commit
passed the related tests; the full suite had not run when it was written up. Splits of larger
modules were planned and not carried out. What comes only from those plans is marked **not tried**.

## Why split at all

A module that makes every change to it expensive to test is impeding the work. The user of that
project, 2026-12-22: "if testing is slow, we will keep getting worse and worse results, and spend
more tokens because more changes will take longer to come in and create larger problems. keeping
testing tight should always be the priority."

**A split does not by itself make a change select fewer tests.** A selector that follows a test's
imports only so far stops seeing code that moved behind the old module. A test that still imports
the old module is then no longer picked for a change to the moved code: that is lost coverage, not a
saving. So:

- In the commit that moves the code, declare the coupling that keeps those tests picked.
- Have the tests of a moved part import it from where it now lives.
- What the split can buy is a part that is testable on its own. In the split above, the code that
  decides when and what to save got unit tests needing no window.

An estimate that splitting one module would take a change from 40 integration files to about 10 was
**not tried**.

## Choosing what to split

Not by length alone. Count, per module:

- how many files import it, tests apart;
- how often it is fixed (commit subjects that say so: a rough count, and a low one);
- how fast it grows.

The module split first had the most fix commits and few importers. Take the reading twice: two
modules left alone on 2026-12-19 had grown from 2148 to 2722 lines and from 1954 to 2645 three days
later. Make the reading a committed command, so growth shows.

## Order of work

What was done, one commit each:

1. Tests for what is about to move, and the temporary oracle below.
2. `__slots__` on the class whose attributes are about to move.
3. Constants and small classes.
4. Free functions.
5. Methods that only needed a writer handed to them.
6. The state one concern kept, as a class of its own with unit tests. The old class kept short
   methods, so their callers did not change.
7. The temporary oracle removed.

With few importers, each moved in the same commit as the code.

**Not tried**, for a module with over a hundred importers: records and constants first, with the old
module importing the names back so importers do not change in that commit, and moving the importers
in a commit of their own; then families of methods as functions taking the object, keeping a
one-line method where tests call it. A name imported back is a re-export, which the selector above
cannot see through, so the second commit is not optional.

## The part that wires hands paths and writers in

A moved function takes the save function, the path or the writer as an argument, and the wiring
module passes its own, looked up at call time. Had the new module imported the writer itself, a test
patching the name in the old module would stop intercepting, silently, and write the real file.

- A patch belongs where the name is looked up. After a move, check every patch of the old module.
- **A test that asserts nothing happened passes when its patch misses** (`saved == {}`,
  `drawn == []`). Break the production code and see it fail.
- `__slots__` makes a test or tool still writing a moved attribute raise `AttributeError` instead of
  creating one nobody reads.

These were precautions taken. No silently passing test was seen in that split.

## A temporary second oracle for moves

A trace in place before the first move: scripted input, the clock held by the test, and per step a
line with the state, a digest of the output and what was written since the line before. It passed
unchanged after each of six moves. Intercept writes in the old and the new module, and run it in a
few separate processes first to see that it repeats.

**Delete it in the last commit of the split.** It digests the whole output, so it fails on every
intended change made in branches merging alongside.

## When not to split

Decided on 2026-12-19 for modules left alone, from reading them; none of it was tried the other way.

- Two classes that build each other: a module each adds an import cycle.
- Order that is the behaviour, such as the arms of input routing: moving it buys nothing. Pin it
  with a test.
- State that every reader needs: sub-objects would change all of them to shorten one `__init__`.
- A package that would need re-exports to keep its interface.
