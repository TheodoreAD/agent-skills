---
status: abandoned
updated: 2026-12-26
source_repo: a scratch repo under the temp directory, with no remote
source_session: f2dde047-c379-450d-8e92-775258bd3301.jsonl
source_moment: 2026-12-10T16:16:00Z
source_plan:
---

# Harvest filed misses quoted boundary call

## Context

`harvest.py filed` reports "no `boundary` call in this transcript" after step 0 ran, when the script
path was quoted. The boundary-run counter in `skills/session-harvest/scripts/harvest.py` applies
`QUOTED_SPAN_RE.sub(" ", command)` before `BOUNDARY_CALL_RE.search`, so quoting the path removes
`harvest.py` from the text being matched. A second harvest would then not be announced as one.

## Evidence

- Command run, through the PowerShell tool:
  `python "$HOME/.agents/skills/session-harvest/scripts/harvest.py" boundary`
- It printed `2026-12-10T18:15:58+02:00`.
- `filed --until` that instant, and later `filed` with no `--until`, both printed
  `# no`boundary`call in this transcript — step 0 has not run, or it has not flushed yet`.
- The cause is read from the source, not reproduced in a test.

## Also seen: `plans.py new --for` writes a path its own push scan refuses

Filing this plan, `new --for` filled `source_repo` with the absolute path of the working directory,
which holds the home path and computer name. `plans.py commit` then committed it, and the push scan
refused the push, so the commit had to be redacted and amended. This is `plan-conveyor`'s side:
`source_repo` should be written in a form the scan accepts.

## Open questions

- Do other matchers that strip quoted spans miss quoted script paths the same way?

## Recommended direction

Keep a quoted span that is the script path (ends in `harvest.py`) and strip the rest, with a test
for `python "<path>/harvest.py" boundary` and one for the quoted `rg` pattern the stripping was
added for.

## Migrated to

`filed` and `boundary` are gone from `harvest.py` since 2026-12-26, and the matcher with them.

- **An absolute `source_repo` from `new --for`** -
  `plans/2026-12-26-new-for-writes-an-absolute-source-repo.md`.
- Not migrated: the fix for the matcher, which has nothing left to fix.
