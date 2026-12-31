---
status: landed
updated: 2026-12-22
---

# plan-conveyor: a git call that times out reads as "not inside a git repository"

## Context

`git()` in `skills/plan-conveyor/scripts/plans.py` gives a command 15 seconds and returns None when
it fails or runs out of time. The routing takes None as "not inside a git repository" and answers
`needs-decision`, so on a starved machine the user is asked where plans go for a repository that is
already configured.

Two tests failed that way in one gate run on 2026-12-22, on a machine with other test suites
running: `test_a_real_conflict_aborts_the_merge_and_changes_nothing` and
`test_in_progress_is_not_gated_on_open_questions`. Both had made their repository a moment before,
and both files passed when run again on their own.

## Open questions

- [UNVERIFIED: that the timeout was the cause. It fits both failures, but nothing records which git
  call returned None or why.]

## Recommended direction

Let the call that asks for the repository's root tell a timeout from a refusal (`run_git` in the
same file already does), and stop with "git gave no answer in 15 s" instead of a routing question. A
test can make the call time out.

## Migrated to

- `repo_root_of` in `skills/plan-conveyor/scripts/plans.py`. Struck: proving that the timeout caused
  the 2026-12-22 failures, which nothing recorded.
