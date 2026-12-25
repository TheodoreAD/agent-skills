# agent-skills

[![Total installs of these skills on skills.sh](https://skills.sh/b/TheodoreAD/agent-skills)](https://skills.sh/TheodoreAD/agent-skills)

Vendor-neutral [Agent Skills](https://github.com/agentskills/agentskills) in plain `SKILL.md`
directories, readable by any agent.

Everything here is authored against the vendor-neutral stack only: `AGENTS.md` for instructions,
Agent Skills for procedural knowledge, MCP for tools. No Claude Code plugin manifest, no
marketplace, no `.claude-plugin/` — a skill in this repo works the same in Codex, Cursor, Copilot,
Gemini CLI, Zed and the rest. The exception is `parallel-agents-taudelta`, whose rules are about
Claude Code's own subagents and worktrees.

## Start here

Every skill has its own page, written for a person deciding whether to adopt it. If you read four,
read these:

- [`plan-conveyor`](skills/plan-conveyor/): design plans kept as plain files in the repo, with a
  status and a lifecycle, so the next session (and the next agent) picks up where this one stopped.
- [`research-library`](skills/research-library/): cloned source kept outside your repos, so your
  agent reads the code instead of a web summary, and judges a dependency before you add it.
- [`session-harvest`](skills/session-harvest/): the review to run before compacting or closing a
  session, which files what matters and finds what was left running.
- [`skill-fitness`](skills/skill-fitness/): whether your installed skills actually fire, measured
  rather than guessed.

## Install

```shell
npx skills add TheodoreAD/agent-skills --global                       # every skill, user-level
npx skills add TheodoreAD/agent-skills --global --skill plan-conveyor  # just one
npx skills update --global                                             # later, to update them
```

The [`skills` CLI](https://github.com/vercel-labs/skills) copies each skill into the canonical
`~/.agents/skills/` hub, which Codex, Gemini CLI, Copilot, opencode, Cursor, Goose, Cline, Zed and
most other agents read directly, and links the agents that need their own directory at it. Nothing
else is required — no manifest to register, no repo to clone. For Claude Code, which reads only
`~/.claude/skills/`, add `--agent universal --agent claude-code`: named alone, Claude Code gets a
plain copy and the hub stays empty.

Or, without installing anything, point your agent at [`skills/<name>/SKILL.md`](skills/) and let it
read the file directly.

## Skills

| Skill                                                                                        | Use it when                                                                                                                                                                                                                                                                                                                    | Scope                   |
| -------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ----------------------- |
| [`db-defaults-taudelta`](skills/db-defaults-taudelta/)                                       | Adding local persistence to a Python project — cache, relational, OLAP, documents, full-text or vector search, job queue, pub/sub, blobs, time series — and you want the default pick rather than an evaluation                                                                                                                | Opinionated but general |
| [`herdr-mods-taudelta`](skills/herdr-mods-taudelta/)                                         | Writing, testing, debugging or deploying a Herdr mod — the engine's half-second limit that ends a script silently, the API's traps, the shape of a mod and its tests, probing the running app without leaving anything behind                                                                                                  | Opinionated but general |
| [`herdr-remote`](skills/herdr-remote/)                                                       | Connecting a Windows PC and its WSL distro to a Linux machine's Herdr desktop app over SSH, with the Windows side unable to reach Linux — and running the doctor on either side when a machine won't connect                                                                                                                   | Opinionated but general |
| [`invoke-task-conventions-taudelta`](skills/invoke-task-conventions-taudelta/)               | Adding, renaming or reviewing an `inv <namespace>.<task>`, and weighing what a rename actually costs across docs, CI and other repos                                                                                                                                                                                           | Opinionated but general |
| [`javascript-conventions-taudelta`](skills/javascript-conventions-taudelta/)                 | Writing or reviewing JavaScript and wanting one settled answer per design question — records and classes, modules, errors, async and cancellation, fetch retries, dates, settings, JSDoc types, and code an app's own JavaScript shell loads                                                                                   | Opinionated but general |
| [`javascript-testing-conventions-taudelta`](skills/javascript-testing-conventions-taudelta/) | Writing or restructuring `node:test` tests — setup as a function, fakes versus real dependencies, stubbing a host's API, a fake home directory, and a run that cannot hang                                                                                                                                                     | Opinionated but general |
| [`mcp-python-conventions-taudelta`](skills/mcp-python-conventions-taudelta/)                 | The Python inside a stdio MCP server — where logs may go when stdout carries the protocol, what an exception at a tool boundary becomes, and the tool docstring as an LLM-facing contract                                                                                                                                      | Opinionated but general |
| [`mcp-server-shipping`](skills/mcp-server-shipping/)                                         | Building, installing or registering a personal MCP server — entry point, `uv tool install` from git instead of PyPI, `claude mcp add` scope                                                                                                                                                                                    | Opinionated but general |
| [`parallel-agents-taudelta`](skills/parallel-agents-taudelta/)                               | Starting subagents or running several agents at once in Claude Code — who does the work, which model and effort, what the prompt must say, worktrees, merging their branches, one job across several repos, staying out of repos that aren't yours, starting and closing the sessions that do the work, and handing a job over | Opinionated but general |
| [`plan-conveyor`](skills/plan-conveyor/)                                                     | Capturing an idea, drafting a design, or tracking work-in-progress in a repo's `plans/` directory — or, for a work repo that can't hold one, in the store outside it — and retiring a plan once it lands                                                                                                                       | Opinionated but general |
| [`polite-mcp-conventions-taudelta`](skills/polite-mcp-conventions-taudelta/)                 | Working in the `*-polite-mcp` repos — confirming before a first live mutating action against a real account, batching per-item decisions                                                                                                                                                                                       | Personal                |
| [`pr-scribe`](skills/pr-scribe/)                                                             | Writing a pull request's description and its squash commit message as a fixed shape code computes and checks — breaking changes, what the reader must do, what to look at and what to skip — opening and merging the PR on the exact commit checked, and reading any PR back from a cached Markdown page                       | Opinionated but general |
| [`python-conventions-taudelta`](skills/python-conventions-taudelta/)                         | Writing or reviewing Python and wanting one settled answer per design question — data modeling, dates/times, settings, guard clauses, restructuring, exceptions, async, HTTP                                                                                                                                                   | Opinionated but general |
| [`python-refactor-audit`](skills/python-refactor-audit/)                                     | Restructuring a Python module that grew and nobody has reviewed as a whole — the commit-by-commit loop, which tests may change, a second oracle when the suite can't see the change, and when not to do it at all                                                                                                              | Opinionated but general |
| [`python-testing-conventions-taudelta`](skills/python-testing-conventions-taudelta/)         | Writing or restructuring Python tests — fixture scope, when to parametrize, DAMP vs DRY, and whether a dependency should be doubled or run for real                                                                                                                                                                            | Opinionated but general |
| [`release-herald`](skills/release-herald/)                                                   | Drafting your own repository's release notes from every PR and commit since the last release — what users must change first, then highlights, then everything — and optionally creating the GitHub release as a draft, on github.com or Enterprise Server                                                                      | Opinionated but general |
| [`repo-pitch`](skills/repo-pitch/)                                                           | Writing or fixing the one-line description a repo shows — the GitHub About box, the README's opening sentence, a package summary — or making them one string again once they have drifted apart                                                                                                                                | Opinionated but general |
| [`research-library`](skills/research-library/)                                               | Reaching for reference material — before fetching from the web, when cloning a vendor repo, when refreshing the shared `$RESEARCH_HOME` library, or when judging whether a named package or tool (PyPI, npm, crates.io, apt, GitHub releases) is fit to depend on or install                                                   | Opinionated but general |
| [`session-bash-audit`](skills/session-bash-audit/)                                           | Measuring how agent sessions actually use the Bash tool from real transcripts, and routing each finding to the mechanism that owns it                                                                                                                                                                                          | Opinionated but general |
| [`session-harvest`](skills/session-harvest/)                                                 | Deciding what from a session is worth persisting, and where it goes — a plan, a repo's `AGENTS.md`, a global preference, or nowhere                                                                                                                                                                                            | Opinionated but general |
| [`skill-authoring-taudelta`](skills/skill-authoring-taudelta/)                               | Writing a new skill, editing an existing `SKILL.md`, or getting a skill change actually deployed — and when it should be an `AGENTS.md` rule instead                                                                                                                                                                           | General                 |
| [`skill-fitness`](skills/skill-fitness/)                                                     | Measuring whether installed skills work — why one never fires, which two compete for a request, what the listing costs, and which repeated one-liners should become skill code                                                                                                                                                 | Opinionated but general |

**Scope** says how much of the skill is a convention anyone can adopt versus a personal preference:
_general_ is portable as written, _opinionated but general_ picks one defensible convention out of
several and commits to it, and _personal_ depends on how one particular machine or repo family is
set up. No skill here sends anything off the machine on its own. **Every skill that ships a script
or instructs a write outside your repo says what it reads, runs and writes**, under the same heading
in its `SKILL.md` — `## What this skill reads, runs and writes` — and declares its environment
requirements in the `compatibility` frontmatter field. In short: `research-library` writes inside
its roots (`$RESEARCH_HOME` and any you add) and its own config and records under the XDG
directories; `plan-conveyor` writes plan files in your repo and in its stores (`$PLANS_HOME` and the
sensitive sibling, for work repos that can't hold their own plans) and commits only to the store;
`session-bash-audit` reads Claude Code's own transcripts and writes only a baseline you ask for;
`session-harvest`'s checkpoint deletes agents' merged and unused worktrees and logs each under the
XDG directories, its other scripts write nothing, and its sweep reads transcripts, processes,
listening sockets, container images and both stores; `skill-fitness` writes nothing but a baseline
you name; `release-herald` writes only its own config, cache and drafts under the XDG directories,
and only when asked creates a GitHub release — a draft unless told otherwise — or keeps its one
comment on a release pull request. `pr-scribe` writes a cache of pull-request pages and a state
folder of description history and gate evidence under the XDG directories, and pushes a branch,
opens, edits or squash-merges a pull request only when asked. `plan-conveyor` also syncs the
shareable half of its store across your machines through a git remote you confirm, when you turn
that on — every push behind a content scan, and never the half holding employer or client work.

**Python 3.11 or newer** is the one requirement every script shares, run by your own `python3` with
nothing to install. Below it a script exits with a sentence saying so rather than a traceback.

**Platform.** Everything here was written on a POSIX machine. The scripts are stdlib-only Python and
resolve their locations from `$XDG_*` first, then the **same Linux layout on every OS** —
`~/.config/<skill>/`, `~/.local/state/<skill>/`, `~/.cache/<skill>/`, Windows included — so one
backup covers every machine. A script that used `%APPDATA%` / `%LOCALAPPDATA%` before 2026-11-08
(`research-library`: before 2026-12-12, which has `roots migrate` to do the move) still reads a copy
left there while the new location is empty, and says so. The unit suite runs on a Windows CI leg as
well as a Linux one — so what the tests cover is measured on both, and what they cannot cover is
declared. Two skills assume more than a path. `session-bash-audit` measures POSIX-shell idioms
(`&&`, `;`, `|`, `cd`, `sed -n`), so it describes a Git Bash or WSL session and says nothing useful
about a PowerShell one; `session-harvest`'s sweep reads processes and sockets through `ps`/`ss` on
Linux and PowerShell's `Win32_Process`/`netstat` on Windows, where the parsers are tested against
documented output and have never seen a live machine. Both say so in their own bodies. A `0700` mode
set at creation is accepted and ignored on Windows, so no skill here treats one as protection.

## Layout

```
skills/<name>/
├── SKILL.md          # the skill itself — YAML frontmatter (name, description) + the instructions
├── references/       # rationale, prior art, evidence — read on demand, not loaded up front
└── scripts/          # anything the skill runs, when it has one
```

Each skill's `references/` is where its reasoning lives — why this convention and not the obvious
alternative, what went wrong the last time, which sources it was checked against. That is
deliberately inside the skill rather than in a repo-level `contributing/` tree, so a skill stays a
self-contained unit that can be read, copied or vendored on its own.

## License

MIT — see [LICENSE](LICENSE).
