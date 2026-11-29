---
status: landed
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

Dropping the gate or raising it was answered by the user's own words in the evidence: "don't be
afraid to clone larger things, since the research library excludes large assets. try it and report."
Done 2026-11-29: the gate applies to `--all-files` only, and a text-only `add` never asks the host
and prints its on-disk size afterwards. A raised line would still have stopped Cataclysm-DDA at 12
GB reported, which is the case that prompted this.

## Recommended direction

- Gate only `--all-files` clones by default; for text-only, clone and report the on-disk size
  afterwards in `add`'s output, so a surprise is seen rather than prevented.
- Update the SKILL.md paragraph "`add` asks before cloning something the host calls large" and the
  batch advice, with this measurement beside the existing 0.23x-1.32x one (which was for full
  checkouts).

## Migrated to

- **The rule and its measurement**: SKILL.md's paragraph "A text-only clone is never stopped on
  size", and the comment above the gate in `cmd_add` in `scripts/library.py`.
- **The rejected alternative** (raising the line): the `Rejected:` trailer of commit `57d39e8`.
- **The verification**: the two tests in `tests/unit/test_library.py` named below.

## Verification

- `test_a_text_only_clone_is_not_gated_and_reports_its_real_size`: a 12,256 MB-reported repo,
  text-only, makes no `gh api` call, exits 0 and prints `(3.0 MB on disk, text-only)`.
- `test_add_asks_before_cloning_every_file_of_a_repo_the_host_calls_large`: `--all-files` still
  exits 3.
- A real `library.py add https://github.com/pallets/markupsafe` into a throwaway store printed
  `added … (0.5 MB on disk, text-only)`.
