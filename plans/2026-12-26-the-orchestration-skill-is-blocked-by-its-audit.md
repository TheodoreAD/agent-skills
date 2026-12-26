---
status: idea
updated: 2026-12-26
---

# The installed parallel-agents-taudelta is behind: skills.sh blocks its update

## Context

On 2026-12-26 `skills update --global parallel-agents-taudelta pr-scribe` refused the first skill:
skills.sh's Snyk audit rates it critical (`SKILLS_AUDIT_BLOCKED`). pr-scribe (rated medium)
installed. The installed `sessions.py` therefore lacks the two fixes of commits 0069424 and 193d6a3,
which are pushed.

The findings, from
<https://skills.sh/TheodoreAD/agent-skills/parallel-agents-taudelta/security/snyk>:

- **E004, critical** — "removes worktrees without asking and its write block does not cover shell
  commands".
- **W011, medium** — a session it starts may fetch web pages when a brief asks for research.
- **W013, medium** — starts and kills sessions, removes worktrees and branches, deletes ignored
  files.

All three describe what the skill did before these two fixes.

## Open questions

[NEEDS CLARIFICATION: install past the audit this once
(`skills update --global parallel-agents-taudelta --yes`), or change the skill until the audit
passes? Advice: install past it, since the findings describe what the skill is for, and look at
E004's two points later.]

## Recommended direction

The user decides. Until then the fixed script runs from a checkout of this repo, by its path.
