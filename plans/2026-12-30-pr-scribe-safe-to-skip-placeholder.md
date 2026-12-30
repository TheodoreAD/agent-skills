---
status: landed
updated: 2026-12-30
source_repo: # a private repo
source_session: 92e17aca-e77e-485c-b42e-029a49d0d9ea.jsonl
source_moment: 2026-12-30T07:11:00Z
source_plan:
---

# pr-scribe: the "Safe to skip" placeholder invites a line that `check` refuses

## Context

`describe` writes under `Safe to skip:` the placeholder
`- <TODO: what a reviewer can skip, with the
command that regenerates it, or`nothing to skip`>`. An
author who replaces the whole line with `nothing to skip`, without the dash, gets a refusal from
`check`. It cost one extra round.

## Evidence

- `check` said: "error: review guide: `Safe to skip:` needs a bullet (write `- nothing to skip` when
  there is nothing)".
- Before that, the plain sentence "- The plans and docs." was refused: "a skip item must name the
  command that regenerates it in backticks, or be `nothing to skip`".

## Recommended direction

Either the placeholder says `- nothing to skip` with its dash, or `check` accepts the bare words.
