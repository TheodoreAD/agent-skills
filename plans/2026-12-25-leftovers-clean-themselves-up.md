---
status: landed
updated: 2026-12-28
source_repo: # a private repo, not named here
source_session: dfdd6449-a4f3-4f4d-aeee-d966b59813dc.jsonl
source_moment: 2026-12-25T14:38:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# Leftovers clean themselves up

One command finds what agents leave behind on a machine (worktrees, processes, half-deleted
folders), removes what is provably of no use, and names the rest. The flows run it, so nobody has to
remember.

## Context

The user, 2026-12-25, after a check turned out to walk through 90 old copies of a repo: "we need a
way to make sure zombie processes or worktrees that are merged and useless and all these thnings we
keep finding out get cleaned up autoamtically through our flows. we were already doing some plan for
overhaulings session harvest i think."

So this is a part of 2026-12-23-session-harvest-complete-review and of
2026-12-23-the-flow-of-long-unattended-work, whose fourth step says that at the end only "processes,
unpushed work, promises" are left for the sweep. The sweep reports a leftover process and proposes;
nothing removes anything, and `parallel-agents-taudelta` says of a worktree "remove one only when
... the user agreed". That was right for one worktree and wrong for ninety.

[DECISION: worktrees that are merged and of no use, and processes nobody owns any more, are cleaned
up by our flows without asking each time. The user, 2026-12-25, in the words above.]

## Evidence (one Windows machine, one repo, 2026-12-25)

- **85 agent worktrees, all 85 merged and clean.** The repo had a command to remove them and a rule
  to run it only when told, so it was never run. 23.7 GB lie in their ignored folders alone, 19 of
  it old builds.
- **5 more folders that git no longer knows**: half-deleted by one removal on one evening. In three
  the rest is a `.venv` with paths too long for Windows. No command lists them, since
  `git worktree list` does not.
- **What it cost**: a lint that walks the repo took 25 s and crashed the full test run; 2 s without
  the copies. `git status --ignored` complains about the long paths.
- **What a blind removal would have lost**: 60 generated pictures, in ignored folders of two of the
  five. In the 85, about 4 GB of agents' scratch (`.cache/`), of use to nobody known, and not looked
  at one by one.
- **No orphaned process was found** on the day. A server that waits for the user's answers had run
  for two hours: old and quiet, and in use. **Age is no proof.**

## The design

**Three answers for each thing found, never a guess:**

1. **Removed**: every proof below holds. One line in the output, with its size.
2. **Named**: something speaks against it. One line that says what, and the command that settles it.
3. **Not ours**: counted, not listed.

| **Thing**                        | **Removed when all of this holds**                                                                                                                                                                                                                                                                                                       | **Else**                                      |
| -------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------- |
| **Agent worktree**               | under `.claude/worktrees`; HEAD is in the default branch, local or remote; no changed or new file; not locked; no running process has its folder as working directory or in its command; no session or agent of a running session owns it; last written over a day ago; its ignored folders hold only what the repo names as rebuildable | named                                         |
| **Folder git does not know**     | under `.claude/worktrees`; every file's content is in git's object store, or in an ignored folder named as rebuildable                                                                                                                                                                                                                   | named, with the files that exist nowhere else |
| **Branch of a removed worktree** | merged; made for an agent (`worktree-*`)                                                                                                                                                                                                                                                                                                 | named                                         |
| **Process**                      | its parent is gone; it was started by a session of ours that has ended (from the transcript or the harness's job records, by pid **and** start time); it is a tool we start (python, node, uv, headless browser), never the user's own program                                                                                           | named                                         |

- **A day of grace** for worktrees: a finished agent is often sent back to work in the same one, and
  the driver reads its pictures after the merge.
- **Scratch is said before it goes.** A repo lists what is rebuildable in its own config; anything
  else in an ignored folder makes the worktree named, once, with its size. An agent that leaves
  something worth keeping says so in its plan, which is a rule for briefs already.
- **Links are never followed** when deleting, and a worktree with a link leading out of it is named.
  Long Windows paths are handled (`\\?\`), or the next half-deleted folder is made by this very
  tool.
- **Dry by default for a person, `--apply` in the flows.** A log of what was removed, with the HEAD
  of each worktree, under `~/.local/state/`, so that a branch can be brought back.
- **Never by force**: no `git worktree remove --force`, no kill of what does not meet the row above.

**When it runs**, so that nobody has to think of it:

1. In **the checkpoint** after each batch: `checkpoint.py` calls it and prints one line ("cleaned: 3
   worktrees, 1.2 GB; 1 named").
2. In **`sessions.py close` and `finish`**, for what that session and its agents left.
3. In **the close-out sweep**, in place of its rows on leftover processes.

No hook and no timer: the user wants neither (2026-11-29, "on demand only, no hooks").

**Where**: a script in `session-harvest` (the checkpoint calls it and the sweep has the process
reading already), which `sessions.py` runs when the skill is installed beside it. A repo's own
command stays where it knows more. The session `repo-bound-agents` is at work in
`parallel-agents-taudelta`: agree with it before touching `sessions.py`, or leave step 2 as its own
commit at the end.

## Steps

1. **Prior art first**: how do others clean up agents' worktrees and processes (Claude Code's own
   `cleanupPeriodDays` and worktree sweep, Orca, Gas Town, git's `worktree prune`, `git-trim`,
   reapers for dev servers)? Read the source of two or three; half a page here. If the harness does
   part of it, use that.
2. The command with worktrees and unknown folders, dry; tests with real git repos, one for each
   reason to keep, and one for a path of more than 260 characters.
3. Run it dry on every repo of this machine that has agent worktrees, compare its verdicts with a
   check by hand, and put the counts here.
4. `--apply`, the log, the checkpoint's line.
5. Processes, with the pid and start time from the records. If the ownership cannot be proven from
   what the harness writes, stop at naming them.
6. `sessions.py`, the sweep, and the rule in `parallel-agents-taudelta` that says to ask each time.
7. Two weeks later: how many things were removed, how many named, was anything missed.

## Prior art (step 1, 2026-12-25)

Read: Claude Code's documentation (code.claude.com/docs/en/worktrees, "Clean up subagent and
background-session worktrees", and /claude-directory, "Cleaned up automatically") and changelog, for
2.1.358, and the source of Orca, Gas Town and Claude Squad.

**Claude Code does part of this, and on this machine that part never runs.** A periodic sweep
removes the worktrees it made for subagents and background sessions, once they are older than
`cleanupPeriodDays`, hold no changed or untracked file and no unpushed commit, and are not locked.
It also releases its own lock when the process that took it is gone. But:

- **The age is the one that also deletes conversations.** There is no second setting. This machine
  keeps 365 days of transcripts on purpose, so a merged worktree would wait a year. That is why 85
  were there.
- **Ignored files do not count for it**: the 60 pictures would have gone without a word.
- It knows neither folders that git has forgotten nor processes. What happens to a background
  command of a session that ended is not documented. The setting for another place is a
  `WorktreeCreate` hook only.

So the harness's sweep stays as it is, and ours does what it does not: sooner, with a look at
ignored files. **What is used of the harness**: `claude agents --json` for the running sessions, the
subagents' `.meta.json` for who owns a worktree, and its lock, which is respected and never released
here.

**Taken from others:**

- **Orca** renames the folder first and deletes afterwards, so a removal that is cut short leaves a
  folder that is known as such, and it proves that a folder git has forgotten was this repo's by the
  `gitdir:` line in its `.git` file. It refuses a folder that holds another registered worktree. On
  Windows the rename is also the best proof that nobody uses the folder: it fails while any process
  has its working directory or an open file in it.
- **Gas Town** checks a process's parent, age and working directory again right before each signal,
  protects everything below a live terminal, and does nothing at all on Windows. When it cannot read
  the working directory, it keeps the process.
- **Claude Squad** is the example of what not to do: `worktree remove -f`, `branch -D` by a part of
  the name, and `RemoveAll` on every folder it finds.

**Processes: only named, never stopped.** The design wanted ownership by pid and start time from the
harness's records. There is no such record: in 40 transcripts with 184 background commands none has
a pid, and the job records have none either (counted 2026-12-25). What does exist is
`CLAUDE_CODE_SESSION_ID` in the environment that a process inherits. It says who started it, not
that nobody uses it, and an agent's server that waits for the user looks just the same. Step 5
therefore stops at naming, as it says it should.

## Rulings (the driver, 2026-12-25)

The driver session ruled on three readings of the table. They are design rulings, not the user's yes
to a real run.

1. **Names every repo has as rebuildable**: exactly the list `sessions.py close` uses, kept equal by
   a test, and only where git ignores the folder. A repo adds to it in `.worktree-rebuildable`, read
   from the default branch.
2. **Links inside a rebuildable folder** don't count against a worktree, if the removal provably
   never follows one. A link anywhere else does.
3. **A finished agent is no owner**, if its record says finished and it does not wait for a
   background command of its own. The day of grace runs from the latest of its last message, the
   last write in the worktree and the merge.

## The dry run (step 3, 2026-12-25)

`leftovers.py --all` on the Windows machine: 97 things in the five repos that have agents'
worktrees, in 40 seconds, nearly all of it for walking 90 old ones.

| **Answer**    | **Count** | **What**                                                                                                                                           |
| ------------- | --------- | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| **To remove** | 1         | an empty folder git had forgotten                                                                                                                  |
| **Waits**     | 6         | five with a running session in them; one whose agent had been sent back to work an hour after its merge, which the driver knew of                  |
| **Named**     | 90        | 84 merged and clean worktrees with ignored files nobody has named as rebuildable; 1 locked; 5 forgotten folders with files that exist nowhere else |
| **Not ours**  | 1         | a worktree elsewhere, counted                                                                                                                      |

- **Checked by hand another way** (`git branch --merged`, `git status --ignored`): merged, clean and
  holding ignored files came out the same for all 91 worktrees.
- **So nothing goes in the largest repo until it says what it can make again.** With seven lines
  named (its catalogue and the cache of it, `.cache`, fonts, goldens, one settings file, a state
  file) 24 worktrees and 17.8 GB would go, and 62 stay, most of them for one ignored config file of
  12 KB. Naming that one too is the owner's to decide.
- The 60 pictures are found: they are named in two of the five forgotten folders.

## As built (2026-12-25)

`skills/session-harvest/scripts/leftovers.py`; `--apply` for a person or a driver, `--clean-up` for
a program that wants one line. It differs from the design in five places:

- **Our own deletion, not `git worktree remove`.** A real clean-up of 83 worktrees that day, with a
  repo's own command, showed why: git failed on 8 with "Filename too long" at 293 to 299 characters
  and had already dropped them from its list, which is how forgotten folders come about. A ninth was
  reported removed and still stood: three junctions to its own inside, whose targets were gone. Ours
  renames the folder, deletes it at any length with links taken away and never followed, looks
  whether it is really gone, and only then has git drop its record. Both cases are tests.
- **Stricter**: content counts as held by git only when a branch or tag reaches it; files hidden
  from `git status` count as changes; a worktree with another inside it, or one that `sessions.py`
  keeps for a session, is named; everything is judged again right before.
- **"In use" and "not a day old" wait** and are not named, since they settle themselves.
- **Processes are named, never stopped** ("Prior art"), and the sweep keeps its own rows, which
  catch what this leaves out: shells that poll, and this session's own children.
- **A flow stops starting removals after 60 seconds** and leaves the rest to the next run. That
  clean-up of 83 took 12 minutes.

**What that repo's own command does that this does not**, for when it is retired there: it removes
at once after the merge, where this waits a day; it removes worktrees whose ignored files nobody has
named, where this keeps them; it can measure against another branch than the default one; and it
leaves the branches. The second matters most: that repo needs a `.worktree-rebuildable` first, or
this will name nearly every worktree.

**What it does not see**: on Linux, a process of the user's own that hides its folder from them. On
a Mac nothing of this was tried, and no process folder can be read there, only commands. Python has
to be 64-bit on Windows.

## Open

- (closed here: NEEDS CLARIFICATION: which ignored folders each repo can make again is for its owner
  to say, in a `.worktree-rebuildable`. Without one, a worktree with a single ignored config file
  stays. The driver knows the repo concerned.]
- (closed here: UNVERIFIED: a removal in a real repo. All were in temporary folders, one of them
  through `checkpoint.py` with the machine's real sessions and processes. The first real run waits
  for the driver's review.]
- [DECISION: agents' scratch doesn't go by age. The session that made it reviews it at its close,
  and what it doesn't keep goes then. The user, 2026-12-25, asked whether it may go a week after the
  merge; the design is in `plans/2026-12-25-closing-reviews-what-agents-made.md`.]
- **Accepted by the driver, 2026-12-25**: commits an agent made and then reset away live only in
  that worktree's reflog, and go with it.
- (closed here: DEFERRED: branches `worktree-*` that are merged and whose worktree went another way.
  Only the branch of a worktree removed here goes with it.]
- (closed here: DEFERRED: moving agents' worktrees out of the repo's folder, so that nothing that
  walks the repo meets them. The harness puts them there; look at whether its setting allows another
  place.]

## Progress

- 2026-12-25: filed by the driver session of the repo where it was found.
- 2026-12-25: absorbed here, on the branch `worktree-leftovers`. Step 1 done: "Prior art" above.
  Next: step 2, `skills/session-harvest/scripts/leftovers.py`, dry.
- 2026-12-25: steps 2 and 3 done, dry only. Tests pass on Windows and in WSL. Next: step 4,
  `--apply`, the log and the checkpoint's line.
- 2026-12-25: steps 4 to 6 done; the full gate and the tests in WSL pass. Each check was broken once
  and a test failed for it, but one: that a kept thing is skipped before the second judgement, which
  would keep it anyway. Next: the driver reviews, merges and pushes; then step 7, about 2027-01-08:
  read `~/.local/state/session-harvest/leftovers.jsonl` and count what was removed, named and
  missed.
- 2026-12-25: the driver read the code and accepted it; it merges, pushes and installs. The first
  real removal comes with the next checkpoint in the repo where this began, with the driver looking.
  The driver writes that repo's `.worktree-rebuildable`. Next: that removal, the answer on scratch,
  then the merged `worktree-*` branches without a worktree (98 in that repo, worth doing), then
  step 7.

## Migrated to

- Built in: f17dd1b, 806ed0e, 0e3e50e, 41d60d4, 788f149 (leftovers.py).
- Still open: plans/2026-12-28-loose-ends-from-retired-plans.md, under orchestration.
- Not migrated: the reasoning and rejected alternatives above, read back with `plans.py archive`.
