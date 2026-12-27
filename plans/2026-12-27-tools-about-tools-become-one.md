---
status: planned
updated: 2026-12-27
---

# Tools about tools become one

## Context

Counted on one Windows PC over 30 days to 2026-12-27, 222 sessions, with the scripts attached here:

- **`session-bash-audit`** ran in 9 sessions, 6 of them in this repo, and was opened as a skill
  once. It measures the Bash tool, which is switched off on that PC: 5 Bash calls among 176,000.
  Claude Code brings `/fewer-permission-prompts` and `/insights` for the prompts.
- **`skill-fitness`** ran in 13 sessions, 6 of them here. Its `usage` and `budget` answer what
  Claude Code's own `/skill-doctor` answers. `fitness.py usage` followed by `budget` was still
  running after 110 seconds; `extract.py` reads the same 10.5 GB in 8, with eight processes.
- **`mcp-python-conventions-taudelta`** and **`mcp-server-shipping`** were opened in one and two
  sessions.

Each of the four descriptions is 536 to 780 characters that every session reads.

## Recommended direction

One session, a commit for each step.

1. **`fitness.py map`** takes in `extract.py` and `toolmap.py`, with tests on invented transcripts.
   The list of tools is a TOML file of the user's, named in `~/.config/skill-fitness/config.toml`
   and never in this repo, since it names private projects. `verbs.py` becomes `map --commands`. The
   cache of extracts stays under `$XDG_CACHE_HOME`.
2. **`usage` reads the same extract**, so that it takes seconds. `budget` goes, and the skill's text
   names `/skill-doctor` in its place. What nobody else has stays: `overlap`, `trigger.py`,
   `derivable`, `portability`.
3. **`session-bash-audit` retires.** Before that, look once at the Linux machine, where Bash is in
   use: a finding there from the last 60 days keeps it. Its dated evidence stays in git; the commit
   names the last version that had it.
4. **The two MCP skills become one**, `mcp-server-shipping`, with the Python rules as a reference.
   Test its description with `trigger.py candidate` first.
5. **The monthly look**: `session-harvest`'s close-out says one line, "the map of tools is N days
   old", when a config names a map, this repo is its owner, and the map is older than 30 days. No
   timer and no hook. The session then makes the map again, compares it with the last, and puts **at
   most one** question before the user, with the candidates in it. No candidate, no question.

**What breaks**: the names of two published skills; the README's table and its paragraphs on
`session-bash-audit`; `tests/fixtures/derivable-*.json`; the tests of the retired script.

**Undo**: git, for each step.

**Done when** the look has run once by itself, and the list of skills is some 1,400 characters
shorter.

## Not known

- [UNVERIFIED: Linux. Nothing was counted there.]
- `extract.py` knows Claude Code's transcripts only. A reader for other agents is a step of the plan
  on our skills with other agents, and the map should use it when it exists.

## How to run what is attached

    python3 extract.py 30              # once, 8 seconds; later runs read only what changed
    python3 toolmap.py <tools.toml>    # the map, about 20 seconds
    python3 verbs.py <script> ...      # which subcommands were run, and which never
    python3 where_cost.py 30           # cost by repo, 8 seconds
    python3 job.py <from> <to> <regex> <session id> ...    # one job, with its waits

They read transcripts, git and files, and write only the extracts under `~/.cache/toolmap`.

## Attachments

- `extract.py` — committed, 4 KB, attached 2026-12-27
- `toolmap.py` — committed, 6 KB, attached 2026-12-27
- `verbs.py` — committed, 2 KB, attached 2026-12-27
- `where_cost.py` — committed, 3 KB, attached 2026-12-27
- `job.py` — committed, 5 KB, attached 2026-12-27
