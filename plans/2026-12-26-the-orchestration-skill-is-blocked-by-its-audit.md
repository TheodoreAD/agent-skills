---
status: idea
updated: 2026-12-26
---

# The installed parallel-agents-taudelta is behind: skills.sh blocks its update

## Context

On 2026-12-26 `npx skills update --global parallel-agents-taudelta pr-scribe` installed pr-scribe
and refused the other skill. Its installed `sessions.py` therefore lacks the fixes of commits
0069424 and 193d6a3, which are pushed. Whether to overrule the refusal is the user's to decide, and
nothing waits for it.

## The refusal, word for word

```text
[SKILLS_AUDIT_FLAGGED] Security audits on skills.sh flag parallel-agents-taudelta: Snyk: critical risk
  fix: Review the findings before an agent uses it: https://skills.sh/TheodoreAD/agent-skills/parallel-agents-taudelta
  Snyk · 3 issues
Error: [SKILLS_AUDIT_BLOCKED] Blocked due to critical security audit findings on skills.sh: parallel-agents-taudelta
  fix: Review the findings at https://skills.sh/TheodoreAD/agent-skills/parallel-agents-taudelta. Re-run with --bypass-audit (or --yes on add/update) to proceed anyway.
```

## What is new: not the text

- `SKILL.md` and every other file but `scripts/sessions.py` are the same in the installed copy
  (commit ecc8c51) and on `main`. `sessions.py` differs only in reading transcripts and `--context`
  names, which no finding is about.
- The installed copy was put there on 2026-12-26 at 02:44 UTC by
  `npx --yes skills add … --global … --yes`. The refusal says that `--yes` proceeds past it. The
  command kept only the last six lines of its output, so whether a rating was printed and passed
  over is not known.
- skills.sh says Snyk analyzed the skill on Dec 26, 2026, 02:44 AM (time zone not given), Socket at
  02:45. Read as UTC, the analysis is of the minute of that install, so there may have been no
  rating yet. Whether the scanner or its rules changed is not known. Gen Agent Trust Hub rates the
  skill SAFE.

So the text that is refused is the text already installed and in use. Keeping the old copy protects
against nothing the findings name.

## Each finding, from its page

<https://skills.sh/TheodoreAD/agent-skills/parallel-agents-taudelta/security/snyk>. The page names
no lines: the ones below are those of commit 9d6a166.

### E004, critical, "Prompt injection detected"

> Potential prompt injection detected (medium risk: 0.30). The skill is a legitimate multi-agent
> orchestration guide with disclosed behavior, but it removes worktrees without asking and its write
> block does not cover shell commands, which weakens protections around the user's resources beyond
> what the task needs.

No injected instruction is named. Two behaviours are.

- **Removes worktrees without asking** (`SKILL.md` 251-257, `clear_folder` and `remove_worktree` in
  `sessions.py`). True. The user asked for it on 2026-12-25 ("we need a way to make sure zombie
  processes or worktrees that are merged and useless … get cleaned up autoamtically through our
  flows", `plans/2026-12-25-leftovers-clean-themselves-up.md`). Guards of `close`: the mark of the
  reply that was read; the session at rest, nothing it started open, not pinned, not looked at; for
  one the user typed into, their having seen the answer and half an hour; nothing uncommitted,
  nothing unpushed, no ignored file that is the only copy; another's lock is left; no `--force`. The
  folder is moved away whole before it is deleted, and the branch goes by `-D` only after the
  unpushed check.
- **The write block does not cover shell commands** (`SKILL.md` 345-347, `settings_for`). True and
  said in the skill. It is Claude Code's own `permissions.blockWritesOutsideWorkingDirectories`,
  which the script only turns on. It adds a limit that a session would not otherwise have.

### W011, medium, "Third-party content exposure"

> Third-party content exposure detected (low risk: 0.10). The skill's own runtime reads only the
> user's transcripts, plans, status files and local records, plus agent replies from sessions it
> started; the only outsider-reachable path is that a started session may fetch arbitrary web pages
> when a brief directs research, which is an active fetch rather than forced delivery.

True of any session that is asked to research. Nothing here to mend.

### W013, medium, "Attempt to modify system services"

> Attempt to modify system services in skill instructions detected (medium risk: 0.30). The skill
> starts, closes and kills Herdr/Claude sessions, creates and removes worktrees and local branches
> (`git branch -D`), and deletes ignored files, which passes the operational-change gate.
> Irreversible loss of ignored state is supported only for local worktrees on the user's own
> machine, so scope is localized rather than shared and the tier is medium.

True, and it is what the skill is for. It touches sessions it started. An ignored file goes only
when the main checkout has the same, a command makes it again, or the session that made it answered
"drop" for it (or `--drop-ignored`).

## A fair point in them

The guards that rest on an agent's word (`--drop-ignored`, `--unreviewed`, `--user-asked`,
`--answered`) are flags it passes itself, and a large ignored file it answered "drop" for is gone at
once. That is by design and no finding asks for it to change. `SKILL.md` 251 now puts the proof
before "without asking the user"; it is not known whether that moves the rating.

## herdr-remote is refused too

The same day `skills update --global herdr-remote`, for one changed line (`-y` gone from a printed
command), was refused:

```text
[SKILLS_AUDIT_FLAGGED] Security audits on skills.sh flag herdr-remote: Socket: 1 alert, Snyk: medium risk
Error: [SKILLS_AUDIT_BLOCKED] Blocked due to critical security audit findings on skills.sh: herdr-remote
```

The Socket alert, analyzed 2026-11-28, is about `scripts/hc-via-b64`: it "decodes its sole argument
and executes it as shell code", which is its purpose as the WSL bridge, and Socket finds no malware.
The installed copy (commit 8762fb8) holds that script too. It differs from `main` by the one line,
so leaving it costs nothing.

## A rating below critical stops nothing

[PITFALL: `skills update` installs a skill rated high or medium without asking and without `--yes`.
The refusal above was on a critical rating; do not rely on the CLI to stop at any other.]

Seen on 2026-12-26, run by an agent: `skills update --global session-harvest plan-conveyor` printed
`[SKILLS_AUDIT_FLAGGED]` for each (Snyk: high risk, and medium risk), updated both and exited 0.
Both ratings were older than the change being installed. Snyk's titles: `session-harvest` W007 high
"Insecure credential handling detected in skill instructions", W011 medium "Third-party content
exposure detected (indirect prompt injection risk)", W013 medium "Attempt to modify system services
in skill instructions"; `plan-conveyor` W013 medium, the same words.

[UNVERIFIED: whether `skills add` without `--yes` stops an agent on a high or medium rating.]

## Open questions

[NEEDS CLARIFICATION: install past the audit
(`npx skills update --global parallel-agents-taudelta --bypass-audit`), or leave the old copy?]

[DECISION: agents are told to leave `--yes` out where a skill is installed from a repository, and a
flagged skill is the user's to decide. Answered on 2026-12-26 by the session that drove this work,
not by the user, to the question whether to say so: `skill-authoring-taudelta` says it, and a revert
undoes it.]

## Recommended direction

Install past it this once, because the refused text is the installed text and only two fixes to
`sessions.py` come with it.

To undo: `npx skills remove -g --skill parallel-agents-taudelta -y` removes it altogether. To go
back to the copy of this morning, run
`npx skills add <a checkout of ecc8c51> --global --agent universal claude-code --skill parallel-agents-taudelta`.
