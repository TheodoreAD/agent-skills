---
status: landed
updated: 2027-01-01
---

# Crowley loses a worktree's questions when the main checkout is behind

## Context

Seen 2026-12-31: decisions 17 to 21 were written, committed and pushed from a linked worktree, and
Crowley showed them. The worktree was then removed. The main checkout was 47 commits behind
`origin/main`, so no checkout held the five records and they left the page without a word. A
`git merge --ff-only origin/main` in the main checkout brought them back.

The cause is in `skills/plan-conveyor/scripts/desk_questions.py`: `gather()` reads the main
checkout's records, and for a number claimed in `refs/decisions/` that it lacks, the other
worktrees'. A record that is only in a commit is read by neither, and nothing says that a claimed
number was found nowhere. Where every session works in a worktree, nobody pulls the main checkout.

## Open questions

- [DECISION: Way 2, reading from the default branch's ref, chosen by the session that built it; way
  3 was ruled out (decided 2027-01-01)]
  - The question as it stood: which of the ways below, the first being advised?

## Recommended direction

1. **Say it** (small): for each claimed number that no checkout has but the default branch's
   remote-tracking ref does (`git ls-tree`), `check`, `subjects`, `open` and `wait` print that the
   main checkout is behind, and the page shows the subject with that line. Nothing is changed on
   disk. A test: a record pushed from a worktree that is then removed.
2. **Read it from the ref** (larger): `gather()` takes the record from `git show`. A record then has
   no file, which `take`, the evidence pages, pictures and `_as_taken_elsewhere` all rely on.
3. **Pull the main checkout** when the merging session ends a batch: a rule in
   `parallel-agents-taudelta`, no code. It moves a tree that other sessions may be using, and only
   helps where the rule is followed. The desk itself should never do it.

Not built on 2026-12-31: way 1 alone still needs the page to say it, since a session's output is not
seen by the person, and that is more than a small change.

## Migrated to

- `skills/plan-conveyor/references/decisions.md`: where the page reads records from, and the limits.
- `skills/plan-conveyor/scripts/desk_questions.py` (`_on_the_default_branch`) and its tests.
- `plans/2026-12-30-crowley-words-left-open.md`: notes, reading pieces and pictures not read that
  way.
- Not migrated: way 3, a rule to pull the main checkout, which was ruled out and is in the commit's
  body.
