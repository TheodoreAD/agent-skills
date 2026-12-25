---
status: in-progress
updated: 2026-12-25
---

# Research library closed pages and slow drives

## Context

Both halves of the job are built and committed on `worktree-library`, not yet merged.

- **A page robots.txt closes is skipped** (9e58272): exit 4, `--despite-robots WHAT-WAS-TRIED`. The
  user, 2026-12-25: "skip it unless you can't find another source after some effort. if the risk is
  getting blocked, ask me to decide."
- **A Windows drive that does not answer within 3 s is unknown** (f5abf0f). Seen for real the same
  day: `roots drives` reported one drive letter silent and listed the others.

## Open questions

- **`api arxiv` now needs the flag** (user decides): `export.arxiv.org/robots.txt` closes
  `/api/query`, the API arXiv documents for programs. Kept under the rule as said. The other choice
  is to exempt the documented APIs `api` calls, listed in `API_SOURCES` of
  `skills/research-library/scripts/library.py`.

## What is left

- **No agent has been run against the new steps** in `skills/research-library/SKILL.md`. A scenario
  for `tests/behaviour/` would grade: a closed page leads to another source first, and the flag is
  not used before the user answers. It needs Linux and costs money.
- **A hung path on an already configured root still blocks**: `Root.online` (`is_dir`) and the
  `disk_usage` call in `_root_row` have no time limit, only the drive-letter questions do.
- **`screenshots` has no `--despite-robots`**: Steam's endpoints were open on 2026-12-25.

## Recommended direction

Get the arXiv answer, then add the behaviour scenario with the next paid run of that tier. Leave the
hung root path until it is seen.
