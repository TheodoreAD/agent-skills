---
status: idea
updated: 2026-12-27
---

# Herdr lessons not yet proven

## Context

herdr-remote's join-script and both skills' new facts went out on 2026-12-27 with parts not proven.
Also seen while gating it: one full run failed three tests (`test_sessions`, `test_pr_scribe`,
`test_script_floor`) and errored in a setup, with other sessions' runs beside it; the same files
passed when run again. A second full run passed.

## Open questions

[UNVERIFIED: skills/herdr-remote/scripts/join-windows.ps1 as printed has been parsed, not run on a
second PC. An earlier form of it ran once; replacing its own settings and key line on a second run
is new.] [UNVERIFIED: whether a Windows controller's key with a passphrase works through Windows'
ssh-agent for Herdr's background connection.] [UNVERIFIED: the drawing, cost and keyboard facts
added to herdr-mods-taudelta on 2026-12-27 are the reporting session's, not seen again.]
[UNVERIFIED: herdr-remote's two new troubleshooting entries (error 448, git fetch over SSH) are the
reporting session's, not reproduced.]

## Recommended direction

Settle each at the next time the thing is in hand: the next PC that joins, the next mod that draws.
Watch for the three tests failing again under load.
