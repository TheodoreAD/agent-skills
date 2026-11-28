---
status: idea
updated: 2026-11-08
source_repo: github.com-personal/power-user-linux-setup
source_session: 31253bba-1d3a-497b-a728-4ee3002b5a97.jsonl
source_moment: 2026-11-08
source_plan:
---

# skill-authoring's one-skill re-install installs for every detected agent

## Context

`skills/skill-authoring-taudelta/SKILL.md`, step 6 "Re-install", gives
`npx skills add <owner>/<repo> --global --skill <name>` as the one-skill command. It names no
`--agent`, and run non-interactively the `skills` CLI installs for **every agent it detects**.
Observed 2026-11-08 from an agent-skills session, recorded in power-user-linux-setup's retired plan
`2026-11-08-one-skill-refresh-command-targets-every-agent.md` (`plans.py archive --file` reads it
back): `--skill release-herald -y` reported "universal: GitHub Copilot, Amp, Antigravity,
Antigravity CLI, Cline +12 more" and "overwrites: Claude Code, Cline, Dexto, Kimi Code CLI, Loaf +2
more". It was harmless on that machine only because every agent named reads `~/.agents/skills`. On a
machine with an agent that keeps its own skills directory, it writes copies nothing declared, and a
later declarative install does not remove them.

The step's next sentence already says to prefer the machine's declarative mechanism. On this machine
that now works for one skill too: power-user-linux-setup commit `e6cbc14` makes
`inv ai.install-skills --skill=<name>` hand an undeclared name to the whole-repo `agent-skills`
entry with that entry's own `agents`. Verified 2026-11-08 with `--skill=release-herald --yes`:
Claude Code and GitHub Copilot only.

This is a fact report: nothing here proposes a decision owned in power-user-linux-setup.

## Open questions

[NEEDS CLARIFICATION: whether the generic command in the SKILL.md should gain `--agent <agent>`
placeholders, or whether the step should lead with "run the declarative mechanism" and demote the
raw command to the no-mechanism case. The READMEs' install lines are for a stranger, where "every
agent you have" is arguably the right default, so they are probably out of scope.]

## Recommended direction

Lead step 6 with the declarative mechanism, and give the raw command with `--agent` for the case
where there is none, with one line on why the flag matters.
