---
status: idea
updated: 2026-12-31
---

# Loose ends not tried live

## Context

The head office's list of finished and driverless sessions (`loose_end` in
`skills/parallel-agents-taudelta/scripts/sessions.py`, `840d142`) is tested with a faked Herdr and
was run once, read-only, over one machine's real records. No head office has acted on it yet, since
it reaches one only through the installed skill.

`library.py audio --play` (research-library) opens a clip in the machine's player through
`os.startfile`, `open` or `xdg-open`. Its tests replace the player, and no real one was opened: try
it the first time the user asks to hear something.

## Open questions

- Is four hours (`AGAIN_SECONDS`) the right time to say a thing again?
- Does a head office that keeps no `wait` run `job` or `room` often enough to see the list?
- Does the user's answer reach a closed session by the way each line names, above all `adopt` then
  `close` for a session with ignored files and no LEFT list?

## Recommended direction

After a few days of use, read the job records and the head office's transcript, then keep or change
the time, and retire this plan.
