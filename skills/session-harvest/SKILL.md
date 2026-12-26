---
name: session-harvest
description: "Use when invoked as /session-harvest; when the user asks what is worth saving before compacting or ending a session ('harvest this session', 'anything dangling before I stop', 'is it safe to compact'); and in long or unattended work, after each finished batch, as a checkpoint: which plans has the work since made untrue ('checkpoint', 'are the plans still true'), and could a fresh session go on from the active plan alone. The close-out reviews the conversation and routes what a later session needs to plain files every agent reads: plans/*.md (per the plan-conveyor skill), the repo's AGENTS.md or docs, ~/.agents/AGENTS.md; never a harness's own memory store. Then it sweeps live state the conversation can't show: processes left running, unpushed commits, CI on what was pushed, work promised and never verified. Ends with a report, a safe-to-compact verdict and a next-session prompt. Installs no hooks."
compatibility: Python 3.11+ (stdlib only) and git 2.36+. Reads Claude Code's transcript store; on another harness the transcript half is unavailable. Processes and sockets need ps and ss on Linux, PowerShell and netstat on Windows. gh and docker are used when present. Network access only for git fetch to each repo's own upstream (--no-fetch to skip) and gh for CI and merged pull requests.
---

# Session harvest

Two jobs. **The checkpoint** is small and frequent: the plans say what is true now, so a compaction
or a dead session costs nothing. **The close-out** runs once, at the end: nothing worth keeping is
only in the conversation, and nothing is left dangling. Checkpoints kept up leave the close-out
little to capture.

Installing hooks, wiring `settings.json`, or running on any schedule is out of scope
([`references/rationale.md`](references/rationale.md)). The agent runs a checkpoint itself, as part
of the work.

**This file holds what every run needs. Each step's detail is a reference file: read it when you
reach that step and something in it applies, not before.**

## The checkpoint

After each finished batch of work, before a long wait, and before asking the user anything. In
unattended work nobody warns you of a compaction, so this is what survives it.

```shell
python3 ~/.agents/skills/session-harvest/scripts/checkpoint.py --since <the commit the batch began at>
```

1. **Correct the plans it lists.** It names each open plan contradicted by something later than the
   plan's own last edit: a file it names changed or went, a commit named it, a branch it waits for
   was merged, its status is no word `plan-conveyor` knows. Open the plan and what it names, and
   correct what is no longer true. A passing mention comes with the plan's line and the size of the
   change: judge by those. **A plan that still holds needs no edit.** Without `--since` it covers
   everything since each plan's last edit: once a day, and a long list is a job of its own.
2. **Think of what it cannot see**: work that moved to another plan, a question the user has
   answered, an idea now partly built.
3. **Bring the active plan to where a fresh session could go on from it alone**: what is done, what
   is next and in which order, what is running and where, and what waits for the user. **Then what a
   compaction loses most**: findings that cost effort, a trap with the command that works instead,
   each rejected option with its reason, and the known limits of what was shipped.
4. **Write down what the way of working cost**: a tool that misled, a check that came too late, a
   step done by hand twice. It goes where that method is improved (the repo's own list, or a plan
   filed for the repo that owns the tool), while the evidence is still at hand.

Commit the plans. No sweep and no report: a line to the user where one is due anyway.

**The script also cleans up after agents**, and its last line says what went: a worktree under
`.claude/worktrees` that is merged, squashed or not, clean, unlocked, used by nobody and a day old,
with its `worktree-*` branch. Don't ask the user first. What it names, `scripts/leftovers.py`
explains, each with the command that settles it, and among it any process whose session has ended.
Most often that is an ignored folder git has no copy of: look into it, and if a command makes it
again, add it to `.worktree-rebuildable` at the repo's root. **An agent's file worth keeping belongs
in a commit or a plan, never in an ignored folder.**

## What this skill reads, runs and writes

- **Reads**: Claude Code's transcripts and background-job state under `~/.claude` (read-only,
  another harness has nothing there); git state of every repo the session touched; CI runs through
  `gh`; the process and listening-socket tables; docker images; both plans stores; the installed
  skills hub and the source checkout `skills-state` resolves. The socket step checks whether
  credential-named files (`.env`, `.netrc`, …) **exist** under a directory a listener serves — names
  only, never contents. `plan-conveyor`'s config for its classification: `turns` **refuses** a
  transcript from another project unless its content may reach the repo the harvest writes to — a
  `public` root, the same client's root, anything on a corporate machine — so a client's or a
  private repo's words are never lifted into another repo's plans. Harvest from that project's own
  repo instead. An exported transcript named by path, outside `~/.claude/projects`, is the caller's
  explicit choice and is not filtered. `closing.py old` reads the names, sizes and dates in every
  session's scratch folder, and from each transcript whose folder it was; folders of sessions under
  a client's root it only counts. It also reads `references/leaves-behind.toml` of the skills
  installed beside this one and `.leaves-behind.toml` of the repo, and looks in the temp folder for
  the names they declare.
- **Runs**: `git` (including `fetch` to each touched repo's own upstream unless `--no-fetch`, and
  `worktree remove` and `branch -D` for what `leftovers.py` removes), `claude agents --json`, `gh`
  and `docker` when installed, `ps`/`ss` on Linux or PowerShell/`netstat` on Windows, and `plans.py`
  read-only: `absorb`, `where`, `repos`, and `scan` over the session's own commits to each public
  repo. Nothing through a shell. **It never installs, re-installs or removes a skill**:
  `skills-state` compares the installed copy with its source and reports the difference, and
  deploying a fix is `skill-authoring-taudelta`'s sequence, not this skill's.
- **Writes**: **`harvest.py` writes nothing.** `closing.py answer` writes a record under
  `~/.local/state/session-harvest/closings/`, and `closing.py apply` takes away the scratch, ignored
  and declared temp files answered for in it, and unasked what it can prove to be worth nothing:
  small ones to `held/` beside it for 14 days, the others at once. `checkpoint.py`, unless given
  `--keep`, and `leftovers.py --apply` delete this repo's finished agents' worktrees with their
  branches, by the proofs above, and add a line for each to
  `~/.local/state/session-harvest/leftovers.jsonl`. They read the working directory of every process
  they may, and from its environment the id of the session that started it, nothing else; on Windows
  both come out of the process's memory, since Windows offers no other way. They stop no process.
  The procedure writes, through the agent, only inside the set stated under "What a harvest may
  write" — the session repo, its `plans/`, and the plans store through `plan-conveyor`. **It never
  edits, moves or deletes a plan somebody else filed for a different repo**; evidence for one is
  filed as a new plan that names it. Never a deployed instructions file, never an installed skill
  copy, never another repo's tree. Killing an orphaned process the sweep found is the one non-file
  side effect, and it is proposed, not done.
- **Network**: `git fetch` and `gh` only, to the repos' own remotes. Nothing is sent anywhere; every
  report goes to stdout.

## What a harvest may write

Three places and nothing else: the repo the session is running in (ordinary edits and commits), that
repo's `plans/` through `plan-conveyor`, and the plans store through `plan-conveyor` — new plans,
including plans filed `--for` another repo, and corrections to plans this session wrote there. A
plan somebody else filed for a different repo is read, cited and never edited. Outside it: a
deployed instructions file, an installed skill copy, any other repo's working tree, and the sources
of a generated `~/.agents/AGENTS.md` when they live in a repo the session is not in. A candidate for
any of those is filed as a plan for the repo that owns it.

## The close-out's script

`scripts/harvest.py` carries every mechanical step of it. **Run it rather than composing the
commands by hand.** Every subcommand is read-only and takes `--json`.

```shell
H=~/.agents/skills/session-harvest/scripts/harvest.py   # or <checkout>/skills/session-harvest/scripts/harvest.py
python3 $H boundary                                     # step 0, first command of the run
python3 $H transcript --expect '<a command this session ran>'
python3 $H turns                                        # step 4
python3 $H skills-state                                 # step 0
python3 $H sweep --boundary <instant>                   # step 5
python3 $H claims --until <instant>                     # audit only
python3 $H filed --until <instant>                      # step 8
```

How each resolves the transcript, the window and the checkout, for when one of them prints something
you don't expect: [`references/script.md`](references/script.md).

## The close-out

**0. Take the boundary, then check this copy is current.** `boundary` first, and keep the value.
Then `skills-state`. If the installed copy matches and nothing moved since the session started, say
so in one line. **On any difference, or a `SKILL.md` that moved**, read
[`references/installed-copy.md`](references/installed-copy.md): a difference has four causes, and
only one is a stale install. A harvest reports install state and never deploys.

**1–3. Keep what a later session would need.** For each candidate: _if this were lost, would a
future session go wrong?_ If not, drop it. Check a convention is true before recording it. Then
route it:

- **Work and its decisions** — the plan (`plan-conveyor`). Run the checkpoint above for the rest of
  the plans.
- **What changes how an agent works in this repo** — its `AGENTS.md`; reference and rationale go in
  `docs/` or `contributing/`.
- **A preference that holds across repos** — `~/.agents/AGENTS.md`, from a session in the repo that
  holds its source; otherwise a plan filed for that repo.
- **How the user works in general** (principles, practices, research, tool verdicts) — their
  knowledge base, where a skill for one is installed.
- **Another repo's** — `plans.py new <topic> --for <repo>`, committed in the store at once.
- **Already written** — skip.

**There is no memory tier**: a harness's own memory store is never a destination, for anything. A
toss-up, a rule that was broken, or a destination being restructured:
[`references/capturing.md`](references/capturing.md).

**4. Look for loose ends.** `turns` prints every user turn, mid-turn message and question answer.
Read those, not a summary of them, and confirm with `transcript --expect` that the transcript is
yours.

**5. Review what this session made outside the project**, while you still know what it was: scratch
files, its subagents' too, and ignored files in its worktree.

```shell
C=~/.agents/skills/session-harvest/scripts/closing.py
python3 $C list
python3 $C answer "keep map.png -> docs/map.png: the plan shows it" "drop *: one-off probes, results in plans/x.md"
python3 $C apply
```

- **Look for what is worth keeping first**: a finding no plan has, a script the next session would
  write again, a picture or a measurement a plan points to. Move it to its place and commit it: the
  plan's attachments (`plan-conveyor`), the repo's `scripts/` or `docs/`, the user's vault. Then one
  `drop *` with an honest reason covers the rest. No line for each file. `list` shows a large or
  mixed folder one level deeper; `keep tries/map.png -> …` takes one thing out of it.
- **`ask` is for what a person has to judge.** It stays where it is, so move one out of a worktree
  to the scratch folder first. Name it in the report.
- **A session that another agent started stops after `answer`**: `sessions.py close` does the rest.
- **`temp/…` entries are what a skill or the repo declares its commands leave in the temp folder.**
  Another session may have made one, so `drop *` leaves them out: name them
  (`drop temp/page-check-*: <why>`), or `ask`. When a command of this repo leaves something there,
  first make it stop; only if it can't, declare it in `.leaves-behind.toml` (`closing.py --help` has
  the form).
- Not at a checkpoint: work in progress still needs its files.
- `dropped <word>` finds a thing again; small ones can be brought back for 14 days.
- Without Python: list the scratch folder, move what is worth keeping, write down what the rest was,
  and delete only then.

`closing.py old` lists the scratch folders that sessions left without a review, and counts what is
declared. Those are for the user to decide on: look into them and propose. After their yes, `answer`
and `apply` take `--folder <path>` for a folder and `--declared` for the rest.

**Then sweep live state.** First
`python3 ~/.agents/skills/session-harvest/scripts/leftovers.py --apply`: it removes finished agents'
worktrees and names what it kept and any process of an ended session, each with the command that
settles it. Where `parallel-agents-taudelta` is installed, run its `sessions.py tidy` too: it closes
sessions that another one started and nobody will close any more. What it names as still open goes
to the next session that starts one in that repo, not to the user. Then
`sweep --boundary <instant>`, even when the session felt tidy. Before judging a row you are not sure
of, read [`references/sweep.md`](references/sweep.md). These hold whether or not you do:

- A listening server: what it serves and to whom is the finding, not that it runs.
- Never propose removing an artifact the session did not create.
- A green gate run through a pipe is unverified: re-run it unpiped before repeating the claim.
- Check CI for anything pushed. A green local gate is not a green run.
- Work promised and never verified is either done now or retracted.
- A row that looks like someone else's may be a parallel session's: report it, don't touch it.

**8. Report.** `filed --until <instant>`, then [`references/reporting.md`](references/reporting.md).
Bullets, never prose. Open with where everything went (code, a plan here, a plan elsewhere, only in
this conversation), then least urgent to most, and end with one line: "safe to compact" or "not yet
— needs a decision on X".

**9. Print the next-session prompt**, every time, as a paste-ready block at most five items long,
holding only what `plans.py absorb`, `plans.py list` and `git status` won't show
([`references/reporting.md`](references/reporting.md)).

## Only when asked, or when something went wrong

- **Audit the session's rule adherence** — when the user asks, or you see you broke a rule
  repeatedly: [`references/adherence.md`](references/adherence.md).
- **6–7. Improve this skill** — when the run hit real friction: it was wrong or ambiguous, the user
  corrected it, or the user asked for behavior it lacks. Not otherwise:
  [`references/improving.md`](references/improving.md).

## Full rationale

[`references/rationale.md`](references/rationale.md) has the prior-art survey and the reasoning
behind the self-update mechanism and the split into a short core and references.
