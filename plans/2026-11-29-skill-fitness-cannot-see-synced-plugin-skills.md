---
status: idea
updated: 2026-11-29
---

# skill-fitness cannot see synced plugin skills

## Context

Measured 2026-11-29 on the Windows machine (local evidence), recorded as the answer to a question in
`plans/2026-09-26-agent-plugins-and-claude-side-install.md`. The 13 `anthropic-skills:*` skills
synced from claude.ai live at `~/.claude/skills/synced/<id>/<name>/SKILL.md`, two levels below where
`fitness.py`'s `load_skills` looks (`*/SKILL.md`).

- **`inventory`:** lists 17 skills and none of the 13.
- **Overlap:** never pairs them, so `skill-creator` against `skill-authoring-taudelta` is never
  checked.
- **`budget`:** their roughly 9,500 listing characters can appear only inside the "cannot see"
  bucket, which the simulation treats as exempt from demotion.
- **Names:** their frontmatter `name` carries no prefix, while `~/.claude.json`'s `skillUsage` keys
  them as `anthropic-skills:<name>`. A loader that keys on the frontmatter name alone would miss
  their invocation counts.

## Open questions

None for the user. Whether the claude.ai sync stays on is a separate decision: it is off until its
dependencies are understood, filed for power-user-linux-setup 2026-11-29. With the sync off there is
nothing to see, so this matters on any machine where it is on.

## Recommended direction

Teach `load_skills` the synced layout, `synced/<id>/<name>/SKILL.md`, and key those skills as
`<plugin>:<name>` wherever usage is read. Add a fixture with one synced skill, and assert that
`inventory`, `overlap` and `budget` all count it.
