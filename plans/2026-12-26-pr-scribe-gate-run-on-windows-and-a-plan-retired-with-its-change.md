---
status: landed
updated: 2026-12-26
source_repo: personal/power-user-linux-setup
source_session: 6064be50-647e-4d6d-b16f-55427ad069dc.jsonl
source_moment: 2026-12-25T22:15:00Z
source_plan: # reports a fact
---

# pr-scribe: `gate run` on Windows, and a plan retired with its change

Three small faults met while opening pull request 7 of `power-user-linux-setup` on Windows, on
2026-12-26. Each had a way round, none is urgent.

## Evidence

1. **`gate run --help` runs `--help` as a command.** It ends in a traceback from `subprocess`,
   `FileNotFoundError: [WinError 2]`, instead of printing the help. The same traceback is to be
   expected for any command that does not exist; only `--help` was tried.
2. **`Plan:` in the trailers is an error when the pull request retires that plan.** `check` said:
   "`Plan:` names 'plans/2026-12-25-keep-moving-on-personal-repos.md', which this repository does
   not track". It was tracked at the base and deleted by the last commit of the branch.
   `describe
   --from-commits` had put the trailer there itself, from a commit where it was right.
   Removing the line by hand passed.
3. **`describe --base master` read the stale local branch** and described two commits that were
   already on `origin/master`: 336 added lines instead of 43. One more case for the filed plan
   2026-12-22-pr-scribe-base-reads-a-stale-local-branch. `--base origin/master` was right.

## Open questions

- Should a plan that the same range deletes be accepted, or should `describe` leave the trailer out?
  Advice: accept it when the base tracks the file. The commit is where git finds it again.

## Recommended direction

1. Parse `gate run`'s own options before the command, and print one line when the command is not
   found.
2. Look for the plan at the base as well as at the head.

## Migrated to

`cmd_gate`, `_check_trailers` and `lint_commit` in `pr_scribe.py`, `references/format.md` (commits
6a1951f, ca951d7). The stale base of point 3 went with the plan of 2026-12-22.
