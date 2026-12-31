---
status: landed
updated: 2026-12-28
---

# Skills are installed by apm now

power-user-linux-setup now installs this repo's skills with APM (`apm-cli`, pinned there) instead of
the `skills` CLI, as `plans/2026-12-20-replace-npx-skills-with-apm.md` there records. This repo
needs no layout change and stays installable with the `skills` CLI for everybody else.

What here is now untrue, to check and reword:

- Text that says a machine installs these skills through the `skills` CLI, or that
  `~/.claude/skills/<name>` is a link or junction to `~/.agents/skills`: it is a second copy.
- `skill-authoring-taudelta`'s redeploy steps: `inv ai.install-skills --skill=<name>` still works
  and now updates the whole repo's skills at once. A plain `inv ai.install-skills` no longer picks
  up new commits; `inv ai.update-skills` does.
- Anything that reads `~/.agents/.skill-lock.json` to learn what is installed or from which commit
  (skill-fitness, session-bash-audit, the authoring skill): the record is `~/.apm/apm.lock.yaml`.
- A hand edit of an installed file is now kept and reported, and blocks an update.

## Migrated to

- `skills/skill-authoring-taudelta/SKILL.md`, the seven convention skills' footers and `AGENTS.md`.
  The READMEs keep their `skills add` lines, true for other users.
