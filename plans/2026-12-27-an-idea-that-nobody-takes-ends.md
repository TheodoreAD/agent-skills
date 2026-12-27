---
status: planned
updated: 2026-12-27
---

# An idea that nobody takes ends

## Context

Counted on 2026-12-27 with `plans.py list --scope family --json`: 612 open plans in 20 places, 377
of them ideas. **147 ideas were not touched for 60 days.** In 30 days five repos added 740 plan
files and retired 317.

What it costs is not space. The user decided on 2026-11-29 that a certain sync is to be off on every
machine. One repo did it the same week. For the other machine it was filed as an `idea`, and lay
there for four weeks among the others, while every session paid for it.

Two causes, both in `skills/plan-conveyor/`:

- **Rule 7 of `SKILL.md`**: "Anything turned up incidentally gets a plan". It makes a file of every
  passing thought.
- **A decision that only has to be carried out looks like any idea.** Its status says `idea` though
  nothing in it is open.

## Recommended direction

One session, in this order. Each step is a commit.

1. **A decided thing is never filed as an `idea`.** `new --for` with the user's words in it asks for
   `--status planned`, and `list` shows plans filed for this repo that are `planned` and older than
   a week first, in one line.
2. **Rule 7 gets smaller.** A finding in passing goes as one line into the plan that owns the
   subject. It gets a file of its own only when somebody could start on it tomorrow. Otherwise it is
   said in the report and not kept.
3. **`plans.py list --quiet-for 60d`** prints the ideas nobody touched for so long, by title, a line
   each. It reads only.
4. **After decision 14** (`docs/decisions/14.md`), if the answer is A: the titles go before the user
   once, as one question for each repo, and what they don't name is retired as `abandoned` in one
   commit for each repo, with the list in its message. `plans.py archive` gets any of them back.

Steps 1 to 3 wait for nobody. Step 4 waits for the answer.

**Undo**: the rule and the flag are one commit each; a retired idea comes back with `archive`.

**Done when** the count of ideas untouched for 60 days is below 20, and a month later more plans
have ended than begun.

## Not known

- [UNVERIFIED: that the count of old ideas includes few that somebody still wants. The titles were
  not read.]
