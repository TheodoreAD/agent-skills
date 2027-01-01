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

**Every step reads again all that you hold, so open a page only when you are about to do its task.**
A driver that took over reads its handover, runs `job`, and reads nothing else to get an overview.

| About to                                       | Read first                                                 |
| ---------------------------------------------- | ---------------------------------------------------------- |
| **Write a brief**, or start many cheap agents  | [`references/briefs.md`](references/briefs.md)             |
| **Let an agent write**, or merge what one made | [`references/worktrees.md`](references/worktrees.md)       |
| **Run one job across several repos**           | [`references/across-repos.md`](references/across-repos.md) |
| **Hand a job over**, or your driving of one    | [`references/handing-over.md`](references/handing-over.md) |

## Every agent stays in its repo

**You work at the root of one repo, like a person who opened a terminal there**: its environment
active, its own commands by their plain names, no change of directory. Another repo's files are
yours to read and not to change: no edit, no commit, no task run there from here.

**When your work needs a change in another repo, get on with it the normal way**, without asking
whether you may:

1. File a plan for that repo (`plan-conveyor`: `new <topic> --for <repo>`), and commit it.
2. Start or reuse a session there with that plan as its brief: "Sessions you start". Say so in one
   line: "I filed a plan for `<repo>` and started a session there with it."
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
- **One file, your lines and somebody else's:**
  `python3 <skill>/scripts/stage-hunks.py list <file>`, then `stage <file> 1,3`. It changes the
  index only. Commit without naming the file, or git takes all of it.
- **Never across the border of a client's root**, in either direction: no plan, brief or session.

## Two ways to use another session

| Way              | Command    | Who owns the job              | Who asks the user          | Who closes it                                         |
| ---------------- | ---------- | ----------------------------- | -------------------------- | ----------------------------------------------------- |
| **Drive it**     | `start`    | You: you wait for its result  | You, for all your sessions | You                                                   |
| **Hand it over** | `handover` | The new session, from then on | The new session            | `tidy`, once it is done and the user has read its end |

"Hand this over", "let it take over", "offload this to a session" mean the second, unless the user
wants the result back from you. If their words fit both, take the first: it can be handed over later
and the other way round cannot.

## Keepers and the head office

A repo the user wants to walk into has a **keeper**: one lasting session in its main folder, never
in a worktree. The **head office** is the keeper of the plans store: it starts and follows jobs,
does no repo's work, and its file tools reach the plans alone.

- **Open one on the first visit or order**: `start <repo> --keeper --folder <repo>` (a task is its
  first order); on the store's folder that is the head office. `seat <name>` makes an open session
  in a main folder the keeper.
- **One owner for what is shared**: the keeper alone merges into its repo and releases from it. A
  worker hands it the finished branch, and its report to whoever ordered the job.
- **No messenger between**: who orders a job talks to the session that does it. Before a job starts,
  whoever starts it runs `list --folder <repo>`, for work on the same files. A small job goes to the
  keeper itself.
- **The head office puts what nobody closes to the user.** Its `job`, `room` and `wait` list, from
  every driver, what is finished and not closed and what nobody drives, each with its LEFT. Pass the
  list on with what was left, ask which to close, and close on the answer, the way the line says.
  Saying it once is not enough: put it again when `wait` does.
- **It is Sonnet on medium and stays so.** A hard job goes out as _judge_.
- **The seat stays, the conversation does not**: after a finished batch, before an order on another
  subject, or at 75% of its context, `fresh <keeper>` starts a new conversation in the same tab. It
  refuses while anything is at hand or unsaved. The keeper cannot run it on itself.
- **No clean-up closes a keeper.** `close` takes the user's word (`--user-asked`).
- **With a crew it is the Foreman.** A session that starts others for the main folder it stands in
  has the tab "🏗️ Foreman", and does the keeper's job there. A keeper gets its own title back when
  the last of them is closed. A keeper with no crew is a keeper; the head office works across repos.

## What every job leaves

Closing a session appends one line about its job to the skill's state folder: repo, kind, model, who
ordered it, its times, what it waited for and whom, the answers it took from the user, cost and
verdict. Nobody has to remember it, and it outlives the transcript.

- **At `close`, say `--technical N`**: how many of the user's answers decided nothing.
- **`review --if-older-than 7`** reads the lines on one page, with at most three proposals. The head
  office runs it at the first job of a week. A proposal marked _agreed rule_ (a kind moves one
  choice) is made, noted with its numbers, and undone if the next review shows it was worse. One
  that changes a rule is one question to the user.
- **`scripts/measure.py --since <day>`** looks at the sessions themselves: what woke them and at
  what cost, the time spent queued for tests, and with `--requests <file>` what each of the user's
  requests waited for. Run it after a big batch, and change what causes the costliest fault, not
  what is easiest to see. It prints names of sessions, so nothing of it goes into a public repo
  unread.

## What this skill reads, runs and writes

- **Reads**: with `scripts/sessions.py`, the lists of Claude Code sessions and of Herdr's spaces and
  terminals, the transcripts of this session and of those it started, the headers of the installed
  skills, the small records of this project's subagents, and those of every running session with the
  last line of each transcript, and what this machine's status line wrote to
  `~/.cache/claude-status/` about usage and contexts, where it does. For a question that points to a
  decision record, that record. When a session closes, the receipts of `plan-conveyor`'s page
  Crowley, where it is in use. Its limits and the folders a started session may write to come from
  `~/.config/parallel-agents-taudelta/config.toml`, and the client roots from `plan-conveyor`'s
  config, where those exist. `scripts/measure.py` reads every transcript of the days it is asked
  about, except those from a client's root, and the file of requests it is given.
  `scripts/stage-hunks.py` reads the one file it is given and its indexed version. Otherwise only
  what the work needs.
- **Runs**: `claude`, `herdr-app`, `hc` and `git` in that script, the repo's own setup command in a
  worktree it makes (`uv run inv dev-env.setup` or `uv sync`), the clean-up script of
  `session-harvest` and `crowley.py show` of `plan-conveyor` where those skills are installed beside
  this one, and `git` where the steps below say so.
- **Writes**: under `~/.local/state/parallel-agents-taudelta/`, one small record per session it
  starts (who started it, on which model, how that did and what it left undone), one line per job in
  `jobs/` (a client's root has a file of its own; nothing is sent anywhere), the settings it starts
  with, what `wait` has said, the last replies it brought to Crowley (and through `crowley.py`, that
  page's own files), how much of the week was spent when, and one record per question for the user
  (its choices, what it holds up, the answer), one per trial space (its terminals) and per waiting
  `wait`, and how far each large transcript was read (places and ids, no words). `space` makes,
  fills and closes a trial space in the Herdr window. `start` and `handover` make a worktree and a
  branch in the repo they are given. `start`, `handover`, `reopen`, `fresh` and `show` open tabs in
  the Herdr window, and `head-office` and `seat` rename one. `fresh` ends a keeper's old
  conversation once the new one has answered. `close` ends a session it started and removes its tab.
  Its worktree and branch go too, only where nothing in them is the only copy: no uncommitted
  change, no unpushed commit, and no ignored file that neither the main checkout nor a command gives
  back, unless the caller passes `--drop-ignored`. Otherwise it refuses, and it never passes
  `--force` to git. `tidy`, which `start`, `handover`, `close` and `finish` run too, does the same,
  by the same checks, to sessions that another one started with this script and nobody closes any
  more. `close` and `finish` also run `session-harvest`'s clean-up, which removes other agents'
  worktrees in that repo that are merged, clean, unlocked, used by nobody and a day old, and logs
  each. `scripts/stage-hunks.py stage` writes to the index of the repo you stand in. Sessions and
  agents write in their own repos and worktrees.
- **Network**: `git fetch`, the setup command, and `gh`, asked whether a commit's pull request was
  merged.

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
why another repo's work goes to a session there.

## Which model and effort

**The kind of work picks the model**, for a subagent and for a session alike: the first question
answered yes, on every start. The task decides, not the job it belongs to. If a command can answer
it, use no agent.

| Kind        | The question                                                                                                                   | Model and effort |
| ----------- | ------------------------------------------------------------------------------------------------------------------------------ | ---------------- |
| **look-up** | Does it change nothing, and is the answer easy to check?                                                                       | Haiku on medium  |
| **judge**   | Must it settle what nobody has decided: a design, a merge where two changes contradict each other, a review against decisions? | Opus on medium   |
| **build**   | Everything else, releases and ordinary merges among it                                                                         | Sonnet on medium |

- **Fell short?** Look at the brief first: a missing file or an unclear goal is not fixed by a
  stronger model. Then `close` it with `--verdict fell-short` and `start --again <it>`, one choice
  up, with what went wrong in the brief. **Twice short: ask the user.** Opus on `xhigh` is reached
  only so, or by the user's choice.
- **What cannot be undone picks a guard, never a model.** With a tested command (a release, a
  deploy): checks green, one yes of the user's, run it, look at it from outside. Without one (a
  history rewrite, a deletion by a list): try it on a copy, keep a way back, have a fresh _judge_
  read the plan, then the yes. **One yes, asked by the session that will act**, when all else is
  done and tested, with all that belongs to it.
- **Prefer many look-ups to one build** where a job splits so (`model: "haiku"` in the call). In
  another harness that is its cheapest model.
- **Use nothing else on your own.** If the user names another choice, theirs wins
  (`start --model --effort --user-choice`). `max`, `ultra` and `ultracode` are never used.
- **A subagent: leave `model` and `effort` out of the call** for the default. This author's is
  Sonnet on medium, set with `CLAUDE_CODE_SUBAGENT_MODEL` and `CLAUDE_CODE_SUBAGENT_EFFORT` in the
  `env` of `~/.claude/settings.json`. Where neither is set, a subagent inherits the session's model,
  so an Opus session starts Opus subagents: pass `model: "sonnet"` there.
- **A session: `scripts/sessions.py start --kind …`**, never a model copied from your own.
- **Choose at the start, never in the middle.** A model that takes over a conversation reads all of
  it again at full price. For another model, start another agent with a new brief.

**`sessions.py usage`** counts what agents got and how they did, by kind: run it at the end of a
long job, and correct the brief or the question that chose wrong.

## Several at once

- **Cheap agents: as many as the job has parts.** `references/briefs.md` says what makes one cheap.
- **Expensive agents: four for each driver, eight on the whole machine.** Expensive is every other
  model, and any agent that edits or runs tests, whatever its model: it costs processor time and a
  merge. A limit is on how many run at once, not on the total. Messaging a finished agent starts it
  again, so it counts.
- **Run `sessions.py room` before you start expensive ones.** It counts what really runs, in every
  session on the machine, says whose it is and how many more may start, and exits 1 when none may.
  Then wait for one to end or do the work yourself; don't move work to a cheap model to get past the
  limit. The user's word changes the limits, and the config file keeps them.
- **The week has a pace**: `room` says how much of it an hour spends and how much is left for one.
  Look before each start, since what several new agents spend shows half an hour later. With
  `by-pace = true` under `[limits]` it decides: nothing starts while too fast, twice as many may run
  while slow, and `wait` says when it turned. Too fast? Start nothing, and let running work finish.
- **From 75% of the 5-hour window start nothing large; at 95% have every session save** (commit,
  next step in its plan, stop) **and wake them after the reset. A session writes its findings and
  promises down when a piece of work ends**, you too, and lets a compaction come: **a full driver
  does not hand over**. `room` shows the window and the contexts.
- **Split by files.** No two running agents edit the same file. Work that needs the same file goes
  to one agent, or one after the other.
- **A list that every branch adds to will conflict every time.** Turn it into a folder with one file
  per entry before running a batch over it.
- **One writer in the checkout.** Agents that only read need no isolation. As soon as two write, or
  one writes while you do, each agent that writes gets its own worktree.
- **Don't ask for progress.** You are told when a subagent finishes. For sessions, keep one
  `sessions.py wait` in the background: it ends when one finished, asks, stopped, is gone or was
  typed into by the user, when the branch one rests for is merged, or when a limit is near. It says
  a thing once, and again after four hours while nobody settled it, a finished session that rests
  `--for` something too. Start it again (`--reset`: only at the window's reset). A newer wait of the
  same kind ends the older one, which says `SUPERSEDED`: start none for that.
- **`GONE` from `wait`: the session's process ended and nothing here closed it.** `reopen` it and
  see that its work goes on. The head office hears it of every job's sessions, drivers included.
- **A longer job keeps its state in a plan file**, not in chat: `## Progress` updated as it works,
  `## Handoff` for what it needs or leaves. One writer per plan file. The test is whether a fresh
  session could carry on from the file alone.
- **The machine is shared.** Several full test runs at once starve every session on it, and then
  gates fail for reasons outside the change. The driver says whose turn it is. A gate that failed
  while others ran is run again alone before anything is changed.

## Sessions you start

**You talk to a session you started, take in what it made, and close it**: never the user. What they
opened themselves stays, and no command here touches it. A session that was started starts none.

`python3 <skill>/scripts/sessions.py <command>`; `--help` has the details.

**Never close or delete a space, and close no tab or terminal that you did not create**: close each
of yours by its own id. That holds with `herdr-app do`, `hc` and every other way, and for every
brief you write. **Trial and test tabs go in a space of their own**, never in a repository's:
`space new <word>`, `space tab <id>`, `space close <id>`, which refuses a space that this session
did not make or that holds a terminal it did not start. Nothing stops `herdr-app do space.close`
itself, so don't call it.

1. **`start <name> --title "<plain words>" --folder <repo> --kind … --worktree --task-file <brief>`**
   opens it in a tab of its own, in that repo's space, without moving the user's view. The name is
   its address; the title is what the user reads on the tab: two or three words, 14 letters if
   possible, 24 at most. The thing first: `Slow harbours`, no project, article or verb.
   - **The place is ready before the session is**: a worktree from `--base`, the repo's setup
     command run in it, the project's environment active. If the setup fails, the session is told to
     see to it.
   - **Its file tools write only in its worktree**, the plans store and the folders under `writable`
     in the config's `[start]` table. That is Claude Code's own setting and it does not hold a shell
     command: the session's permission mode does, and the rule above. The user can open one more
     folder in it with `/add-dir`. `start` refuses an expensive session when `room` finds no place.
2. **`read <name>`** prints what the user typed into it, its last reply, and the mark that says you
   read it.
3. **`close <name> --read <mark> --verdict enough|fell-short|more-than-needed`** as soon as you have
   its result and no question left, with `--left-as-said` when you agree with its LEFT list,
   `--left "<what>: <file>"` for each thing otherwise, or `--nothing-left`. A plan it names has to
   be committed. It ends the session and removes the tab, the worktree and the branch; the
   conversation stays on disk. The verdict is on its model and effort: be honest, the choices are
   revised from it.
   - **It refuses, and says why and what to do, while anything speaks against it.** Settle that.
     Don't go around it with `hc kill`, `claude rm` or `git worktree remove --force`. "stays" in its
     output is something a person has to judge: report it.
   - **"had an answer of the user's"** in its output: that answer is yours now. Look at the work and
     say on Crowley how it went.
   - Does it work in a clone of its own? Name that folder with `--clone` at the start.
   - Read its worktree by path or with `git -C`. **A shell of yours that stands in it holds it
     there**, a background command's too.
   - Never name in `.worktree-rebuildable` a folder that can hold notes, settings or a key.
   - **The user typed into it? It is still yours to close**, without waiting until they open its
     tab: see that what they asked is done, then `--answered "<what, and how it ended>"`. A reply
     they have not read goes onto Crowley. Run the `crowley.py wait` it prints: what they write
     there is yours. Leave it open only when they say so.
   - **Finished, or waiting only for the user: close it at once.** Its question goes to `ask`, what
     it leaves into a plan, and `reopen` brings the conversation back. An open session costs you
     context and hides from the user how much work really runs. `room` and `job` lead with the
     command for each finished one, and `start` refuses while one is neither closed nor resting.
   - **It shows a dialog that only its own tab can answer** (a permission, a trust question): tell
     the user the tab's name, and don't close it.
   - **"not settled" in `room` or `list`, or a line from `wait`**: talk to it or close it now.
     `rest` is only for what goes on without the user: `rest <name> --until-merged <its branch>` for
     a merge, `--for "<what>"` for work elsewhere. A `--for` runs out after four hours.
4. **`reopen <name>`** brings the conversation back when a question turns up later, or when its
   process was ended from outside: a session still on record as open with no process comes before
   any closed one of the name. Where a name fits several it says their ids. That is yours to do:
   **the user never reopens a session**, so no report, card or note offers it to them, and whatever
   they may want is in a plan or a card before the close.

   **Harvest before the close.** Where `session-harvest` is installed, `close` and `tidy` leave open
   a session that has not run it since its last work: send it
   `Run /session-harvest, then answer again.` For one that already loaded the skill, a run of its
   scripts since the last request counts: `checkpoint.py` or `harvest.py`, and `closing.py answer`
   or `list`. A session that cannot answer has its transcript harvested by another first.
   `--unharvested '<why>'` is for one that only looked something up, or whose transcript was
   harvested. A session the user opened is asked to harvest before anybody proposes closing it. An
   Opus session is closed as soon as its hard part is settled and written down, and a Sonnet session
   takes what remains.
5. **`finish` before your last report.** It refuses while a session of this job is open. Close it,
   or `--leave <name>="<the user's words>"` when they asked to keep it, or `--later <name>` when
   they typed into it, have yet to see the answer and Crowley cannot show it. It prints everything
   the job leaves: put that in the report, what the user must decide first. Then run
   `session-harvest` on yourself if the job was long, and say whether your own tab can be closed.
6. **What nobody closes closes itself.** `start`, `handover`, `close` and `finish` also look at what
   other sessions started, and `tidy` does only that. They close one that ended with the LEFT list
   and whose starter is gone or forgot it for a day, by the checks of `close`. A reply that the user
   has not read goes onto Crowley first.
   - **"tidied" lines go into your report**, with what was left: nobody else has told the user.
   - **"yours now"**: its starter is gone, and you start or close sessions in the same repo, so you
     are its starter from here. Settle the reason with it and `close` it, before `finish`. Never
     pass it to the user. `adopt <name>` takes one over by hand, also from a starter that still runs
     once nobody drives it: that job is over, or the starter was handed a job and has delivered it.
7. **`job`** is your whole job on one page: run it after a compaction. Name your own plan once
   (`job --plan <file>`) and it says where the plan is and its next open step. **`tree`** is the
   ledger: who worked for whom, finished jobs too (`--all`, `--since`), and at what cost.
   **`driver`** says where whoever drives you is reached now.

### Taking in what they made

- **Read yourself** code, what agents follow as instructions, and whatever cannot be undone: the
  diff, not the report.
- **Long documents** (notes, plans, research) **can go to a reader**: give it your questions, have
  it answer with file and line, and open only those lines. It pays from some 20,000 characters on
  Haiku and 40,000 on Sonnet, since a reader costs 50,000 tokens before it reads. Below that, read
  it.
- **More than three pictures of a page**: a reader says what is on them. What is a matter of taste
  goes to the user as the page, not as a description.

**Close or clear?** A session you started is closed, never cleared: its conversation can be
reopened, and a cleared one is an empty tab that still has to be closed.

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

**A question for the user has one home**: the decision record where the repo keeps them, else the
list of `sessions.py ask` where that skill is installed, else the plan. Everywhere else holds a
pointer to it, not a second text.

**Only their typing in your own tab helps?** That is so when the permission check refused a step and
wants their word, for a session that was started too. Run
`ask --here "<what to type, and what it lets you do>" --title "<a few words>"` before you end your
turn, and end it with that question: without it your tab looks finished. **When they type, `settle`
it with their words before anything else.** If you still need them, ask `--here` again. The driver
cannot give this answer, and never passes on a yes of its own.

With no session at work, use `AskUserQuestion`.

**`questions`** lists what waits for the user over every session, also from sessions that have
ended. Any session can `settle` those.

## Keep this current

When an agent goes wrong in a way this didn't prevent, or the user corrects how agents were used,
add the rule in the skill's source repo, with its date in `references/rationale.md`. What is true of
one repo only goes in that repo.
