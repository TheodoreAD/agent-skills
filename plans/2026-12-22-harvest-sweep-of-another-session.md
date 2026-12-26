---
status: landed
updated: 2026-12-26
source_repo: personal/herdr-tsukimori
source_session: 19c93ef0-7326-4e2a-9826-d76a594a40f1.jsonl
source_moment: 2026-12-22T17:46:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# Harvest sweep of another session

## Context

`session-harvest`'s `harvest.py sweep --session <transcript>` takes any session's transcript, but
its process section always looks at the children of the Claude Code process that runs it.

## Evidence

2026-12-22, Windows. From one session I ran `sweep --session <path>` for six others, four of them
already closed. Each report listed 22 to 32 "this session's surviving children", all of them held by
the running session's own `claude.exe`, its language server and its background shells included.
Reading that as the closed session's leftovers would mean stopping somebody's work.

## Open questions

- Should the other sections be trusted for another session? They read git, CI and plans from the
  transcript, and were not checked.

## Recommended direction

When `--session` names a transcript other than the running one, leave out the process and socket
sections and say so in one line, or match processes by that session's own process id where it still
runs. A test with two sessions.

## Migrated to

The sweep has no process or socket rows any more.

- **What outlived a session, and whose it is** - `skills/session-harvest/scripts/leftovers.py`; why,
  in `skills/session-harvest/references/rationale.md`, "The review of 2026-12-26".
