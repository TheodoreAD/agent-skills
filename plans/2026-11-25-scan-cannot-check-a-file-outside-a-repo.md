---
status: in-progress
updated: 2026-11-29
source_repo: github.com-personal/hekate
source_session: 5f84bc91-7291-42b4-9474-846d42d45b23.jsonl
source_moment: 2026-11-08T16:40:00Z
source_plan:
---

# Evidence for 2026-09-29-scan-has-no-outgoing-mode-for-a-repo-push.md: a file outside every repo

Belongs with `2026-09-29-scan-has-no-outgoing-mode-for-a-repo-push.md` in agent-skills' `plans/`,
which records `--list-terms` as the only way to scope a scan. A second shape of the same gap.

## Context

A hekate session needed to check one file before committing it into the shareable plans store: a
verbatim transcript the user had pasted, extracted into the session's scratchpad. plan-conveyor says
never to hand-roll the pattern. But `scan --mode tree --path <scratchpad>` exits 1 with
`is not inside a git repository`, so there was no supported way to scan a file before it entered a
repository.

The session fell back to `rg -F -f <(plans.py scan --list-terms)`, which went wrong silently. The
`--list-terms` output ends with a blank line and a summary line on stdout. A blank pattern matches
every line, so the first check reported the whole file as hits. Only the size of the output gave it
away. Filtering the blank and summary lines gave a clean result.

## Evidence

- The cited session around `source_moment`: the `not inside a git repository` refusal, the
  everything-matches check, and the corrected one.

## Recommended direction

- `scan --path` accepting a file or directory outside any repo, scanning it as a plain tree.
- `--list-terms` printing only terms on stdout, with the summary on stderr, so its output is safe as
  a pattern file.

## Done 2026-11-29

- **Scanning outside a repository:** `scan --path` accepts a file or a directory outside every
  repository and reads it as a plain tree (`plain_targets`). `--mode staged` or `--mode history`
  there refuses with "has no staged to scan", since only git has those.
- **Clean `--list-terms` output:** only the terms go to stdout, and the count goes to stderr.
- **Docs:** plan-conveyor's SKILL.md describes both.

Verified by `test_scan_reads_a_file_outside_every_repository` (file, directory and the staged
refusal) and `test_list_terms_prints_only_terms_on_stdout`. The original repro in the hekate session
is not rerun, since that repo is on the Linux machine. The fix itself is not specific to that repo.

Verified 2026-11-29 on Linux, end to end, in a disposable WSL machine (local evidence).
`scan --path` on a file outside every repository found the one private term in a dirty file and
exited 1, and found none in a clean one, exiting 0. The hekate transcript itself was not rescanned.
The fix does not depend on the file's contents, so the result carries.
