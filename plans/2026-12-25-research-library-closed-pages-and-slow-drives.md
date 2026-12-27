---
status: landed
updated: 2026-12-28
---

# Research library closed pages and slow drives

## Context

Both halves of the job are built and committed on `worktree-library`, not yet merged.

- **A page robots.txt closes is skipped** (9e58272): exit 4, `--despite-robots WHAT-WAS-TRIED`. The
  user, 2026-12-25: "skip it unless you can't find another source after some effort. if the risk is
  getting blocked, ask me to decide."
- **A Windows drive that does not answer within 3 s is unknown** (f5abf0f). Seen for real the same
  day: `roots drives` reported one drive letter silent and listed the others.

## Decided

- **An API its site documents for programs is not a closed page** (the driving session, 2026-12-25,
  as cheap to undo): the list is `DOCUMENTED_APIS` in `skills/research-library/scripts/library.py`.
  `wiki` and `wiki-info` do not use it.

## What is left

- **No agent has been run against the new steps** in `skills/research-library/SKILL.md`. A scenario
  for `tests/behaviour/` would grade: a closed page leads to another source first, and the flag is
  not used before the user answers. It needs Linux and costs money.
- **A hung path on an already configured root still blocks**: `Root.online` (`is_dir`) and the
  `disk_usage` call in `_root_row` have no time limit, only the drive-letter questions do.
- **`screenshots` has no `--despite-robots`**: Steam's endpoints were open on 2026-12-25.
- **UESP's and wiki.gg's APIs stay closed**: robots.txt closes them and no documentation page was
  found that could be read. Add a line to `DOCUMENTED_APIS` when one is.
- **Only English Wikipedia is listed**; another language's articles save as served HTML.
- **Wikimedia asks for contact details in the User-Agent** and the tool sends none, by the user's
  privacy rule. A block from them would be the first sign.

- **`wiki` on a bare closed wiki names no dumps**: `wiki https://en.wikipedia.org/` says no
  MediaWiki API answered, because `confirm_wiki_api` swallows the refusal for a site URL. It did so
  before this work too (checked against c2c020e).

## Recommended direction

Add the behaviour scenario with the next paid run of that tier. Leave the hung root path until it is
seen.

## Migrated to

- Built in: 9e58272, f5abf0f, 0335a83.
- Still open: plans/2026-12-28-loose-ends-from-retired-plans.md, under research.
- Not migrated: the reasoning and rejected alternatives above, read back with `plans.py archive`.
