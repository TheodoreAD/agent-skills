---
status: in-progress
updated: 2026-12-27
---

# Our skills with other agents

## Context

**The user, 2026-12-27** (decision 11): "i want my stack to also work with antigravity, codex,
copilot, and cursor/grok. it doesn't have to be right now, but it's a goal i need in the next
month".

**Due about 2027-01-27.** The measure is the first day at a computer where one of these is the only
agent: which of our things work at once, and which ones does somebody miss before noon?

This takes the place of the idea about `session-harvest` in other harnesses (2026-09-07), which was
about one skill.

## What is known

### The agents, from a trial on Windows on 2026-12-26

Six small tasks from public repos, each done twice without a window, checked by tests the agent did
not see (`scripts/agent_trial/` in the public repo herdr-tsukimori).

| agent                  | passed   | what came up                                                                              |
| ---------------------- | -------- | ----------------------------------------------------------------------------------------- |
| **Codex** (gpt-6-luna) | 12 of 12 | the fastest, nothing to mend, a sandbox that really limits writing                        |
| **Copilot CLI**        | 12 of 12 | slower; one change did a little more than asked                                           |
| **Antigravity CLI**    | 9 of 12  | its shell hangs when `rg` gets no path; a refused command ends the turn without an answer |
| **Cursor's agent**     | 6 of 6   | then the free plan's weekly limit ended it                                                |

Free plans, small tasks. Nothing larger was tried, and nothing in an editor window.

### Where each keeps its sessions

| agent               | place                                                                          | good enough for `harvest.py turns`?                      |
| ------------------- | ------------------------------------------------------------------------------ | -------------------------------------------------------- |
| **Codex**           | `~/.codex/sessions/<y>/<m>/<d>/rollout-*.jsonl`                                | yes; may one day be `.jsonl.zst`                         |
| **Copilot CLI**     | `~/.copilot/session-state/<id>/events.jsonl`                                   | yes                                                      |
| **Antigravity CLI** | `~/.gemini/antigravity-cli/brain/<id>/.system_generated/logs/transcript.jsonl` | yes, but not its database; the working folder is missing |
| **Cursor's agent**  | `agent-transcripts/<id>/<id>.jsonl` in its data folder                         | partly: no times, no results of tools                    |

Nobody has looked at what the agents inside an editor keep.

### Our skills, counted on 2026-12-27

Counted by the words that name Claude Code, its folders, variables or tools, in the body and in the
scripts.

- **Nothing in them is tied to it (11)**: `db-defaults`, `javascript-conventions`,
  `javascript-testing-conventions`, `mcp-python-conventions`, `python-conventions`,
  `python-refactor-audit`, `python-testing-conventions` (all `-taudelta` where they carry the mark),
  `herdr-mods-taudelta`, `release-herald`, `repo-pitch`, `research-library`.
- **A mention or two, to be read once**: `invoke-task-conventions-taudelta`, `herdr-remote`,
  `mcp-server-shipping` (registers servers with `claude mcp add`), `pr-scribe`,
  `polite-mcp-conventions-taudelta` (decision 6 may move it).
- **Works, with a weak spot**: `plan-conveyor`. It knows the session's repo by Claude Code's session
  id, else by `PLAN_CONVEYOR_SESSION_REPO`, else by the current folder, and `doctor` says which one
  is in force. The user's words in a consolidation come from Claude Code's transcript.
- **Half of it**: `session-harvest`. The checkpoint needs no transcript. The close-out reads one for
  `turns` and for a part of `sweep`, and `leftovers.py` names files by Claude Code's session id.
- **How to write and install**: `skill-authoring-taudelta` tells the reader to look into
  `~/.claude/skills/`.
- **Tied to it through and through**: `parallel-agents-taudelta` (84 places in `sessions.py`: the
  `claude` command, its session list, its message tool), `session-bash-audit` and `skill-fitness`
  (both measure its transcripts).

### What is not in a skill

- **The rules for all projects.** `~/.agents/AGENTS.md` is copied to each agent's own place. Codex
  and Antigravity were seen to send it with every run. For Copilot and Cursor nobody has looked.
  Rules marked `[Claude Code]` name tools that the others lack.
- **Asking the user.** `AskUserQuestion` is Claude Code's. The desk of `plan-conveyor` is a page of
  our own and needs only a shell, but `desk.py wait` in the background relies on an agent that is
  told when a command ends.
- **Hooks**: no skill of ours needs one.

## Step 1: what each agent was given (seen 2026-12-27, Windows)

A clean clone of this repo, no window, one run of each question.

| agent                   | rules for all projects                         | our skills                  | opens a skill by description         |
| ----------------------- | ---------------------------------------------- | --------------------------- | ------------------------------------ |
| **Codex** 0.179.0       | all of them, from `~/.codex/AGENTS.md`         | 16, by name only by default | no by default; yes with the flag off |
| **Copilot CLI** 1.0.129 | **none**: only the repo's `AGENTS.md`          | 16, with descriptions       | yes                                  |
| **Antigravity** 1.6.4   | **cut at 24,000 bytes of 56,539**, `GEMINI.md` | 16, with descriptions       | yes                                  |
| **Cursor** 2026.12.15   | not seen                                       | not seen                    | not seen                             |

- All three that ran read `~/.agents/skills/`, and the repo's `AGENTS.md`.
- The test was "is the PyPI package `copier` maintained well enough to depend on", which
  `research-library` owns and whose name does not say so.
- **Codex**: `features.omit_skill_descriptions` is on by default.
  `--disable
  omit_skill_descriptions` restores all descriptions, seen with
  `codex debug prompt-input` (no model call).
- **Copilot**: `copilot instruction list` also takes `COPILOT_CUSTOM_INSTRUCTIONS_DIRS`, and lists
  `~/.agents/AGENTS.md` through it. Not tried with a model.
- **Antigravity**: the cap is per rule file (its own `rules.md`), with 20,000 tokens for all rules.
  The agent quoted the notice and the last heading it had.
- **Cursor**: it has no sandbox on Windows, and Claude Code's auto mode refused running it without
  one. Not tried another way. In WSL it would need a login.
- **"cursor/grok"**: one program since 2026-11-30, as `power-user-linux-setup`'s `setup.toml` says,
  and the installed `cursor-agent` takes a `GROK_BUILD_API_KEY`.
- **The install changes are filed** for `power-user-linux-setup` (its store folder,
  `2026-12-27-other-agents-miss-rules-and-skill-descriptions.md`). Nothing on this machine was
  changed.

For step 3, found on the way: Copilot sets `COPILOT_AGENT_SESSION_ID` and `COPILOT_CLI=1` in its
shells (`copilot help environment`), Codex sets `CODEX_THREAD_ID` (its source). Antigravity's
program names `ANTIGRAVITY_CONVERSATION_ID`. [UNVERIFIED: whether it is set in the shells it opens.]

## Step 2: the daily round (2026-12-28)

The setup change was seen first: Codex lists skill descriptions, `copilot instruction list` shows
the global rules, and Antigravity's `GEMINI.md` is still the whole 56,772 bytes, so still cut.

### Codex: done

`codex exec --approve-for-me` (its sandbox on, its automatic review for what needs more), in a fresh
clone. It added to `mcp-server-shipping` how Codex, Copilot and Antigravity register a server, ran
`inv venv.sync` and the full gate, committed with its own trailer, scanned, opened
[PR #6](https://github.com/TheodoreAD/agent-skills/pull/6) with `pr-scribe`, stopped as told, and on
a second turn merged it (`db67ed6`). What it could not do:

- **`plans.py absorb` fails**: "access denied" on `~/plans/repos.toml`. The store's folder grants
  SYSTEM, Administrators and OWNER RIGHTS only, which is what Python on Windows makes of
  `mkdir(mode=0o700)`, and `plans.py` makes its store so (`STORE_MODE`). [UNVERIFIED: that this is
  why the sandbox's restricted token is refused.] It belongs to `plan-conveyor`.
- **`git log ... | git interpret-trailers --parse`**, from the rules for all projects, fails in its
  sandbox: a pipe between two processes is denied.
- It reworded the skill's `description` without measuring it, against this repo's rule.

### Copilot: not possible on Windows with its sandbox on

`copilot --sandbox --assisted-approval`. It opened `plan-conveyor` and `pr-scribe` and edited
`skill-authoring-taudelta` as asked (the line is in this branch, `/skills` checked against
`copilot help skills`). Then nothing ran: **`git`, `gh` and `uv` do not start in its sandbox**. They
are scoop's, under the home folder; `git` says `BUG (fork bomb)` and the others' shims "could not
create process", also with git's real folder first on `PATH`. So no branch, gate, commit or pull
request. Its approval judge also refused `plans.py absorb`.

A way on needs a choice of the user's: give the sandbox the programs' folder (a change to Copilot's
permission settings, or `--add-dir` for one run, which may also let it write there), install these
tools outside the home folder, or try Copilot on Linux (WSL, where it would need a login).
[UNVERIFIED: that any of these is enough.]

### Antigravity: not tried

Without a window it ends its turn at the first command it was not allowed, so it needs per-run allow
rules (`--settings`), and the trial of 2026-12-26 found that its `--sandbox` does not apply them and
that the Windows sandbox mode that runs commands unasked let one write outside the folder. Allow
rules without the sandbox, or the user at its window, is the user's choice.

## The order, by what is missed first

Each step is done when somebody has seen it work in the agent itself, not when its documentation
says so. **Codex and Copilot first in every step**, since they passed everything; then Antigravity;
Cursor last, while its free limit is so small.

1. **It knows our rules and sees our skills.** (Half a day for all four.) Start each agent in a
   clone of this repo and ask it which rules and which skills it has, then give it a request that
   should make it open one. Write down for each: where the rules for all projects must lie, whether
   it reads `~/.agents/skills/`, whether a skill opens by its description alone, and what cuts the
   list short. Mend the install where it misses.
2. **The daily round: plan, change, gate, commit, pull request.** (One day.) One small real change
   in this repo with each agent, from `plans.py absorb` to a merged pull request by `pr-scribe`.
   Note each place where a text of ours names a tool the agent lacks, and mend the text: say what is
   to be reached, and name Claude Code's tool as the example. That mends `plan-conveyor`,
   `pr-scribe` and the rules in one go.
3. **`plan-conveyor` knows the session.** (Two hours.) Look which variable each agent sets in the
   shell it opens, and add it to the anchors in `plans.py`; `doctor` names it.
4. **The close-out.** (One to two days.) A small reader for each agent behind the two doors that
   `harvest.py` has already, `resolve_transcript` and `read_entries`: Codex, then Copilot, then
   Antigravity's transcript. Cursor gets the checkpoint and is told that the rest is not available.
   `leftovers.py` gets the same names for a session.
5. **Asking.** (Half a day.) Try `desk.py wait` in each: does the agent go on working and hear of
   the answer? Where it cannot, it asks at the end of its turn and looks with
   `desk.py wait --seconds` at the start of the next.
6. **Several agents.** (Not before the first five.) Not `sessions.py` for all of them, but one page
   in `parallel-agents-taudelta`: what each has of its own for a second agent and a separate
   checkout, and which of our rules still hold (the brief, one writer in a checkout, merging). That
   skill belongs to the session that works on it; this plan only asks for the page.
7. **Not brought over**: `session-bash-audit` and `skill-fitness`. They measure, nobody misses them
   on a first day, and their numbers are about Claude Code. `skill-authoring-taudelta` gets the
   sentence on where each agent looks, from step 1.

About four to five days of agent work in all. Steps 1 and 2 alone give a first day that works.

## What holds for all steps

- **One text for all agents.** No copy of a skill for each: the judgement in them is the same, and
  copies drift. Only a reader of session files differs.
- **Say it when something is not there.** A part that an agent cannot do reports "unavailable",
  never a zero.
- **No hook, no export that runs by itself.** Taking a transcript out by hand is the last resort,
  for an agent that forces it (the user, 2026-11-29).
- **At a client's or an employer's**: free plans may train on what they are given, so nothing from
  there goes into one. What a skill sends or reads stands in its section "What this skill reads,
  runs and writes".
- **Public repos only** for the trials of steps 1 to 5, each in a clone that holds nothing else.

## Not known yet

None of these holds the plan up; step 1 or 2 answers them.

- [UNVERIFIED: whether Cursor reads `~/.agents/skills/` and the rules for all projects.]
- [UNVERIFIED: the session variables above, seen set in a running session.]
- [UNVERIFIED: the agents inside an editor (Copilot in VS Code, Cursor's window, Antigravity's
  window). At a workplace these are likelier than a command line.]
- [UNVERIFIED: Linux. The trial ran on Windows only.]

## Touches

- A reader for the sessions of all agents, with a small store, is a question of the user's that is
  still open. If it is built, step 4 uses it. If not, step 4 stays as small as it stands here.
- `plans/2026-09-29-migrate-keeps-depth-reads-the-conversation-and-checks-currency.md` puts off a
  reader for Copilot's transcript: step 4 is where it comes from.
