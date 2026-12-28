---
name: session-harvest
description: "Use when invoked as /session-harvest; when the user asks what is worth saving before compacting or ending a session ('harvest this session', 'anything dangling before I stop', 'is it safe to compact'); and in long or unattended work, after each finished batch, as a checkpoint: which plans has the work since made untrue ('checkpoint', 'are the plans still true'), and could a fresh session go on from the active plan alone. The close-out reviews the conversation and routes what a later session needs to plain files every agent reads: plans/*.md (per the plan-conveyor skill), the repo's AGENTS.md or docs, ~/.agents/AGENTS.md; never a harness's own memory store. Then it sweeps live state the conversation can't show: processes left running, unpushed commits, CI on what was pushed, work promised and never verified. Ends with a report that opens with what waits for the user, and a safe-to-compact verdict. Installs no hooks."
compatibility: Python 3.11+ (stdlib only) and git 2.36+. Reads Claude Code's transcript store; on another harness the transcript half is unavailable. Processes and sockets need ps and ss on Linux, PowerShell and netstat on Windows. gh is used when present. Network access only for git fetch to each repo's own upstream (--no-fetch to skip) and gh for CI and merged pull requests.
---

# Session harvest

Two jobs. **The checkpoint** is small and frequent: the plans say what is true now, so the next
session can go on when this one ends or dies. **The close-out** runs once, at the end: nothing worth
keeping is only in the conversation, and nothing is left dangling. Checkpoints kept up leave the
close-out little to capture.

It installs no hooks and runs on no schedule: the agent runs a checkpoint itself, as part of the
work. This file is all a run needs. [`references/judging.md`](references/judging.md) says what a
finding means when you are not sure of it, and [`references/rationale.md`](references/rationale.md)
why the skill is as it is.

## The checkpoint

After each finished batch of work, before a long wait, and before asking the user anything. **It is
for the session that comes after**, which has only the files. A compaction's summary keeps much of
this by itself; an ended session keeps none of it.

```shell
python3 ~/.agents/skills/session-harvest/scripts/checkpoint.py --since <the commit the batch began at>
```

1. **Correct the plans it lists.** The list is `plans.py check` of `plan-conveyor`: each open plan
   contradicted by something later than the plan's own last edit. A file it names was removed, a
   commit named it and left it alone, a branch it waits for was merged, or its status is no word the
   convention knows. Open the plan and what it names, and correct what is no longer true. **A plan
   that still holds needs no edit.** Plans that only name a file that changed are a number: `--all`
   lists them, each with its line and the size of the change. Without `--since` it covers everything
   since each plan's last edit: once a day, and a long list is a job of its own.
2. **Think of what it cannot see**: work that moved to another plan, a question the user has
   answered, an idea now partly built.
3. **Bring the active plan to where a fresh session could go on from it alone**: what is done, what
   is next and in which order, what is running and where, and what waits for the user. **Then what a
   compaction loses most**: findings that cost effort, a trap with the command that works instead,
   each rejected option with its reason, and the known limits of what was shipped.
4. **Test again what you believe is impossible**, before the plan says so: a tool that "does not
   work here", a way that failed once. Try its simplest form. A denied permission stands and is not
   tried around, but write down exactly what was denied: one refused command is not a whole tool. A
   wrong "can't" outlives every summary and every plan, because nobody tries again.
5. **Write down what the way of working cost**: a tool that misled, a check that came too late, a
   step done by hand twice. It goes where that method is improved (the repo's own list, or a plan
   filed for the repo that owns the tool), while the evidence is still at hand.

Commit the plans. No sweep and no report: a line to the user where one is due anyway.

**A long session saves before it is compacted, and does not hand over for its size.** Where
`parallel-agents-taudelta` is installed, run its `sessions.py wait --own` in the background: it ends
at 75% of the context. Then commit, run this checkpoint, start it again, and let the compaction
come.

**Loose ends, when you run the checkpoint as a batch ends:** `plans.py tags --tag DEFERRED` lists
what was put off. List the lines the batch added or touched by the file or tool each names, for
whoever drives the work to give away or strike.

**The script also cleans up after agents**, and its last line says what went: a worktree under
`.claude/worktrees` that is merged, squashed or not, clean, unlocked, used by nobody and a day old,
with its `worktree-*` branch. Don't ask the user first. What it names, `scripts/leftovers.py`
explains, each with the command that settles it, and among it any process whose session has ended.
Most often that is an ignored folder git has no copy of: look into it, and if a command makes it
again, add it to `.worktree-rebuildable` at the repo's root. **An agent's file worth keeping belongs
in a commit or a plan, never in an ignored folder.**

## What this skill reads, runs and writes

- **Reads**: Claude Code's transcripts, subagents' included, and background-job state under
  `~/.claude` (read-only, another harness has nothing there); git state of every repo the session
  touched; CI runs through `gh`; the process and listening-socket tables; both plans stores; the
  installed copy of a skill this session changed. The socket step checks whether credential-named
  files (`.env`, `.netrc`, …) **exist** under a directory a listener serves: names only, never
  contents. `plan-conveyor`'s config for its classification: `turns` **refuses** a transcript from
  another project unless its content may reach the repo the harvest writes to (a `public` root, the
  same client's root, anything on a corporate machine), so a client's or a private repo's words are
  never lifted into another repo's plans. Harvest from that project's own repo instead. An exported
  transcript named by path, outside `~/.claude/projects`, is the caller's explicit choice and is not
  filtered. `closing.py old` reads the names, sizes and dates in every session's scratch folder, and
  from each transcript whose folder it was; folders of sessions under a client's root it only
  counts. It also reads `references/leaves-behind.toml` of the skills installed beside this one and
  `.leaves-behind.toml` of the repo, and looks in the temp folder for the names they declare. Of a
  browser's profile among what it lists, `closing.py` counts the rows of saved logins and of visits
  synced from another browser, and reads no address, name or password.
- **Runs**: `git` (including `fetch` to each touched repo's own upstream unless `--no-fetch`, and
  `worktree remove` and `branch -D` for what `leftovers.py` removes), `claude agents --json`, `gh`
  when installed, `ps`/`ss` on Linux or PowerShell/`netstat` on Windows, and `plans.py` read-only:
  `check`, `absorb`, `where`, `repos`, and `scan` over the session's own commits to each public
  repo. Nothing through a shell. **It never installs, re-installs or removes a skill.**
- **Writes**: **`harvest.py` writes nothing.** `closing.py answer` writes a record under
  `~/.local/state/session-harvest/closings/`, and `closing.py apply` takes away the scratch, ignored
  and declared temp files answered for in it, and unasked what it can prove to be worth nothing:
  small ones to `held/` beside it for 14 days, the others at once. `checkpoint.py`, unless given
  `--keep`, and `leftovers.py --apply` delete this repo's finished agents' worktrees with their
  branches, by the proofs above, and add a line for each to
  `~/.local/state/session-harvest/leftovers.jsonl`. They read the working directory of every process
  they may, and from its environment the id of the session that started it, nothing else; on Windows
  both come out of the process's memory, since Windows offers no other way. They stop no process:
  that is proposed. The agent writes only where the next section allows.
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

## The close-out

**1. Look for what a later session needs.** Read the user's own words again, not a summary of them:

```shell
H=~/.agents/skills/session-harvest/scripts/harvest.py
python3 $H turns --expect '<a command this session ran>'   # their messages and answers, mid-turn ones too
```

What another session wrote, or the one that started this one (`task`), is not the user's word: never
record it as their decision.

For each candidate: _if this were lost, would a later session go wrong?_ If not, drop it. Go through
these by name, since they are what gets missed:

- **What the user decided or stated as a rule**, in their meaning, where the rule belongs.
- **What waits for the user**: each open question and choice. **A question for the user has one
  home**: the decision record where the repo keeps them, else the list of `sessions.py ask` where
  that skill is installed, else the plan. Everywhere else holds a pointer to it, not a second text.
- **What you found out or measured** and a later session would have to find out again: the result,
  and how you got it.
- **What you found wrong** in a tool, a skill or an instruction: filed as a plan for the repo that
  owns it, before the report. A finding that is only in the report is lost with it. When the user
  said to leave it, that means not mending it now: it is filed all the same.
- **What you promised and did not do**: do it now, or say that it is not done.
- **What you called green or verified**: from a run after the last edit, whose own exit code you
  saw? A pipe hides it. If not, run it again now.

**2. Put each where it is found.** Check first that it is true, and that it is not written already.

- **Work and its decisions** — the plan (`plan-conveyor`). Run the checkpoint above for the rest of
  the plans.
- **What changes how an agent works in this repo** — its `AGENTS.md`; reference and rationale go in
  `docs/` or `contributing/`.
- **A preference that holds across repos** — `~/.agents/AGENTS.md`, from a session in the repo that
  holds its source; otherwise a plan filed for that repo.
- **How the user works in general** (principles, practices, research, tool verdicts) — their
  knowledge base, where a skill for one is installed.
- **Another repo's** — `plans.py new <topic> --for <repo>`, committed in the store at once.

**There is no memory tier**: a harness's own memory store is never a destination, for anything.

**Before it goes into a public repo, reread what you quoted.** A scan for names lets through a
quote, a number or a story that gives a private project away. Write the meaning and the counts.

**3. Review what this session made outside the project**, while you still know what it was: scratch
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

**4. Look at what is still open or running.**

```shell
python3 ~/.agents/skills/session-harvest/scripts/leftovers.py --apply
python3 $H sweep
```

`leftovers.py` removes finished agents' worktrees, and names what it kept and any process of an
ended session, each with the command that settles it. Where `parallel-agents-taudelta` is installed,
run its `sessions.py tidy` too: it closes sessions that another one started and nobody will close
any more. What it names as still open goes to the next session that starts one in that repo, not to
the user.

`sweep` shows this session's rows in full and everybody else's as a count: uncommitted files,
unpushed commits, the plans its commits changed, CI, the plans stores, plans filed for this repo
since the session began, and a name scan of its commits to public repos. A row you are not sure of:
[`references/judging.md`](references/judging.md). These hold always:

- What may be another session's is reported, not touched, and never pushed along.
- Never propose removing something this session did not make.
- Stop what you started in the background and nobody needs. A server that stays: say what it serves
  and to whom.

**5. Report**, in bullets. Open with **what waits for the user**: each decision and each action only
they can take, with the file that holds it. Then what went wrong or is not verified, where
everything went (code, a plan here, a plan elsewhere), and last what is settled. A second report in
one session says only what changed. End with one line: "safe to compact", or "not yet: needs a
decision on X".

- **In a session the user opened**, add how to go on, as a block to paste: the plan to open, its
  next step, and what will be false within hours (a run in flight, a process left on), each with the
  command that checks it. The rest is in the plan; if it isn't, put it there.
- **Where the `parallel-agents-taudelta` skill is installed**, run its
  `sessions.py review
  --if-older-than 30` before the report. It says nothing unless a month has
  passed; what it proposes goes into the report.
- **In a session that another agent started**, the report is not this one: it is the last message to
  that session, in the form its brief asks for, ending in the list headed LEFT, and sent once.

## When the run itself went wrong

This skill was wrong, unclear, or lacks what the user asked for: file a plan for the repo that holds
its source, with what happened. Don't edit the installed copy.
