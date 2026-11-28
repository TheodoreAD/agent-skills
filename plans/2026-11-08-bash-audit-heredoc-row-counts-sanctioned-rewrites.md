---
status: idea
updated: 2026-11-08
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

[NEEDS CLARIFICATION: how to separate the two shapes in a transcript. A heredoc writing one file
whole versus one rewriting a pattern across several is the split the auto-mode plan named; whether a
following `git diff` call was made is the condition's half, and is visible in the next few calls.]

## Recommended direction

Split the row into a whole-file write (still a miss: that is Write's job) and a multi-site rewrite,
and report the second with whether a `git diff` read followed it before the next commit or gate
call. Only the rewrite without a diff read is the new rule's miss.
