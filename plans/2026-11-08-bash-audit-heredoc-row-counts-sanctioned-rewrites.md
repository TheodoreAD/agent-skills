---
status: landed
updated: 2026-12-28
source_repo: github.com-personal/power-user-linux-setup
source_session: 31253bba-1d3a-497b-a728-4ee3002b5a97.jsonl
source_moment: 2026-11-08
source_plan: plans/2026-08-28-auto-mode-contradicts-bash-rules.md
---

# session-bash-audit's heredoc row now counts a sanctioned case as a miss

## Context

power-user-linux-setup commit `b921549` (2026-11-08, chosen by the user) added an exception to
`config/agents-md/bash.md`'s "Viewing or editing a file": a script may make **a mechanical rewrite
across many sites** — one substitution through several files, or a dozen places in one — on
condition that `git diff` is read before the gate or the commit. Single edits stay with Edit.

The evidence behind it is three sessions in which `python3 - <<'EOF'` blocks did exactly that work
(the auto-mode plan named in `source_plan`, sections "heredoc edits" and "2026-09-29 — heredoc
edits, a third session"). The third also showed the cost the condition answers: a regex rewrite
silently stripped the opening bracket of tags in seven plans.

`session-bash-audit`'s `heredoc` row counts every such call as a miss. Under the new rule a share of
them are compliant, so the row now over-reports, and by an amount nobody can see.

## Open questions

Settled 2026-11-29 as a technical question, which the user left to the agent. The shape is read from
what the heredoc feeds: an interpreter (`python3 -`, `node -`, `perl -`…) is a script, and
`cat`/`tee` into a file is a whole-file write. The condition is read from the calls after it: a
`git diff` or `git show` before the next `git commit`, `pytest`, `inv quality.` or `precommit` call,
or before the transcript ends.

## Done 2026-11-29

- **New post-pass:** `session-bash-audit`'s `tag_heredoc_rewrites` runs over each transcript's calls
  in order, and adds `heredoc-write`, `heredoc-rewrite` and `heredoc-rewrite-unread`.
- **Rows:** all three are in `SESSION_ROWS`, the last also in `SAMPLE_TAGS`, and none in
  `EXPECTATIONS`, so they are reported, not judged.
- **Baselines:** `heredoc` stays as the total, so a stored baseline still compares.

Verified by `test_a_heredoc_script_counts_as_a_miss_only_when_no_diff_was_read_before_the_commit`.

(closed here: UNVERIFIED: the rows' counts over a real Bash corpus. The Windows machine's sessions use
PowerShell, so its transcripts hold almost no Bash calls. Run `audit.py --days 30` on the Linux
machine and read the three rows' samples.]

## Recommended direction

Split the row into a whole-file write (still a miss: that is Write's job) and a multi-site rewrite,
and report the second with whether a `git diff` read followed it before the next commit or gate
call. Only the rewrite without a diff read is the new rule's miss.

## Migrated to

- Built in: 3f94114 (the heredoc rows of audit.py).
- Still open: plans/2026-12-28-loose-ends-from-retired-plans.md, under testing.
- Not migrated: the reasoning and rejected alternatives above, read back with `plans.py archive`.
