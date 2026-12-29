---
status: idea
updated: 2026-12-29
---

# Reopened session cost test failed once

## Context

`tests/unit/test_sessions.py::test_the_cost_of_a_reopened_session_holds_what_it_had_before` failed
once, on 2026-12-29 in WSL, in a whole-suite run on 4 workers at commit 2124ebf of a local branch
that does not touch `sessions.py` or its tests. It read `$16.00 in all` after the reopened session
had spent 4 more, where `$20.00` was expected. It then passed three times alone and once with its
file, and passed in the two whole-suite runs before it.

## Open questions

## Recommended direction

Probably the status file's time: the test sets it 60 seconds back to mean "the new process has
written nothing yet", and then writes it again. Read how `tree` decides that the new process has
written, and give the test times it controls.
