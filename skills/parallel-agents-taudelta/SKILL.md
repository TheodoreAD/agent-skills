---
name: parallel-agents-taudelta
description: "Use when about to start a subagent or several agents at once in Claude Code, or when splitting a job between them: whether to do it yourself, use a subagent or leave it to a separate session, which model and effort to give it, what to write in its prompt, how many to run at once, how to keep agents that edit the same repo apart with git worktrees, how to merge the branches they made, how to run one job across several repos, what to do when the work needs a change in another repo, how to start, show, close or reopen the sessions that do it, and how to hand a job over to a new session that goes on alone. Also when a subagent came back with the wrong thing or missed what you know, when agents overwrote each other's files or their branches conflict, when a worktree is missing recent commits, or when subagents burn too many tokens."
compatibility: Claude Code (its Agent tool, worktree isolation and subagent settings). Needs git 2.38 or later for the merge preflight. scripts/sessions.py is optional and needs Python 3.11+; its commands for sessions also need the Herdr desktop app with herdr-core (hc).
---

# Working with several agents

For Claude Code only, for now. Where a repo has its own rules for this (its gate, its merge command,
its shared lists), those win. The evidence behind each rule is in
[`references/rationale.md`](references/rationale.md).

"The driver" is the session that starts the agents. It decides what runs, writes the briefs, merges,
runs the full gate, pushes and keeps the plan.

## Every agent stays in its repo

**You work at the root of one repo, like a person who opened a terminal there**: its environment
active, its own commands by their plain names, no change of directory. Another repo's files are
yours to read and not to change: no edit, no commit, no task run there from here.

**When your work needs a change in another repo, get on with it the normal way**, without asking
whether you may:

1. File a plan for that repo (`plan-conveyor`: `new <topic> --for <repo>`), and commit it.
2. Start or reuse a session there with that plan as its brief: "Across repos" and "Sessions you
   start". Say so in one line: "I filed a plan for `<repo>` and started a session there with it."
3. Go on with what does not wait for it.

- **An idea or a bug found in passing is only filed.** A session starts when the work at hand needs
  the change, or the user asked for it.
- **No room under the limits?** The plan stays filed. Run `room` again before your last report, and
  name in it what still waits.
- **Somebody started you?** File the plan and tell your driver, who starts the session, so that the
  job keeps one list. A session that was handed its job starts it itself.
- **The user may still have you change another repo.** It takes their own request for that change;
  never propose it. Then make exactly that change, by that repo's rules and gate, commit only your
  own lines, and report the repo and the commit.
- **Never across the border of a client's root**, in either direction: no plan, brief or session.

## Two ways to use another session

| Way              | Command    | Who owns the job              | Who asks the user          | Who closes it                                         |
| ---------------- | ---------- | ----------------------------- | -------------------------- | ----------------------------------------------------- |
| **Drive it**     | `start`    | You: you wait for its result  | You, for all your sessions | You                                                   |
| **Hand it over** | `handover` | The new session, from then on | The new session            | `tidy`, once it is done and the user has read its end |

"Hand this over", "let it take over", "offload this to a session" mean the second, unless the user
wants the result back from you. If their words fit both, take the first: it can be handed over later
and the other way round cannot. See "Handing a job over".

## What this skill reads, runs and writes

- **Reads**: with `scripts/sessions.py`, the lists of Claude Code sessions and of Herdr's spaces and
  terminals, the transcripts of this session and of those it started, the headers of the installed
  skills, the small records of this project's subagents, and those of every running session with the
  last line of each transcript, and what this machine's status line wrote to
  `~/.cache/claude-status/` about usage and contexts, where it does. For a question that points to a
  decision record, that record. Its limits and the folders a started session may write to come from
  `~/.config/parallel-agents-taudelta/config.toml`, and the client roots from `plan-conveyor`'s
  config, where those exist. Otherwise only what the work needs.
- **Runs**: `claude`, `herdr-app`, `hc` and `git` in that script, the repo's own setup command in a
  worktree it makes (`uv run inv dev-env.setup` or `uv sync`), the clean-up script of
  `session-harvest` where that skill is installed beside this one, and `git` where the steps below
  say so.
- **Writes**: under `~/.local/state/parallel-agents-taudelta/`, one small record per session it
  starts (who started it, on which model, how that did and what it left undone), the settings it
  starts with, and one record per question for the user (its choices, what it holds up, the answer).
  `start` and `handover` make a worktree and a branch in the repo they are given. `start`,
  `handover`, `reopen` and `show` open tabs in the Herdr window. `close` ends a session it started,
  and removes its tab, worktree and branch once its checks pass. `tidy`, which `start`, `handover`,
  `close` and `finish` run too, does the same to sessions that another one started with this script
  and nobody closes any more. `close` and `finish` also have `session-harvest` remove other agents'
  worktrees in that repo that are provably of no use, which it logs. Sessions and agents write in
  their own repos and worktrees.
- **Network**: none of its own; `git fetch` and the setup command use it.

## One driver at a time

Two ways of driving agents in one conversation start work twice, close each other's sessions and
give the user two lists. Other ones are Herdr's own `herdr` and `herdr-core` skills, the skills of
Orca, firstmate, Gas Town, Agent Orchestrator and the like, and Claude Code's agent teams and
workflows.

**Before the first agent or session of a job, run `sessions.py rivals`.** It looks at what was
loaded in this conversation, who opened this session and what is installed.

- **It exits 1, or you know of another one at work here** (a workflow is running, the user named
  another tool): start nothing. Ask the user which one drives. If it is this one, don't use the
  other again in this conversation, and pass `--sole-driver` to `start`, which refuses otherwise.
- **Another tool started this session as its worker**: that tool drives. Follow its rules and leave
  this skill's sessions alone.
- **Only installed**: go on, and don't load it.
- **A repo's own skill for parallel work in that repo** adds to this one, and its rules win there.
- `hc` and `herdr-app` commands are not a second driver, and neither is a review skill that starts
  its own readers.

## Who does the work

| Choice                   | When                                                                                       | What you get back        |
| ------------------------ | ------------------------------------------------------------------------------------------ | ------------------------ |
| **Yourself**             | A few steps, or you need to see the details                                                | Everything               |
| **A subagent**           | Laborious work in this repo whose details would fill your context; only the result matters | Its report               |
| **A session over there** | Work that belongs to another repo                                                          | Commits, and a plan file |

A subagent sent into another repo works under **this** repo's instructions, not that one's. That is
why another repo's work goes to a session there: see "Across repos".

## Which model and effort

Four choices, cheapest first, for a subagent and for a session alike. **Take the first row that fits
the task**, on every start: the task decides, not the job it belongs to. And if a command can answer
it, use no agent.

| Choice               | For                                                                                              | Never for                        |
| -------------------- | ------------------------------------------------------------------------------------------------ | -------------------------------- |
| **Haiku on medium**  | A short look-up that edits nothing and is easy to check: find files, count, read one page or log | Edits, or a job of many steps    |
| **Sonnet on medium** | The default: work with a clear brief, edits and tests included                                   | Settling what nobody has decided |
| **Opus on medium**   | Design, a hard merge, a review against decisions, or what Sonnet got wrong                       | Work Sonnet does as well         |
| **Opus on xhigh**    | Work with a high chance of failure, work that cannot be undone, or when medium fell short        | A first try at ordinary work     |

- **Prefer many agents of the first row to one of the second** where a job splits into look-ups that
  fit it: one Haiku agent for each part, with `model: "haiku"` in the call. In another harness the
  first row is the cheapest model it offers. "Several at once" has the conditions.
- **Fell short? Move one row down**, with what went wrong in the new brief. Look at the brief first:
  a missing file or an unclear goal is not fixed by a stronger model.
- **Opus on `xhigh` is for the rare case**, at nearly twice the price of medium. It improves the
  odds a little and makes nothing safe: before a step that cannot be undone, have a fresh agent on
  Opus on medium check the work too.
- **Use nothing else on your own.** If the user names another choice, theirs wins
  (`start --user-choice`). `max`, `ultra` and `ultracode` are never used.
- **A subagent: leave `model` and `effort` out of the call** for the default. This author's is
  Sonnet on medium, set with `CLAUDE_CODE_SUBAGENT_MODEL` and `CLAUDE_CODE_SUBAGENT_EFFORT` in the
  `env` of `~/.claude/settings.json`. Where neither is set, a subagent inherits the session's model,
  so an Opus session starts Opus subagents: pass `model: "sonnet"` there.
- **A session: choose for its job**, never copied from your own. `scripts/sessions.py start` takes
  only these four, and asks for a reason for Opus.
- **Choose at the start, never in the middle.** A model that takes over a conversation reads all of
  it again at full price. For another model, start another agent with a new brief.

Say in the plan or the report when a task got anything but Sonnet on medium, why, and whether it was
enough. **`sessions.py usage`** counts what this project's agents really got and marks what is not
one of the four: run it at the end of a long job, and correct the brief or the rule it came from.

## The brief

The brief is all the agent has. It does not see this conversation, the files you read or the skills
you loaded. State, in this order:

1. **The goal in the user's words**, quoted, and what is out of scope.
2. **Where it works**: the folder, the branch, and what to merge first (see "Worktrees").
3. **What to read first**, by path, and which skills to load, by name. A general-purpose agent loads
   the repo's and the user's instruction files; the built-in Explore, Plan and web-fetch agents load
   none, so restate the rules that matter to them.
4. **Numbered deliverables**, each with the check that proves it. Add one check of the whole result,
   done the way its user would: "install it into an empty home by following the docs".
5. **The limits**, from the list below.
6. **The report**: a word limit, then what was done, what was run and what it said, what is not
   done, and the folder and branch. Not a retelling of the diff.
7. **Leave to disagree**: where the request doesn't fit, say so and propose something better. For an
   open question, take the choice that is easiest to undo and report it as open.

**Try every command in it, and look up every fact, before you send it.** Take a list of files from
`git diff --stat`, not from memory. The agent believes the brief over what it sees.

Paste the limits that apply:

- "Do the work yourself. Start no agents of your own." Without this line they do.
- "Work only in `<folder>`. In the main checkout only read git: `log`, `show`, `diff`, and
  `git --no-optional-locks status`."
- "Commit small, one concern each, by path. No `git add -A`, no `git stash`, no push."
- "Check with `<the repo's command for changed files>`. Never the full suite, and one heavy command
  at a time." The full gate is the driver's.
- "Scratch files go in `<scratch folder>/<your own subfolder>`. Give every script a timeout and a
  cap on size."
- "Delete no scratch files. Name in your report the ones worth keeping, with the reason." You review
  them all when you close, and by then you may have needed one.
- "Delete nothing you did not create, and stop no process you did not start."
- For the built-in Explore, Plan and web-fetch agents, which load no instructions, and for
  claude-code-guide: "Read files with Read, Grep and Glob, not through the shell. One command per
  call, no change of directory, and no cutting output short with `head` or `tail`."
- For research: "clone sources and search them locally; fetch a page only where there is no
  repository" (the `research-library` skill, where installed).

## Several at once

- **Cheap agents: as many as the job has parts.** Cheap means the first row's model, and all of
  this:
  - It only reads. The one thing it writes is its findings, in a file of its own.
  - No part waits for another part's answer.
  - You can check an answer without doing the work again: it names the file and line, or the count.
  - One agent or a script puts the files together, and you read that. Twenty reports in your context
    cost more than the twenty agents.

  **Start with eight at most and check two of the answers yourself**, then start the rest. More
  agents of one model with the same brief are no second opinion: they miss the same things. **Give
  each a different, narrow question.** They find what they are told to look for and little else, so
  a gap in the questions stays a gap however many you run.

  **A review by Haiku is a first pass**: with a checklist it finds most faults, and some of what it
  objects to is wrong. Have a stronger model check its objections before anybody acts on them.
- **Expensive agents: four for each driver, eight on the whole machine.** Expensive is every other
  model, and any agent that edits or runs tests, whatever its model: it costs processor time and a
  merge. A limit is on how many run at once, not on the total. Messaging a finished agent starts it
  again, so it counts.
- **Run `sessions.py room` before you start expensive ones.** It counts what really runs, in every
  session on the machine, says whose it is and how many more may start, and exits 1 when none may.
  Then wait for one to end or do the work yourself; don't move work to a cheap model to get past the
  limit. If it cannot tell (exit 3), go by your own four. The user's word changes the limits, and
  the config file keeps them.
- **From 75% of the 5-hour window start nothing large; at 95% have every session save** (commit,
  next step in its plan, stop) **and wake them after the reset. Have a session save its plan at 85%
  of its context**, yourself included. `room` shows both; `sessions.py watch`, in the background,
  ends when a mark is reached and says which (`--reset`: only at the reset). Both read
  `~/.cache/claude-status/<session_id>.json`, which a status line command has to write: the JSON it
  gets on standard input.
- **Split by files.** No two running agents edit the same file. Work that needs the same file goes
  to one agent, or one after the other.
- **A list that every branch adds to will conflict every time.** Turn it into a folder with one file
  per entry before running a batch over it.
- **One writer in the checkout.** Agents that only read need no isolation. As soon as two write, or
  one writes while you do, each agent that writes gets its own worktree.
- **Don't ask for progress.** You are told when an agent finishes, and each check costs context.
- **A longer job keeps its state in a plan file**, not in chat: `## Progress` updated as it works,
  `## Handoff` for what it needs or leaves. One writer per plan file. The test is whether a fresh
  session could carry on from the file alone.
- **The machine is shared.** Several full test runs at once starve every session on it, and then
  gates fail for reasons outside the change. The driver says whose turn it is. A gate that failed
  while others ran is run again alone before anything is changed.

## Worktrees

Pass `isolation: "worktree"` to the Agent tool.

- **It starts from the default branch on the remote, not from your work.** Your unpushed commits are
  missing, and so is `develop` in a repo that uses gitflow. Commit first, then make the brief's
  first step `git merge <your branch>`. The setting `worktree.baseRef: "head"` starts from your
  current commit instead. Uncommitted changes never arrive either way.
- **An agent started from another agent's unmerged branch counts that branch's files as its own
  changes**, and tests them. Start it after the merge, or tell it to merge main the moment the
  branch lands.
- **Ignored files are missing**: the virtual environment, `.env`, downloaded tools. In Python, a
  project installed as editable in the main checkout's environment is imported from there, so
  without its own environment the worktree's tests check the wrong code. Name the setup command in
  the brief, or list the files in `.worktreeinclude`.
- **Stashes, branches, git config and hooks are shared** with the main checkout. One agent's stash
  shows up in another's list, and a branch can be checked out in only one place.
- **A worktree with commits or changes stays behind** when the agent finishes. **The flows remove
  it, without asking the user**: `sessions.py close` and `finish`, and the checkpoint of
  `session-harvest`, take away one that is merged, clean, unlocked, used by nobody and a day old.
  They name what they keep, with the reason. Settle that, and never go around it with `--force`.
  Without `session-harvest`, list them with `git worktree list` after the merges and remove by the
  same rule. **What an agent leaves in an ignored folder can go with it**, so have it commit or
  report what is worth keeping.

## Merging what they made

One merger, one branch at a time:

1. **Read the diff**, not the report.
2. **Look for conflicts without touching the checkout**:
   `git merge-tree --write-tree --name-only <base> <branch>` exits 1 and names the files.
3. **Merge, then run the related tests on the merged result, once.** Two branches can each pass and
   fail together.
4. **If it is red, run the failed test alone and fix it** before the next merge. Not the whole suite
   again.
5. **Run the full gate once, after the last merge** and before the push.

For Python, the `python-testing-conventions-taudelta` skill, where installed, says what each run
holds.

Regenerate generated files instead of merging them by hand. When the same thing breaks a merge
twice, make it a check in that repo.

**In a repo with pull requests, keep one open at a time.** The next piece waits for the merge, or is
stacked on the first; it is not opened beside it.

## Across repos

From one job over four repos, finished and reviewed on 2026-12-22.

1. **Write the contract first**, as one file in the driver's repo with a version number. Only the
   driver changes it. It holds:
   - who provides what, who uses it, and the order
   - exact names, flags, formats and exit codes, marked as existing or new
   - how one side finds the other, and what it does when the other is missing or fails
   - what must work without anybody editing the result by hand
   - which version or commit the users build on, and who may release
   - the check that proves the sides fit, the ways it should fail included
2. **File one brief per repo**: that repo's part, plus the contract's path and version. Point to the
   contract, don't copy it, so a change is made once. With `plan-conveyor` a brief is
   `new <topic> --for <repo>`; the session there may absorb it into its own repo, after which the
   driver can no longer edit it.
3. **One session per repo**, working by that repo's rules. Reuse one that is in that repo, idle and
   on this subject, or start one in a worktree: see "Sessions you start". Never send work to a
   session the user is typing in.
   - Tell it that the user asked for the work, where its brief is, to keep progress in its own plan
     file, and to message you when a piece is on the remote or it is stuck. Ask for the plan's first
     entry before its first commit: a plan nobody asked about stayed empty.
   - **Its questions come to you, not to the user**, so no `AskUserQuestion` in its brief. Answer
     from the contract, the plans and what the user has said. Put what only the user can decide to
     them yourself (see "Questions for the user") and pass on their words. Your answer is never
     their approval.
   - A question about files that another session left goes to that session. If it has closed, read
     its plan and `git log`; if they don't say, leave the files alone and report them.
   - It edits in its own worktree. Name the base where it is not the default branch
     (`--base origin/develop`).
   - Don't check on it. An idle notice (`notify_when_idle`) comes at every pause, also while it
     waits for its own tests, so it is only a safety net for a session that never writes.
4. **Both sides can build at once** when the contract fixes the names and exit codes: the user of an
   interface builds against a fake. The provider still merges first, starting with the piece the
   joint check needs first.
5. **When the contract changes**, raise its version and tell every session it affects what changed.
   A session that needs a change asks for it and does not work around it.
6. **The driver runs the joint check** and reads the changes themselves. It finds what no session's
   own tests can.
   - Run the second round too, such as the next release after the first one.
   - Make each failure happen once, and follow the printed way out of it word for word. Reading it
     does not show that it is wrong.
   - Read a document that moved to another repo as that repo's reader. Its gate does not see a
     sentence that is no longer true there.
   - Each problem goes back to the session that owns it, as the exact output and the behaviour you
     want, not as a fix.

## Sessions you start

The user watches their sessions in Herdr. Three things are true of every session you start: they can
see it from its first second, it is gone from their list once you have what you need, and what it
left undone is written down where somebody will find it. **Cleaning up is your job, not theirs: the
user never closes what they did not open.** What they opened themselves stays until they are done
with it, and no command here touches it.

`python3 <skill>/scripts/sessions.py <command>`; `--help` has the details.

1. **`start <name> --title "<plain words>" --folder <repo> --model … --effort … --worktree
   --task-file <brief>`**
   opens it in a tab of its own, in that repo's space, without moving the user's view. The name is
   its address; the title is what the user reads on the tab: two or three words, 14 letters if
   possible, 24 at most. The thing first, then what is special about it (`Slow harbours`, not
   `Make the import survive slow harbours`); no project, article or verb. It tells the session who
   started it.
   - **The place is ready before the session is**: a worktree from `--base`, the repo's setup
     command run in it, the project's environment active. If the setup fails, the session is told to
     see to it.
   - **Its file tools refuse to write outside its worktree**, apart from the plans store and the
     folders under `writable` in the config's `[start]` table. Shell commands are not covered, so
     the rule above still counts. The user can open one more folder in it with `/add-dir`. It
     refuses an expensive one when `room` finds no place. **If your own session is called "Main",
     write to it first**: nobody can message a session of that name until it has written to them.
2. **`read <name>`** prints its last reply, and the mark that says you read it.
3. **`close <name> --read <mark> --verdict enough|fell-short|more-than-needed`** as soon as you have
   its result and no question left, with `--left "<what>: <file>"` for each thing it leaves undone,
   or `--nothing-left`. It ends the session and removes the tab, the worktree and the branch. The
   conversation stays on disk. The verdict is on its model and effort: be honest, the choices above
   are revised from it.
   - **The session closes itself out first**, because only it knows what it skipped, and nobody asks
     it later. `start` tells it to: run `session-harvest`, put what is open into a plan, and end
     with a list headed LEFT. No such list in its last reply? Ask for it before you close.
   - **It reviews what it made outside its repo** (scratch files, ignored files): keep or drop, with
     a reason, by the `closing.py` of `session-harvest`. `close` refuses before that, and then takes
     away what was answered for. A session that cannot answer any more: `--unreviewed "<why>"`,
     which leaves the files. "stays" in its output is something a person has to judge: report it.
   - Open the files it names. A left item that is only in its reply is lost with it.
   - Does it work in a clone of its own? Name that folder with `--clone` at the start. `close`
     checks it for work that is nowhere else and leaves it in place.
   - It refuses, and says why, while the session works, has said more, holds work that is nowhere
     else, or when the user typed into it, pinned it or is looking at it. Settle the reason. Don't
     go around it with `hc kill`, `claude rm` or `git worktree remove --force`.
   - **Ignored files hold it open too**, unless the main checkout has the same one or a command
     makes it again. Name such a folder in `.worktree-rebuildable` at the root of that repo, on its
     default branch, once you know what writes it (`site`, `.cache`). Never name one that can hold
     notes, settings or a key.
   - **The user typed into it? It is still yours to close.** Read what they asked, and see that it
     is done. Once they have seen the answer and half an hour has passed, close it with
     `--answered "<what they asked, and how it ended>"`. Leave it open only when they say so.
4. **`reopen <name>`** brings the conversation back when a question turns up later.
5. **`finish` before your last report.** It refuses while a session of this job is open. Close it,
   or `--leave <name>="<the user's words>"` when they asked to keep it, or `--later <name>` when
   they typed into it and have yet to see the answer. It prints everything the job leaves: put that
   in the report, what the user must decide first. Then run `session-harvest` on yourself if the job
   was long, and say whether your own tab can be closed.
6. **What nobody closes closes itself.** `start`, `handover`, `close` and `finish` also look at what
   other sessions started, and `tidy` does only that. They close a session whose starter has ended,
   finished with `--later`, or not come back for a day, and one that was handed its job and is done.
   The checks are those of `close`, its last reply must end with the LEFT list, and what the user
   may want to read there waits until they have seen it.
   - **"tidied" lines go into your report**, with what was left: nobody else has told the user.
   - **"still open" lines**: settle the reason if you can do it from here: `read` it, save its work
     through a session in that repo, `close` it. Otherwise report it.
7. **`tree`** shows who started whom in every job that is not finished, from any session, with what
   each one left. Use it when the user asks what is still running or what a job came to.

### Handing a job over

`handover <name> --title "<plain words>" --folder <repo> --model … --effort … --worktree --file <handover>`

1. **Settle first what only this session or the user can settle**: every open choice, and what only
   the user knows, while they are here.
2. **Write the handover into a plan, and commit it**, because this conversation is not there to ask:
   - the user's request, word for word, and what they decided since
   - what exists, by path, and what was measured or tried, failures included
   - what is done, what is next, and what is not to be touched
   - the limits: who else works there, what must keep running

   Say what you looked up and what you only think.
3. **Commit and push your own work**, or name in the handover what is left and where.
4. **`--take <name>`** for each session of yours that belongs to the job. The others are yours to
   close.
5. **Tell the user where it runs, and stop.** Don't wait for it, check on it or go on with its work.
   It isn't in your `list` or `finish`. `tree` shows it as "handed over" while it runs.

The new session gets the path of this conversation too, to search when the handover leaves something
out. **It ends its last reply with the LEFT list only when the whole job is done**: `tidy` then
closes it, an hour or more after that and once the user has read it. `close --user-asked` closes it
sooner, on their word.

**Close or clear?** A session you started is closed, never cleared: its conversation can be
reopened, and a cleared one is an empty tab that still has to be closed. `/clear` is for the user's
own tab, when they go on with something else in the same repo.

Tell the user in one line what you started, on which model, and what you closed.

A session started with `claude --bg` has no tab; `show` gives it one. Without Herdr, start sessions
that way and tell the user that `claude agents` lists them.

## Questions for the user

**Ask less.** Sort each question first, your own and those your sessions send:

- **Cheap to undo, and one choice is clearly better:** take it. List it in your report under
  "Decided for you", with how to undo it.
- **Nothing waits for it:** it goes in the plan, or in `close --left`. It is not a question yet.
- **Work stands still, or the choice cannot be undone, costs money, publishes something, or is a
  matter of taste:** ask.

**One session asks: the driver.** While sessions work for you, don't use `AskUserQuestion`: an open
dialog may keep their messages from you. Use the list instead, and go on working:

1. **`ask "<question>" --title "<a few words>" --choice … --choice … --recommend <n> --blocks "<work>" --otherwise "<what
   happens without an answer>"`**,
   with `--asked-by <session>` when you pass one on and `--file` for the details. Write it for
   somebody who has read nothing else. The title is all that a sidebar shows of it: say what it is
   about (`Port of the server`), not that it is a question. Join questions that belong together.
2. **End every reply with the ones still open** (`questions --mine`), the ones that hold up work
   first. The user may answer any of them in any order, in their own words.
3. **`settle <id> --answer "<their words>"`** as the first thing when the answer comes, then tell
   the session that waits. `--filed <plan>` when it can wait after all, `--moot <why>` when nobody
   has to answer it any more. `finish` refuses while one of yours is open.

**In a project that keeps decision records** (`docs/decisions/<number>.md`), the question goes there
first, so that it has one text and one answer. `ask --decision <record>` then puts only a pointer on
the list, with `--title` and `--blocks` as above. It leaves the list by itself once the record is
answered, put off or withdrawn, so there is nothing to `settle`.

With no session at work, `AskUserQuestion` is the better way: it is loud, and nothing else waits.

**`questions`** lists what waits for the user over every session, also from sessions that have
ended. Any session can `settle` those.

## Keep this current

When an agent goes wrong in a way this didn't prevent, or the user corrects how agents were used,
add the rule in the skill's source repo, with its date in `references/rationale.md`. What is true of
one repo only goes in that repo.
