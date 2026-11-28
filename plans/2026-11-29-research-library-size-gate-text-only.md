---
status: idea
updated: 2026-11-29
source_repo: personal/ataraxia
source_session: f32afb1a-06c9-488f-a21c-c02b197c57b6.jsonl
source_moment: 2026-11-29
source_plan:
---

# research-library: the size gate stops text-only clones it shouldn't

## Context

`library.py add` exits 3 when GitHub reports a repo above 250 MB, and the skill tells agents to
bring that back to the user rather than pass `--yes`. But `add` clones text-only by default, and
GitHub's figure counts the whole history and every binary, so it says almost nothing about what a
text-only depth-1 clone costs.

## Evidence

- 2026-11-29, `CleverRaven/Cataclysm-DDA`: GitHub reported 12,256 MB; a subagent following the skill
  skipped it. Cloned afterwards with `--yes`: 143 MB on disk (118 MB working tree, 25 MB `.git`,
  9,111 files), about 1.2% of the reported figure.
- The user, after hearing it was skipped: "don't be afraid to clone larger things, since the
  research library excludes large assets. try it and report."

## Open questions

[NEEDS CLARIFICATION: drop the gate for text-only clones entirely, or raise it a lot (say to 20 GB
reported), keeping it for `--all-files` where the reported size is closer to the cost?]

## Recommended direction

- Gate only `--all-files` clones by default; for text-only, clone and report the on-disk size
  afterwards in `add`'s output, so a surprise is seen rather than prevented.
- Update the SKILL.md paragraph "`add` asks before cloning something the host calls large" and the
  batch advice, with this measurement beside the existing 0.23x-1.32x one (which was for full
  checkouts).
