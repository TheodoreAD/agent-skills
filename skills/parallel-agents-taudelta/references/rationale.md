# Why the rules are what they are

Most of these were worked out in one private project of the author's that ran agents in worktrees
for weeks, then made general on 2026-12-22. "Measured" means counted from Claude Code transcripts on
the author's Windows machine over the 30 days to that date: 619 subagents, 131 sessions. Your
numbers will differ.

## Why a skill, and why only for Claude Code

The user, 2026-12-22: "can you make the parallel agents a user wide skill? it should apply to
everything we do with claude or other harnesses (keep it just for claude for now)". The parameters,
defaults and worktree behaviour below are Claude Code's. Codex, Copilot and Antigravity each have
their own, and none was tried.

## Subagents or sessions

- The user, 2026-12-22: "orchestrate across repos with sessions instead of subagents", and "forcing
  the harnesses to never use subagents might be swimming against the current, i.e. their training".
- A subagent starts in the parent's working directory with the parent's instruction files
  ([Claude Code docs](https://code.claude.com/docs/en/sub-agents)).
- One agent over several repos, or one run per repo with no contact between them
  ([WideSWE](https://arxiv.org/abs/2609.33382), 89 tasks): separate runs did better on bug fixes
  (45% against 34%), the single agent on features (43% against 32%), and separate runs used 3.1
  times the requests. In 48 of 69 failed tasks at least one repo was right and another was not. That
  is the reason every brief carries the whole contract. No coordinator was tested.
- A written contract with one session per repo, in one
  [migration over 350 repos](https://arxiv.org/abs/2612.06202): 81% passed on the first round. There
  was nothing to compare it with.

## Model and effort

- Measured: of 101 general-purpose subagents started by Opus sessions, 100 named no model and so ran
  on Opus. Choosing on every launch is a step that gets skipped, so the default does the work and
  the list covers the exceptions.
- The order Claude Code uses is the call, then the agent's definition, then the environment
  variable, then the session. A value in the call therefore beats the default, including one copied
  from an old brief.
- Medium: Anthropic's [effort page](https://platform.claude.com/docs/en/build-with-claude/effort)
  gives it as the default and starting point for Sonnet 5.6, Opus 5.6 and Haiku 5.5. In the project
  above, on Sonnet 5.5, test runs errored equally often at medium (31% of 2,085) and high (32% of
  3,353). The tasks differed, so that shows no sign that high helped, not that the two are equal.
  There was no Sonnet 5.6 data yet.
- `CLAUDE_CODE_SUBAGENT_MODEL_FORCE` is not recommended: it would block a deliberate stronger
  choice.
- The environment variables don't reach everything. Explore and Plan ignore the model one, and forks
  keep the session's model and effort.
- **As few choices as are useful**: the user, 2026-12-22: "ideally we should end up with the least
  amount of useful combinations, so we can keep complexity low and statistics more valuable in terms
  of correlating results with model x effort combos". And on the cap: "i'd like the skill to
  prohibit using anything more expensive than xhigh".
- **The numbers behind the four**, read on 2026-12-22 from
  [Artificial Analysis](https://artificialanalysis.ai/agents/coding-agents). The coding index runs
  each model in its own command-line agent, 322 tasks three times each. Score, then dollars per task
  at list prices:

  | Model          | low        | medium     | high       | xhigh       | max         |
  | -------------- | ---------- | ---------- | ---------- | ----------- | ----------- |
  | **Sonnet 5.6** | 48.5, 0.51 | 50.2, 0.66 | 53.6, 1.00 | 57.2, 1.68  | 57.3, 3.93  |
  | **Opus 5.6**   | 57.5, 1.56 | 57.6, 1.64 | 58.7, 2.06 | 59.7, 3.11  | 59.8, 10.92 |
  | **Fable 5.2**  | 48.0, 2.49 | 53.0, 2.89 | 58.2, 7.51 | 58.5, 15.47 | 55.7, 44.22 |

  - Fable is beaten by Opus on high at every level, on score and on price.
  - Sonnet on `xhigh` is beaten by Opus on medium on both.
  - Sonnet on high gains 3.4 points for $0.34, a fair price. It was left out to keep the list short,
    and the user agreed on 2026-12-22: "we can keep things simple to start with and adjust later".
    It is the first to add if verdicts show medium falling short.
  - The top step is Opus on `xhigh`, not on high. High gains 1.1 points over medium for a quarter
    more, which over 322 tasks is within what chance could give; `xhigh` gains 2.1 for nearly twice
    the price.
  - **The kind of work picks the model, and what cannot be undone picks a guard** (2026-12-27).
    Until then "work that cannot be undone" chose `xhigh`. The user: "if releases trigger that, and
    i still have to manually approve them, then the rule might force opus xhigh everywhere". A
    release is easy and final, and a stronger model makes nothing about it safer. So `xhigh` is
    reached by evidence: `--again`, after a choice that was judged to fall short. `--model` without
    `--user-choice` is still taken, because drivers that run on older instructions pass it.
  - Haiku 5.5 is on the coding index only at `max`. On the wider
    [intelligence index](https://artificialanalysis.ai/models/claude-haiku-5-5) it scores 22 for
    $0.46 a task on medium and 26 for $0.84 on high, where Sonnet on medium scores 49 for $0.74. So
    it is cheap only when the job is short.
- **What was used before**: in the 30 days measured, `max` never, `low` for three replies, and
  `xhigh` in 33 of 867 session and subagent transcripts.
- **When to look again**: a new model in one of these families, or enough verdicts in
  `~/.local/state/parallel-agents-taudelta/sessions/` to say that a choice falls short or is more
  than needed. An index is not this author's work; the verdicts are.
- **Start lower and step up after a checked failure**: over four benchmarks this
  [matched or beat a fixed top effort](https://arxiv.org/abs/2610.34491) for every model tried, and
  higher effort often failed tasks that lower effort had solved.
- **Sessions too**: the user, 2026-12-22: "make sure that when an agent starts another session that
  it uses the right model for the right job". The first two sessions of the job below were started
  on the driver's own Opus on high. A session does not read the subagent defaults, so the start
  command has to ask.

### Why no classifier chooses the model

The user, 2026-12-22: "is our skill instructing sessions to use the cheapest combination of model x
effort for their task? maybe we could have some auto classifier for this like claude has for command
execution, or something similar, see what the community does". Read that day:

- **[Cursor's router](https://cursor.com/blog/how-cursor-router-works)** learned from hundreds of
  thousands of turns of its users and what they did next. That is what makes it work, and nobody
  else has it. Cursor reports users more satisfied than with Fable at 68% less cost, by its own
  measure.
- **[LangChain with NVIDIA's Switchyard](https://langchain.com/blog/switchyard-agent-routing-benchmark)**:
  a small model judged every turn. 74% cheaper than Opus alone and 6 points less accurate, but only
  2.3 points better than the cheap model alone at 4.2 times its cost, which is within the noise. The
  judge took 21% of the bill.
- **[TwinRouterBench](https://arxiv.org/abs/2605.18859)**, 100 SWE-bench issues: a trained router
  solved 75 for $25.66, Opus alone 74 for $54.73. Two other routers spent $55.61 and, going by
  rules, $172.56. A poor router costs more than none.
- **Switching inside a conversation loses the cache**: in
  [one test](https://towardsdatascience.com/the-hidden-cost-of-llm-routing-why-switching-models-costs-more/),
  choosing for each request kept 13 of the 40 points of possible savings, choosing at the start of a
  phase 29. Copilot's automatic choice also
  [switches only at natural cache boundaries](https://docs.github.com/en/copilot/concepts/auto-model-selection).
- **For Herdr** seven small projects choose an agent and model per task.
  [herdr-router](https://github.com/Qingswe/herdr-router) has a free model score the difficulty and
  picks from a table made from Artificial Analysis' numbers, the source of the table above.

So: the start of an agent is the right moment, and the driver that writes the brief is the
classifier. It has read the task already, where a second model would pay to read it again and knows
less. What was missing is feedback, hence the verdicts and `usage`: on the day it was written, one
project had started 60 subagents on Sonnet on high from an old rule, and nobody had noticed. **Look
again** when there are a few hundred verdicts, or when `usage` keeps showing choices that are not
among the four.

## One driver at a time

The user, 2026-12-22: "our skill should check that the herdr skill is not active at the same time,
or other skills/systems that drive orchestration, so that it doesn't clash with them".

- **Loaded, not installed, is what clashes.** A skill's text acts only once it is in the
  conversation, and the transcript shows that. Herdr's own says to use it when the user mentions
  Herdr, so where it is installed this will happen.
- **Found by its description, not by a list of names**: the words for driving and for whom, tried on
  that day's installed skills (none matched) and on the skills in about 150 cloned projects, where
  it found the orchestrators named here and some others, such as reviewers. A wrong hit costs one
  question to the user.
- **The variables** are those that firstmate, Gas Town, Orca and Agent Orchestrator set for their
  agents, read in their sources and docs. None of the four was run.
- **Agent teams** make a subagent with a name a teammate, which has its own life and its own rules.

## The brief

- **"Start no agents of your own"**: in September 2026 six research agents became twelve, the
  session hit its usage limit, and seven stopped partway. By default Claude Code lets subagents nest
  three deep. `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH=1` turns nesting off for everybody; the line in
  the brief does it for one job.
- **`--no-optional-locks`**: a plain `git status` takes the index lock, and a merge running beside
  it failed on `git add`.
- **A scratch subfolder each**: two agents wrote a script with the same name in the shared folder
  and ran each other's code.
- **A timeout and a cap**: one script used about 40 GB of memory and starved every other session.
- **A check of the whole result**: a session that had to install its work into an empty home by
  following the docs found a home path with a space that broke it and docs that were untrue. Every
  piece had passed its own check.
- **Leave to disagree**: the user, 2026-12-12: "my guidance is not law. if you believe things don't
  fit well, push back or propose other things".

## Several at once

- **Four for each driver**: the user, 2026-12-19: "four agents at a time is enough, we're burning
  tokens faster than i thought". On "at once": a driver had counted finished agents against a limit
  of ten and stopped early.
- **Many cheap ones, and two limits for the rest**: the user, 2026-12-23: "allow as many haiku (or
  luna or other dirt cheap models) agents as necessary, to encourage an orchestrating agent to use
  more of them if it can", and "we should have a similar system with the testing to allow a maximum
  number of expensive agents per orchestrator, and one globally". Until then four was the limit for
  every model.
- **Conditions instead of a number for cheap ones.** What a cheap agent costs is not its price: its
  report fills the driver's context, a wrong answer in a confident voice costs an expensive model's
  time to find, and a large batch meets the provider's rate limit all at once. Starting one is not
  free either: a Haiku agent that ran a single command and answered "done" used 55,865 tokens. The
  first batch of eight is a judgement, not a measurement.
- **Haiku as a reviewer**: one design-review test on six documents with 12 known faults, 2026-12-23.
  One reader with a checklist, two agents and one run for each level, scored by hand. One test, so
  evidence and not proof.

  | Model and effort     | Faults found | Findings | Tokens |
  | -------------------- | ------------ | -------- | ------ |
  | **Haiku on low**     | 8 of 12      | 38       | 359k   |
  | **Haiku on medium**  | 10 of 12     | 62       | 454k   |
  | **Haiku on high**    | 10 of 12     | 58       | 454k   |
  | **Haiku on xhigh**   | 10 of 12     | 55       | 542k   |
  | **Sonnet, two runs** | 12 and 11    |          |        |

  - Medium is enough: more effort found no more.
  - On low, 3 of 6 output files were not valid YAML.
  - All four levels missed the same two faults, so copies of one brief add little.
  - On the one document where every veto was checked, 4 of the 6 at high were wrong and the 3 at
    xhigh were right. Hence the stronger model behind it.
- **Narrow questions**: the same test with one named role for each Haiku agent, which read only that
  role's checklist. One run each on two documents, so evidence and not proof.
  - Five roles found 4 of 5 faults together, as many as five Sonnet agents with the same roles.
    General Haiku readers had found 3 on low and 4 from medium up, and all of them missed one that
    the role responsible for it found. 28 findings, 632k tokens.
  - Six roles found 0 of 1 on the other document: no role's checklist asked about that kind of
    fault. 26 findings, 749k tokens, and of 8 serious objections at least 1 was wrong and 2
    doubtful.
- **An agent that edits or runs tests is expensive on any model**, because price is not all that is
  scarce: see the shared machine below. `room` knows such an agent by its worktree. It cannot see
  one that edits in the checkout, which the choices of model rule out for the cheapest one anyway.
- **Eight on the machine** is a first guess, two drivers with four each. Nothing was measured for
  it.
- **Other providers' models**: the Agent tool offers `sonnet`, `opus`, `haiku` and `fable`, no
  others (2.1.356). Adding a provider sends the user's work to one more company and costs money, so
  it is theirs to decide.
- **Shared lists**: ten merges had 85 conflict hunks, 52 of them in nine files that every branch
  added to. Those became folders with one file per entry.
- **Don't ask for progress**:
  [Garg, on Martin Fowler's site](https://martinfowler.com/articles/orchestrator-tax.html), found
  that polling a subagent pulled in tens of thousands of tokens. One person's session, not a study.
- **The shared machine**: ten agents each running the full suite on a 20-thread machine made it
  unusable and crashed test workers with memory errors.
- **Plans, not chat**: the user, 2026-12-12: "use the plan conveyor for inter-agent communication".

### The usage window and the contexts

The user, 2026-12-25: "do you have a way to monitor how much of the window we have?" and "make sure
to also check your compaction windows from time to time and save plans before auto compaction". The
marks 75, 95 and 85 are the driver's choice of that day, not measured.

**A session saves at 75% of its own context** (2026-12-26). Measured on one machine: 6 of 12
compactions of a long driver came 38 minutes or more after its last save. At a limit of 400,000
tokens, 75% leaves some 16 replies and 90% leaves two. So the driver's own mark went from 90 to 75,
and `start` has each session keep `wait --own` in the background. That wait looks at nothing but its
own context, and `room` and `close` count it as no work: `claude agents` calls a session busy while
any background command runs, Claude Code's own file of the process says `shell`, and Herdr calls it
working.

- **Within a 5-hour window the highest number of any session is the true one**: use only grows, and
  a session's file keeps the number of its own last answer.
- **Right after a reset only the old window's numbers exist**, so `watch` waits for the new ones
  before it compares with a mark, and takes the reset itself from the clock.
- **The week can go back before its end**: 96% on 2026-12-23 and 5% on 2026-12-25, with the same
  end. So `room` counts it only from sessions that were answered in the newest 5-hour window.

### How `room` counts

Read and tried on 2026-12-23 with Claude Code 2.1.355 and 2.1.356, on 709 subagents of one machine.
None of this is documented by Claude Code, so look again when the count stops fitting.

- **Measured, not declared.** The test ledger that the user named gives a run a file with its
  process id and drops it when the process is gone. A subagent has no process of its own, and an
  agent that has to sign out forgets to. Claude Code keeps the state itself.
- **Finished**: `"finished": true` in the subagent's `agent-*.meta.json`, written as it ends. 678
  had it. Waking the agent with a message took the mark away, and it counted again.
- **Stopped**: no mark. The transcript then ends with `[Request interrupted by user`. All 19 that
  had been stopped ended that way, and none of the finished ones did.
- **From before a restart**: a session that is resumed gets a new process and leaves its old
  subagents behind, so one that wrote nothing since that process started is over.
- **Silence is no sign.** Agents that went on afterwards had been silent for up to 53 minutes during
  one tool call, and four of them for three to ten hours. The cap of six hours is only there so that
  a mark that was never written cannot hold a place for good.
- **Sessions**: one that another session started, or `claude --bg`, counts while Claude Code calls
  it busy. The user's own sessions don't count, drivers included: the limit is on what drivers
  start, and the user's work must not use it up.
- **No reservation.** Two drivers that ask in the same second may both start. The limit is a
  courtesy between sessions, and a lock would have to be given back by somebody.
- **A command and not a hook**: the user wants agents that know what to run, not a mechanism that
  corrects them unseen.

## Worktrees

- The base branch, `.worktreeinclude` and the clean-up are from
  [Claude Code's worktree page](https://code.claude.com/docs/en/worktrees), read 2026-12-22.
- What is shared was tried in a scratch repo on 2026-12-22: a stash made in a worktree shows in the
  main checkout and not in a clone, and a second checkout of the same branch is refused.
- **Worktrees or clones**: a separate clone keeps stashes, config and mistakes to itself, but its
  commits are visible only after a push and a fetch, and it needs its own disk and setup. With one
  session per repo there is seldom a need for either.
- **Clean-up happens without asking**, since 2026-12-25. Until then a worktree was removed only when
  the user agreed, and one project had 78 left behind, later 85, all merged and clean. The user,
  2026-12-25: "we need a way to make sure zombie processes or worktrees that are merged and useless
  and all these thnings we keep finding out get cleaned up autoamtically through our flows".
- **What stands in for the question is proof.** Ignored files are lost with a worktree and no git
  check reports them, so `session-harvest`'s `leftovers.py` keeps one that holds any the repo has
  not named as rebuildable. Claude Code's own sweep does not look at them, and waits for
  `cleanupPeriodDays`, which also deletes conversations.

## Closing what an agent opened

- **The rule is the user's**, 2026-12-25: agents may start sessions in other repos, on the condition
  that the agent that started one also closes it. The user is not to clean up what they never
  opened, and what they opened themselves stays until they are done with it.
- **What was wrong before**: a session became the user's to close as soon as they typed one line
  into it, a handed-over one was theirs from the start, and what an ended or crashed session left
  open was listed for nobody.
- **When the starter is gone**: a compacted one keeps its session id, and so its list. An ended,
  crashed or cleared one does not run under that id any more, which is the sign `tidy` goes by. It
  waits an hour, in case the conversation is resumed.
- **When the starter runs and forgot**: a day. Closing too early costs one `reopen`, since the
  conversation stays.
- **Whether the user has read it** comes from Herdr's `herdr.seen` label, which holds the last
  finished turn somebody looked at, against the terminal's `turn`. For a session the user typed
  into, the turn that answered them counts, not what it said to its starter later (seen 2026-12-25:
  a session kept open by turns the user had no reason to read). Where Claude Code's count of turns
  and Herdr's differ, the last turn has to be seen.
- **No timer and no hook**, which the user ruled out on 2026-11-29. So a tab nobody owns stays until
  any session next runs one of the four commands.
- **Rejected**: a session that ends itself as its last act, because the user could not read its
  report then; and closing one that did not say it is done, because nobody would know what it left.

## Merging

- `git merge-tree --write-tree` was tried in the same scratch repo: exit 1 with the file named, and
  the checkout untouched.
- **Related tests once, a red one alone, and no agent on an unmerged branch**: on 2026-12-22 two
  agents had been started from a third's unmerged branch, so their diff against main held its
  settings files and selected the whole fast tier for both; and after a merge whose test run
  crashed, the driver started the whole tier again. The user's words are in the Python testing
  skill's rationale.
- **One open pull request**: in [33,596 agent pull requests](https://arxiv.org/abs/2607.04697), 79%
  were open at the same time as another. Of overlapping pairs, 20% conflicted when one agent wrote
  both and 42% when two did. GitHub's merge queue needs an organization, so a personal account can't
  lean on it.

## Across repos

The first job run this way began on 2026-12-22: two skills, the release tasks that call them, and a
repository released with both. One driver, one new session per repo. Its driver reported these while
setting it up, and each was checked against its files:

- **What a contract holds**: names and formats were not enough. It also had to fix exit codes, how
  one program finds the other, what happens when the other is missing, and what must pass with no
  hand edit.
- **One file, not copies**: this skill first said to put the whole contract in every brief. That
  made four copies of one text, and absorbing a brief moves it into a repo the driver may not edit,
  so "update every brief" could not be done. A session can read the driver's file at its path. Not
  tried yet.
- **Building at once**: "the provider merges first" left the other side idle. With names, flags and
  exit codes fixed, it could start against a fake script.
- **Releases**: nothing said who may release the provider's package. That job said nobody, and
  pinned a commit.

Starting and messaging sessions was tried the same day with a throwaway one: `claude --bg` started
it from a script, it messaged the session that started it, and a message woke it again once idle.

The job ended the same day, with a public release that needed no hand edit. Its driver reported, and
the planning session counted from the transcripts:

- **What held**: version 1 of the contract was never changed, no name had to be changed when the
  sides met, and no session was stopped by a permission prompt.
- **What it cost**: five sessions, all on Opus on high because the user had named it, about $90 at
  list prices in three hours. Four of them were compacted 11 times in all. No smaller model was
  tried, so its verdict "enough" says nothing about what was needed.
- **Commands and facts in a brief**: one command lacked the options it needs and stopped the release
  for a question; one fact was two months out of date; a list of files missed two.
- **Idle notices**: four came in a row that meant only that a session waited for its own tests.
- **Full test runs in several sessions at once**: a check gave no answer for 30 seconds three times,
  and git calls seem to have timed out. Whether the load was the only cause is not known.
- **A second round after the first success** found three of the faults, and installing from a clean
  clone found two that every gate had passed.

## Staying in one's repo

- **The user**, 2026-12-25: "we need to start enforcing again that we don't modify other repos from
  the outside, since we now can very well open cli agent sessions in each repo and orchestrate
  them", and "like a human who is working in a repo root without changing it". Later the same day:
  "my override is still reason to work in another repo if i really want to. i just don't want that
  to happen day to day any more", and that work should no longer stop with "i filed a plan for that
  repo which i can't touch".
- **Measured that day** over 30 days: 29 of 125 sessions wrote to another repo, 2,219 edits, and 9
  of 985 subagents. The rule then allowed it with approval, and the count does not show which edits
  had it. So it says how common it was, not that a rule was broken.
- **The write block** is Claude Code's own `permissions.blockWritesOutsideWorkingDirectories`. It
  refuses in the open and corrects nothing unseen. It is only in sessions that an agent starts,
  because in the user's own it would also refuse what they ask for. It does not see shell commands.
- **Started inside the worktree, not with `claude --worktree`.** With that flag Claude Code 2.1.358
  drops the folder of the other worktrees from the writable ones without a word, and a subagent with
  a worktree of its own could then write nothing. Three ways were tried side by side; the two that
  start inside the worktree worked.
- **Shims before the venv.** The project's environment goes on the session's `PATH`, but behind
  shims that look for the current folder's one. Otherwise a subagent in its own worktree would run
  the parent's `pytest` against the wrong code.
- **A setup that fails does not stop the start.** The session in that repo can repair it. The one
  that started it may not.

## Handing a job over

- **The user**, 2026-12-25: "a mode where a session can launch another session and tell it to take
  over on its own based on a handover". Before that, the only way was `start`, whose closing words
  told the new session to ask its driver everything and to start nothing.
- **A command of its own, and no driver in the record.** Orca's guide draws the same line: a full
  handoff "transfers ownership to another agent or worktree, then the original agent stops", without
  the coordinator's task record and without waiting for the other to finish. A small skill for Herdr
  (`yahyabedirhan/skills`, `handover`) adds: settle first what only this session can, collect what
  only the user has, commit and push, and "don't check on it".
- **Written, with the old conversation beside it**:
  [Handoff Debt](https://arxiv.org/abs/2606.02875), 75 tasks and three models. Against the bare
  repository, notes cut the successor's prompt tokens by 42 to 63% and its steps by 20 to 46%. The
  raw log solved as many or more. Hence a plan to read whole, and a transcript to search.
- **In git**: a handover in a scratch folder is gone when somebody needs it again.

### A takeover that reads less (2026-12-26)

The user: "see if you can do something about what you read on handover efficiency in the
orchestration skill." Measured over four days on one machine:

- **A takeover won little.** A handover starts at some 63,000 tokens, and after 20 replies five new
  drivers stood at 142,000 to 238,000. An automatic compaction of an Opus session leaves 158,000
  (median of 60).
- **What one of them read**: this skill's SKILL.md (32,000 characters), 200 lines of a design page
  (26,000), a repo's own skill for parallel work (21,000), a plan (20,000). The page and three plans
  were read to write one worker's brief, and the worker read them again.
- **So** SKILL.md keeps what a driver uses at every turn (32,887 characters before, 22,164 after),
  and the brief, worktrees and merging, work across repos and handing over are pages of their own,
  named in a table by the task that needs them. The first message of a successor says to run `job`
  and to read nothing else until a task needs it. A brief names paths.
- **`job` prints what a successor holds** beside an aim of 100,000 tokens. The aim is a guess from
  61,000 fixed, a handover of 4,000 and two skills.

**When a reader pays.** A subagent holds 52,000 to 54,000 tokens at its first reply on any model
(medians of 665 subagents). A document the driver reads itself is written into its context once and
read again at every later step: on Opus at list price, some $48 for each million tokens over 100
more steps. A reader costs about $0.25 on Haiku and $0.60 on Sonnet, its report included. That
breaks even near 4,500 and 9,000 tokens, some 20,000 and 40,000 characters. The same driver at 200
more steps breaks even at about half that, so these are the cautious ends. List prices are a measure
of shares here, not a bill. The sizes for pictures (three of a page) are an estimate and were not
measured.

## Sessions you start

- **Seen from the start**: the user, 2026-12-22: "i want to see things evolving as they happen if
  other sessions are popping up, i don't want hidden sessions". Two sessions had been started with
  `claude --bg` and appeared nowhere in Herdr, which lists terminals.
- **Gone when done**: the user, the same day: "we also don't want sessions other orchestrators
  closed to keep showing up after they are done if the orchestrators decided they got everything
  they needed from them".
- **Questions go to the driver**: on 2026-12-22 a driver's brief told a session to ask the user
  through `AskUserQuestion`. The user answered it: "shouldn't all this go to the orchestrating
  agent?", and about files that another session had left: "ask that session, not me". Both sessions
  that had written them were closed by then, hence the rule for that case. The skill had said "send
  questions to you" in half a line, so `start` now says it to the session itself.
- **A driver called "Main" writes first**: `SendMessage` takes that name for `main`, the sender's
  own conversation, and refuses `Main [ref]` as not reachable. Seen on 2026-12-23 from two sessions.
  An answer to the address of a message that came in does arrive.
- **An ordinary session in a tab, not `claude --bg` with a tab attached.** The first version did the
  latter. When such a session was stopped, its tab stayed behind as an empty shell, and its row
  could not be told from the user's own. `hc run` with Herdr's space and tab labels starts the
  session in a tab of its own, records who started it, and one command ends both. Tried on
  2026-12-22 with throwaway sessions.
- **`--outlive-parent`**: without it Herdr ends the children when the driver's terminal ends, in the
  middle of their work.
- **The read mark**: an orchestrator that closes on "it went idle" loses a last question or a late
  result. The mark is the id of the newest message, so anything said since makes `close` refuse.
- **What stops a close** was gathered from how some eighteen session managers do it, and from what
  they got wrong: work lost with a worktree, a session closed while its user was typing in it.
  Anything that cannot be found out counts as a reason to keep it.
- **Ignored files count as work**: `.env` or a local database in a worktree is gone with it, and
  `git worktree remove` does not mention it.
- **The conversation is kept**: the transcript is Claude Code's own and stays, so closing too early
  costs one `reopen`.
- **A clone of its own**: the third session of the job above had to leave the user's checkout alone
  and worked in a scratch clone, which `close` could not see. Its driver reported it.
- **The joint check's three rules** are that driver's too. Two programs counted words differently, a
  printed recovery was wrong at its last step, and the second release listed what the first had not.
  No session's own tests had shown any of them.
- **What it leaves, and `finish`**: the user, 2026-12-22, after a day with three drivers: "how do we
  make sure we don't leave loose ends? i don't want to scour all the sessions i have to find all the
  spawned ones i need to clean up, the orchestrating session should help me take care of that". Of
  the six sessions started that day none had run a harvest. Each had listed its leftovers in its
  last reply, and nearly all were in a plan. One was not: a platform its tests had not passed on.
  Two worktrees were still there, because the driver asked about them in its last paragraph.
- **The session harvests itself.** `harvest.py sweep` run from another session listed that session's
  own processes as the closed one's, and only the session knows what it skipped.
- **Asked at the close, not advised near it**: `close` does not run without `--left` or
  `--nothing-left`. What is left out by forgetting needs a slot to fill, not a reminder.
- **The record is a pointer, the plan holds the work.** A second list of open work would go stale.
- **How others do it**: firstmate's teardown refuses until the work has landed or the report exists,
  and its `stow` skill files what only the session knows before a reset. Gas Town's worker pushes,
  hands in its work and ends itself with one command, `gt done`. Orca keeps "the task is settled",
  "the session is asleep" and "the process is gone" apart, closes a worker's terminal after an
  accepted report unless told to keep it, and has its coordinator report per task. Agent
  Orchestrator does not close a finished worker. None of the four was found to give the user one
  list of what a whole job left, which is what `finish` prints.

**Settling what one started** (2026-12-26). The user: "i don't want to close the sessions myself. i
want whichever session orchestrator started it to make sure somehow - by talking to its subordinate
session i imagine - nothing is lost and close the subordinate session after the latter delivered all
its proceeds to the former". What four hours with fifteen sessions showed of the first version:

- **One waiter, which remembers.** Started again, it told the same again, unless each session was
  given a new mark by hand. It runs as a background command, like `gh run watch`: that wakes an idle
  driver, and it survived the driver's compaction, both seen that day.
- **Waiting for a merge ends by itself.** It is the most common state of a session that delivered.
- **A plan named as left has to be in a commit.** Of 71 items that 26 closed sessions left, 3 named
  a file that could no longer be found, all moved since. Only Markdown files are looked for.
- **One level.** Four of nine projects read for it stop there too: each level is a retelling, and a
  grandchild's driver can end or be compacted itself.
- **No list of what is left as a session's first act.** The brief has the deliverables, the record
  now keeps its path, and a list at the beginning would read as "I am done" to every command here.
- **A worktree is renamed before it is deleted.** `git worktree remove` forgets it even where a file
  could not be deleted; 2.7 GB stayed that way, held by the driver's own shell.

**A driver that is followed** (2026-12-26). One driver ran a job past the point where each turn was
expensive, with ten sessions under it, and could only hand the whole job away. A handover by hand
with `handover --take` showed what `--succeed` had to do:

- All ten moved, and all could be written to by name. The old driver could not: its name, "Main",
  clashes with the harness's own "main". So its address goes into the successor's first message.
- Seven of ten sessions held something from the old driver that stood in no file. Asking each one is
  a step of the first message.
- Background commands were the real tie (a merge queue, a wait on a page, a measurement, a
  subagent). They end with the session that started them, so the old driver stays until they have.
  It is not closed by a command.
- `wait` told the successor old news, because what was said is kept per driver. It is passed on.

**The ledger and the line** (2026-12-26). `tree` shows shares by list price, which is no bill: the
status line's figure is what the same tokens cost at API rates, and it starts from zero again when a
conversation is reopened.

**A full driver compacts** (2026-12-27). Until then `room`, `wait` and `finish` told a driver to
hand over to a fresh session once it held 300,000 tokens (`hand-over-at-tokens`), and again at the
end of each batch. The reason: every step reads the whole context again, and a session of the user's
that compacted from 568,000 tokens had lost much of it. Measured on 2026-12-26 over four to five
days on the author's machine, at list prices as a measure of shares:

- A handover cost $2.70 to $5.10 beyond the work, a compaction about $1.30. A driver after a
  handover saved 1 to 3 cents a reply and lived 54 to 83 replies, so it never earned that back.
- One evening's 472 replies, replayed: handing over at 300,000, $102; one session compacting at
  400,000, $78; at 600,000, $97.
- One driver ran about 35 hours over 12 compactions. One real loss was found in them, for $0.78.
- Drivers reached the line in half an hour to an hour: five followed each other within some three
  hours.

The user, 2026-12-27: "yes, drop the hand over at 300k rule". A driver saves its plan at 75% of its
context and lets the compaction come. Not known: whether quality suffers from more compactions,
since the replay priced tokens only. `handover --succeed` stays, for a job that changes its machine
or its kind, or when the user asks.

**Saved at work's end, not at 75%** (2026-12-28). In a controlled task, four sessions that wrote no
notes lost none of 480 planted facts and promises across 20 compactions. That is the best case, with
one run for each setting: eight real compactions read by hand kept every word of the user's but 71%
of the promises, 61% of the decisions and 55% of the findings, and the harm was small (7 cheap
losses in 162 details). The user chose to stop the watching, which costs interruptions and
allowance. So no brief starts `wait --own`, and `wait` says nothing of the caller's own context
unless it is named. A session writes findings and promises down when a piece of work ends, which a
next session needs in any case. The command stays. A driver still hears of the sessions it started,
for a counter's `fresh`.

## Workshops

The user, 2026-12-27: "i do want a persistent session in each repo, because i want to see all the
repos in herdr and be able to ask them things in there. we could think of each repo as a small
workshop where there's always someone at the counter, and the orchestrator session as the head
office that sends work to the workshops and gets deliveries back." A trial, on their word: "try with
your suggestions for a few days".

- **What was wrong**: work went out from worktrees and nothing brought it home. Main folders were
  behind by 148, 28 and 15 commits, and a release cut from one needed the user's yes to pull it.
- **One lasting session a repo had been weighed and not chosen** two days earlier: the conversation
  grows without end, and one model does everything. `fresh` and `--kind judge` answer those two.
- **`fresh`, not `/clear` and `/model`**: two things typed into a running program, and nothing shows
  that they took. A new process takes both on its command line, and its transcript says what it got.
- **The new terminal joins the tab before the old one leaves.** A Herdr tab goes with its last
  terminal, title and place with it (tried 2026-12-27), and so a failure also leaves the old one.
- **Signs**: a bell and a building, things of a shop, since sessions already have creatures. The
  reception bell, because the ringing one reads as a notification.

## The data of every job

The user, 2026-12-27: "as usual, make sure we keep all the data somehow and that we keep analysing
it to auto improve". The commands write the line, since an agent asked to record something forgets
it. Five judged jobs of a sort before anything is proposed: a judgement, not a measurement. An
answer not judged at `close` is kept as unjudged and never counted as a decision.

## Measuring the orchestration

The user, 2026-12-28: "make sure you keep working on the latest things we do in the tooling,
measure, self analyse, self improve". `measure.py` came of it. Its first run, over 25 hours, 91
sessions and $695 at list price on one Windows PC:

- **The week's pace was the costliest fault in time.** Twenty expensive agents spent 3% of the week
  in half an hour where 1% was left for it. The sessions told to stop then stood still, and for the
  next five hours the week was spent at half the rate it had room for. The rule to compare the two
  was written down that evening, in one session's notes, and nothing worked it out. Hence `pace`. It
  is opt-in as a limit, since a count of agents is what others set theirs by.
- **Whole per cents are coarse**, so a pace needs half an hour and more than one per cent of
  difference before it says anything.
- **What was suspected and is small**: wakes that changed nothing were 90 of 901, and under 2% of
  the cost. Reading contexts again beyond 400,000 tokens was 4%, beyond 300,000 some 11%.
- **What was wrong at first sight**: 35 of 162 full gates looked repeated with nothing changed. Read
  one by one, most were commit messages and process lists that only named the gate.

## Questions for the user

The user, 2026-12-22: "the most important next question, to me, is how questions are surfaced", and
to the proposal below: "yes, build it".

- **What was measured** over the 7 days before, on the author's machine. Of 124 answered dialogs, 7
  waited more than 30 minutes. Of 45 questions at the end of a reply, 10 did, and one had been open
  for two days: Herdr shows such a session as finished, and as idle once it was looked at. Plans
  held about 870 open questions, which nobody is shown.
- **Not a dialog while others work.** Claude Code hands a session its messages between tool calls,
  so a dialog should hold them back. This follows from the tool's description and was not tried.
- **A record, not only a line in a reply.** The next message pushes the reply away, and a closed
  session takes its question along. The record is what a sidebar can list.
- **`--otherwise` is required** because it shows whether it is a question at all: if the answer is
  "I would take the second one", take it.
- **`--title` is required, 32 characters at most.** The user, 2026-12-23, on the sidebar's list:
  "the questions will never fit on one line to read from there". A row there has room for about that
  much. Eight other tools were read for it: none shows the questions in its list, most only say that
  somebody waits.
- **A question can point to a decision record** (`ask --decision`, 2026-12-25). Questions stood in
  five places, and one asked here and on a record had two texts and two answers. The pointer holds
  no text, and it closes by reading the record, in the worktree it was asked in and in the main
  checkout, since the answer may come before or after the merge. The record is read as a file in the
  form `decisions/1`: this skill has to work without the one that writes it.
- **A tab's title has 24 characters at most, 14 letters if possible** (2026-12-25; 48 before). About
  14 letters show in Herdr, measured in the running app, and the rule for wording one comes from 137
  real names. Only a new session is checked, so older records can still be reopened and closed.
- **Plans' open questions stay out of the list.** Most are notes for work nobody has started.
- **From others**: T3 Code lists every open question over all its runs under "Needs you". firstmate
  treats a decision as "simply a task waiting on the captain" that outlives the session that found
  it. Agent Orchestrator takes the easy-to-undo step itself and comes to the user for a decision or
  a blocker.

## What nobody says again (2026-12-28)

The user: "some sessions might be done but not be reporting to this one". The switch to a head
office was not the cause. Three things were, read from the records that day:

- **Four finished sessions sat for a day.** Their driver had set each to
  `rest --for "the user to
  have read its end"`, which silenced it for good, and `wait` had said it
  once. The user drives by prompts and does not open each tab.
- **One had no driver and nobody could take it.** Its starter's job was over, so it was marked
  finished, while the starter still ran: `adopt` refused it and `tidy` only printed "still open" to
  whoever happened to run a command.
- **A driver kept its own finished session for 10 hours**, resting for an answer of the user's.

So `wait` repeats after four hours, the head office sees every driver's loose ends with their LEFT,
and a session nobody drives can be adopted. Four hours is a guess: often enough to be seen the same
day, seldom enough not to fill a driver's context.

## Close what is not working (2026-12-28)

The user: "keeping sessions around makes it much harder for me to gauge how spread out the work is
and how much parallel work is going on, and the orchestrator also loses context after a while". And
of a session that waits for their decision: better to close it and leave the question to the page of
open questions.

- Four finished sessions had rested 7 to 22 hours. So a rest for anything but a merge runs out, with
  or without a LEFT list, `room` and `job` lead with the `close` command, and `start` refuses while
  a finished session is neither closed nor resting.
- Measured the same day: of 10 open driven sessions, 8 worked and 2 rested until a merge. The limits
  count busy sessions only, so closing an idle one frees no slot: the gain is the user's overview
  and the driver's context. `room` now counts the states apart.
- Herdr reports no unsent typed text, so no guard looks for a draft.
- **A reply nobody has read no longer holds a session open.** The user drives by prompts and does
  not open each tab, so a session they had typed into waited for hours. `close` and `tidy` put their
  words and the last reply onto Crowley, and what they write there reaches whoever closed it. The
  half hour after a reply went with it. Kept: a session they look at or pinned, and one that was
  handed its job, which talks to them alone. Where Crowley is missing or refuses, the old rule
  holds, so no reply is lost.

## The keeper (2026-12-28)

The user: "let's rename counter to Keeper with the key". The one session in a repository's main
folder is its **keeper**, marked 🗝️; earlier entries here say counter. `--counter` still works, and
the records keep their `counter` key, so what was running needs no change.

## A tab that needs the user's own typing (2026-12-29)

The user typed "yes" into a session's tab and said of it: "this situation however should make the
agent creature red, like needs you". The permission check had refused a merge, the session ended its
turn waiting for a typed yes, and the tab showed it as done.

- A started session could not say it: `ask` sent it to its driver, and `ask --asked-by` by the
  driver marked the driver's tab. A driver cannot give that yes either. So `ask --here` records the
  question under the session that needs it.
- **It ends with the first thing the user types there**, noticed by any command that reads the
  questions, the driver's `wait` among them. An instruction alone would be forgotten, and a mark
  that stays after the answer teaches the user to pass over it. The price: when they type something
  else, the session has to ask again.

## Foreman, space names and old records (2026-12-29)

- The user named the session that drives a crew in one repo's main folder: "yes, rename it to
  Foreman". Head office works across repos, a Keeper looks after one repo with no crew, a Foreman
  runs a crew there and does the keeper's job.
- "the spaces should have the name of the repo, unless there is a clash": a worktree session in a
  repo with no space made one named after the worktree. Herdr calls a space after where its first
  terminal is, so the space is made from the main folder first, with a tab of its own that is closed
  once the session's is in it. Probed the same day: name and folder stay after that tab goes.
- "the keeper sessions are still called counter": records from before 2026-12-28 kept the title
  "Counter", which a tab took again on reopening. They are read as today's words.

## A trial that closed a space, and a wait that ran hot (2026-12-30)

- A started session ran `herdr-app do space.close`, confirmed, on the space that held its trial
  tabs. The space was another job's: its driver, nine sessions of its crew and two of the user's own
  ended with it, and nothing said so for twenty minutes. The user: "orchestration shouldn't close
  sessions that might still have useful things inside", "i don't want to reopen any session myself,
  ever". So the rule is in the skill and in every brief, trials get a space that `space` makes and
  only its maker closes, and `wait` says `GONE`. `herdr-app` itself still closes any space for
  anybody: only the app could refuse that.
- `reopen <name>` then brought back an old closed session of the same name, in the new one's
  worktree: it looked at closed records alone.
- One driver's `wait` used a third of a processor core: each look parsed every transcript whole,
  several times, and a driver's transcript is hundreds of megabytes. Over 320 MB of made-up
  transcripts one look took 6 s of processor time; reading only what was added it takes 0.03 s, and
  1.6 s for the first look at transcripts nobody has read.
