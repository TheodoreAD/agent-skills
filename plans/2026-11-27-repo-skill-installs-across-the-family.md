---
status: idea
updated: 2026-11-28
---

# Repo skill installs across the family

## Context

The user asked on 2026-11-27 for a plan to run `inv agents.install-skills` in every repo, after
first checking each repo to see whether it was needed. repo-tasks v0.8.0 provides that task. It runs
`skills add ./skills --agent universal claude-code --skill '*' --yes`: one copy per authored skill
in `.agents/skills/`, and a junction per skill in `.claude/skills/`. It does nothing in a repo with
no `skills/<name>/SKILL.md`, and it does not touch `.gitignore`.

**The Windows machine is done (2026-11-28).** A re-survey of the seven repos under
`~/projects/personal` there found every authored skill installed the universal way, every copy
matching its source, and every install target gitignored:

| repo                       | authored skills | installed through           | install targets gitignored |
| -------------------------- | --------------- | --------------------------- | -------------------------- |
| **agent-skills**           | 16              | `inv agents.install-skills` | yes, from 2026-11-28       |
| **ataraxia**               | 3               | AGENTS.md's `npx` line      | yes                        |
| **freshful-polite-mcp**    | 2               | AGENTS.md's `npx` line      | yes                        |
| **nexus**                  | 2               | AGENTS.md's `npx` line      | yes                        |
| **win-configs**            | 2               | AGENTS.md's `npx` line      | yes                        |
| **power-user-linux-setup** | 0               | nothing to install          | no, not needed             |
| **repo-tasks**             | 0               | nothing to install          | yes                        |

ataraxia's `ataraxia-render-verify`, a Claude-only copy on 2026-11-27, was reinstalled from a
session there.

[DECISION: agent-skills installs its own skills into the repo. The question was whether a project
copy beside the user-wide install of the same name would be listed twice. It is listed once.]

Corrected 2026-11-29: **the user-wide copy wins, not the project copy.** The 2026-11-28 probe marked
`repo-pitch`, which had no user-wide copy on the Windows machine, so it saw the only copy there was.
Re-probed with a skill present in both places. `plan-conveyor` on Windows, and `repo-pitch` and
`plan-conveyor` on Linux (WSL), each had a marker in the project copy's description. A fresh
`claude -p` session listed one entry per name, unmarked, while a project-only probe skill did
appear. So the project install is read only for names with no user-wide copy. AGENTS.md now says
that and how to work around it.

[DECISION: no per-repo bootstrap in the repos that do not use repo-tasks. ataraxia, nexus and
freshful-polite-mcp have their own invoke tasks, and win-configs has none. Their AGENTS.md install
lines already produce the universal layout, and the survey shows they did. Wiring repo-tasks into
them only for this would beat a one-line command that works.]

## Open questions

[NEEDS CLARIFICATION: the Linux machine's state. It has its own clones and its own installs, and
none of the above was checked there. Whether the shadowing result holds on Linux, where
`.claude/skills/` entries are symlinks rather than junctions, is also unprobed.]

Measured 2026-11-29 on Linux, in a disposable WSL Ubuntu 24.04 built by power-user-linux-setup:
`uv run inv agents.install-skills` in a fresh agent-skills clone installed 17 skills. It wrote
`.claude/skills/<name>` as **relative** symlinks to `../../.agents/skills/<name>`, and the survey
script reported every one `current`. The shadowing probe ran once Claude Code there was logged in.
Its result is the correction above. The real Linux machine's own clones remain unsurveyed.

Decided by the user 2026-11-29: **(b), warn at install.** The task lives in repo-tasks, so it is
filed there as `2026-11-29-install-skills-warns-about-user-wide-shadowing.md`. Once it ships, point
the AGENTS.md bullet at the warning.

The question as it stood: should a session in agent-skills read the working tree for every skill?
The user-wide install wins for any name it holds: 8 of the 17 on the Windows machine, and every one
on a PULSE-built Linux machine. So editing one of those here is tested against the published copy
unless the session reads `skills/` by hand. The options: (a) keep it, with the AGENTS.md workaround,
which costs nothing and relies on sessions following it; (b) have `inv agents.install-skills` here
warn about each name that a user-wide copy will shadow; (c) on a machine that develops agent-skills,
install those skills user-wide as links into this checkout, a power-user-linux-setup change, which
also makes other repos run unpushed work. Lean: (b). It is cheap, says the truth at install time,
and changes nothing for other repos.

## Recommended direction

From a session on the Linux machine, in agent-skills:

1. Pull, so the `.gitignore` entries arrive before anything is installed.
2. Re-run the survey with the attached script,
   `python3 plans/2026-11-27-repo-skill-installs-across-the-family/survey_skill_installs.py [ROOT]`:
   for each repo, the authored skills against `.agents/skills/`, `.claude/skills/` and
   `skills-lock.json`, whether each copy matches its source, and whether the three targets are
   gitignored. Any `STALE`, `NOT INSTALLED` or `no .claude/skills entry` line is a fix.
3. Fix what it finds the way this machine did: `inv agents.install-skills` where repo-tasks is
   present, the repo's AGENTS.md line elsewhere, and a plan filed with `new --for` for any repo
   other than the session's.
4. Repeat the shadowing probe once, then retire this plan.

## Attachments

- `survey_skill_installs.py` — committed, 3 KB, attached 2026-11-28
