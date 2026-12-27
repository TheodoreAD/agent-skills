---
status: landed
updated: 2026-12-28
---

# Many cheap agents, few expensive ones, and a limit that every driver shares

## Context

The user, 2026-12-23: "we should modify the global rule to allow as many haiku (or luna or other
dirt cheap models) agents as necessary, to encourage an orchestrating agent to use more of them if
it can. [...] push back if yhou think this is a bad idea or doesn't fit our orchestration
principles. we should have a similar system with the testing to allow a maximum number of expensive
agents per orchestrator, and one globally."

It changes `skills/parallel-agents-taudelta/`: the rule in `SKILL.md`, its reasons in
`references/rationale.md`, and a command in `scripts/sessions.py` that counts what runs.

## Design

- **Cheap agents have a condition, not a number**: the cheapest model, only reading, jobs that don't
  depend on each other, answers that are easy to check, and output to files that one agent or a
  script puts together.
- **Expensive** is every model above the cheapest, and any agent that edits or runs tests.
- **Two limits**: four for each driver, eight on the machine, in the `[limits]` table of
  `~/.config/parallel-agents-taudelta/config.toml`. A table on subscriptions will join that file
  later, from another piece of work.
- **The count is measured.** Claude Code writes `"finished": true` into a subagent's
  `agent-*.meta.json` when it ends, so a subagent runs while that is missing and the process of its
  session is the one it was started in.
- **A command, not a hook**, and advisory: two drivers that ask in the same second may both go
  ahead.

## Progress

- 2026-12-23: read the skill, the script and the test ledger. Measured on the author's machine: 678
  of 701 subagents carry the finish mark. Of the 23 without it, 14 belonged to sessions that had
  ended, 5 were older than their session's process and 4 were at work. Silence says nothing: agents
  that went on afterwards had been silent for up to 53 minutes in one tool call, and four for hours.

- 2026-12-23: `sessions.py room`, the rule and its reasons are on main, and the global rule in
  power-user-linux-setup is deployed. Tried on a machine with ten subagents of another session at
  work, and with one agent that finished, was woken and was stopped. The first numbers on Haiku as a
  reviewer are in the rationale.
- 2026-12-23: the other session confirmed the first count, and a second one fitted what it said was
  running. An agent that had ended seconds before was not in it. `start` copes with a driver called
  "Main", which nobody can message first.

## Open questions

- Would Haiku with a role each hold up on more than two documents and one run? The rule on narrow
  questions rests on that test.
- Is eight the right number for the machine, and is a first batch of eight cheap agents? Both are
  guesses. `room` exiting 1 often, or rate-limit errors in a batch, would say otherwise.
- (closed here: UNVERIFIED: `room` with real agents on Linux and macOS. CI runs its tests on Linux and Windows,
  but the count was compared with real agents on Windows only.]
- The same config file is to get a table of the user's subscriptions, from another piece of work.

## Migrated to

- Built in: 4d2d5fe (`sessions.py room`), d62a80f, d6e2f12.
- Still open: plans/2026-12-28-loose-ends-from-retired-plans.md, under orchestration.
- Not migrated: the reasoning and rejected alternatives above, read back with `plans.py archive`.
