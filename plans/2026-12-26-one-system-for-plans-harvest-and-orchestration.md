---
status: in-progress
updated: 2026-12-26
source_repo: # a private repo
source_session: 0d201c3f-76f7-4e86-a9e0-577107b2c1b8.jsonl
source_moment: 2026-12-26T18:54:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# Do our plans, our harvest and our orchestration work as one system, and is the concept right?

**The user, 2026-12-26**: "focus on our orchestration patterns and handovers. if the concept is
flawed, push back where needed. if we're working against how claude operates efficiently, it's
important to know." "i still want you to evaluate how session harvest, conveyor plans and agent
orchestration work together, and how it compares to what the pros in the community are doing. this
relates to memory and planning systems too. didn't we already start an effort for this?"

## What there is already: the answer to "didn't we already start"

In parts, and nobody has put them together. Read these before searching for anything new:

- **Our flow**: the store's agent-skills/2026-12-23-the-flow-of-long-unattended-work.md (plans,
  harvest and compactions, measured); 2026-12-25-how-well-plan-conveyor-works-for-us.md;
  2026-12-25-how-one-person-works-with-many-agents.md (the user's side, with a trial that runs until
  2027-01-08); this repo's plans/2026-12-26-a-driver-hands-over-and-one-ledger.md (retired),
  2026-12-26-the-driver-settles-its-sessions.md (retired),
  2026-12-23-many-cheap-agents-and-a-shared-limit.md (retired); the review of session-harvest that
  the session `harvest-review` is about to publish.
- **What others do**: the dev vault, 30-resources/knowledge-tooling/:
  the-life-of-a-subordinate-session.md (nine projects read in the source),
  deciding-across-many-agents.md, indexing-agent-sessions.md,
  querying-a-knowledge-base-with-agents.md; 30-resources/context-window-size.md.
- **Material to dig into**: the store's
  _unscoped/2026-12-26-one-reader-and-a-small-store-over-agent-sessions.md. Its first question
  (shall it be built) is open; it is the user's.

## Measured by the driver on 2026-12-26 (four to five days, one machine, list prices as a measure of shares; the scripts are attached)

- **Drivers hand over far too often.** On that evening main-2 to main-6 followed each other within
  some three hours, and main-5 drove for 29 minutes. The rule is 300,000 tokens, and a driver
  reaches that in half an hour to an hour.
- **A handover against a compaction, 20 replies later**: 179,000 tokens after a handover (5 cases),
  226,000 after a compaction near 367,000 (10, Opus), 265,000 after one near 567,000 (45, Opus).
  Those 21 replies cost $2.73, $4.03 and $4.31. **Not counted for the handover**: the old driver's
  writing and its tail, asking every session what is written nowhere, moved waits, the user writing
  into the wrong tab. So it is open which is cheaper.
- **A compaction itself leaves little**: 50,000 tokens from 367,000, and 74,000 from 568,000, on top
  of some 61,000 that every session starts with.
- **Waking a session that rested over an hour is cheap**: 26 times, $23 of $1,824. Resting sessions
  are no problem.
- **Of what all sessions spent, a message from another session set off 26 percent, a finished
  background command 24, the user or a brief 50.** A message costs $1.35 and seven replies on
  average.
- **Compactions cost little work**: the flow plan found cheap harm in 7 of 162 details. This was
  before the driver's job existed.

## To answer

1. **Should a driver hand over at all?** Compare on numbers and on what was lost: (a) handing over
   at 300,000 as now; (b) one lasting driver started with `claude --autocompact 400k`, whose plan is
   true at every moment; (c) a driver that stays small because it reads less (`lean-driver`, being
   built); (d) no lasting driver: each job driven by a script or a plan, and a fresh session for
   each decision. Count what the handover costs both sides, from the transcripts. The user's reason
   for handovers was a session that compacted from 568,000 to 185,000 at a limit of 600,000. Say
   whether the limit was the fault and not the compaction.
2. **What works against Claude**: caching, the 61,000 at every start, messages between sessions,
   waits in the background, skills loaded whole, rules read by every session. For each: what it
   costs, from data, and what to do. Leave out what costs under one percent.
3. **The three skills as one system**: who writes what, where, when, and who reads it. Follow three
   real things from birth to end through the transcripts and files (a decision of the user's, a
   finding, a piece of unfinished work). Where is a thing written twice, where nowhere, which text
   of which skill contradicts another, and what could go without loss? The size of the three skills
   counts.
4. **Against the community**, as of December 2026: what people who run many agents every day do
   about memory, planning and handing over, from their code and first-hand reports, not from
   summaries. Name the three best ideas we lack and the ones we have and they don't, with how sure
   each is. The vault's pages come first; search only for what they don't have.
5. **The verdict**: what to keep, change and drop, at most seven points, the most valuable first,
   each with its number and the way to undo it. Be blunt. "The concept is wrong here" is a wanted
   answer where it holds.

Out of scope: building any of it, and which model does what (the trial of other agents has its own
plan, in herdr-tsukimori).

## Progress

- 2026-12-26, questions 1 and 2 measured (`events.py` makes a small extract of five days of
  transcripts in seconds; the others read it: `carried.py`, `handover_cost.py`, `four_ways.py`,
  `overhead.py`, `timeline.py`). First numbers:
  - **A handover costs $2.70 to $5.10 beyond the work, $4.50 in the middle** (old side $1.1 to $3.3,
    new side some $0.9, workers $0.6 to $2.6); **a compaction about $1.30**. A driver after a
    handover saves 1 to 3 cents a reply, and lived 54 to 83 replies, so it never earned it back.
  - The evening's 472 replies done four ways: handing over at 300k $102, one session at the setting
    400k $78, at 600k $97, a fresh session for each 4 replies $118, for each 15 $67.
  - The long-lived driver ran about 35 hours and 1,923 replies over 12 compactions, and the user
    never said it had forgotten something.
  - All of it: main sessions $4,706, subagents $2,070. Contexts above 400k take 38 percent of the
    main sessions' cost; rules and skill list 8.
- 2026-12-26, all five questions answered on the page
  `30-resources/knowledge-tooling/plans-harvest-and-orchestration-as-one-system.md` of the dev
  vault, with the tables, sources and what is weak. The verdict is below. No skill was changed.

- 2026-12-26, later: the driver passed on the user's questions on compactions ("doesn't compacting
  often lose data? do we save to plans just before and just let it happen? ..."). Answered on the
  page, by `compactions.py` and four readers: **400k for Opus 5.6 and for Sonnet 5.6**; one real
  loss in the long driver's 12 compactions, for $0.78; no plan written in 57 of 226 stretches
  between compactions; what stays does not grow (+1k a step). The loss does not change the value.
  Not read for losses: main-2, whose one compaction came a minute after its last save.

- 2026-12-27, the session `one-driver` (branch `worktree-one-driver`), after the user's "yes, drop
  the hand over at 300k rule": the rule is out (`9275d8f`). Then the other steps that need no
  decision, ticked below. The step on subagent costs fell: the status line's figure, which `tree`
  shows, already holds them. Over this machine's sessions with many subagents, the status figure was
  up to 7.4 times what the main transcript alone adds up to, and 1.07 times main and subagents
  together in the clearest case. The other figures are lower, since a reopened session counts from
  zero. Merged and pushed at `ac2c2b2`, CI green on Linux and Windows. `session-harvest` is
  installed; `parallel-agents-taudelta` is still refused by its audit
  (`2026-12-26-the-orchestration-skill-is-blocked-by-its-audit.md (retired)`). Left: the 400k
  setting, the user's to decide, and `--autocompact` for started sessions, which hangs on it.

## Verdict, and what follows for this repo

**Handing a driver over because it has grown is the wrong concept.** The rest holds: one driver, one
level of workers, plain-file plans, closing with proof. Most valuable first, each with its number
and the way back:

1. **Opus compacts at 400k, not 600k, and every session is told to save at 75%**: 16 percent less
   (replayed, with what is read again), for twice as many compactions. Back: `/autocompact 600k`.
2. **No handover for size**: $102 against $78 for the same evening. A driver hands over when the job
   or the model changes, or when it goes wrong. Back: `hand-over-at-tokens`.
3. **No handover file beside the plan**: 42 commits in under four hours. The user's words go to the
   plan or the decision record, the state comes from `job`. Back: git.
4. **A loose end gets an owner or a no**: 46 `[DEFERRED:]` lines wait in 17 plans here. Back: git.
5. **Halve what every session reads**: rules and skill list are 8 percent of the main sessions.
   Back: git.
6. **Keep** one driver, one level, `wait`, closing with proof, and the shortened harvest. Merge the
   branches that shorten the skills; build nothing more for succession.
7. **Count subagents**: 31 percent of the cost was in no count of ours. Nothing to take back.

What each would change here. Begun: the saving part of the first, on 2026-12-26, on the branch
`worktree-lean-driver` (`sessions.py wait --own`, told by `start`; the driver's own mark is 75). The
line in `session-harvest`'s checkpoint for sessions the user opens is not built.

- [x] **First, and small** (the start's words: 2026-12-26; the line in `session-harvest`:
      2026-12-27): `place_words` or the closing words of `start` say: "Run
      `sessions.py wait --context "this session=75" --window 101` in the background. When it ends,
      commit, make your plan true, and start it again." `context_marks` drops the 90 for a driver's
      own context: at a setting of 400k it leaves 2 replies, and none in 19 of 90 cases; 75
      leaves 16. No hook. Sessions the user opens get the same line in `session-harvest`'s
      checkpoint.
- [x] `skills/parallel-agents-taudelta/scripts/sessions.py`: `room`, `wait` and `finish` stop
      telling a driver to hand over at `hand_over_at`; the default goes out of reach.
      `references/handing-over.md` says when a handover is right. `handover --succeed` and `dismiss`
      stay as they are.
- [ ] `sessions.py start` and `handover` pass `--autocompact 400k` for Opus, if the user keeps 600k
      as the setting for their own sessions.
- [x] `job` prints the plan's path and its next step, so that no second file is needed
      (`job --plan <file>`, named once; the next step is the first unticked box).
- [x] One home for a question to the user: the decision record where a repo has them, else `ask`.
      `session-harvest`, `plan-conveyor` and `parallel-agents-taudelta` each say that, in the same
      words.
- [x] One form for the last report of a started session, the LEFT list, sent once. `session-harvest`
      names it in place of its own form there.
- [x] `guide retire` and the checkpoint list `[DEFERRED:]` lines by the file or tool they name, for
      the driver to give away or strike. In words only: no command groups them.
- [x] ~~`tree` adds the cost of a session's subagents, from their transcripts.~~ Not built: the
      status line's figure holds them already (Progress, 2026-12-27).
- [x] The retired plan on who said what in a transcript
      (`2026-12-26-harvest-takes-other-agents-words-for-the-users.md`): now in
      `skills/session-harvest/references/rationale.md`.

## Counting later whether sessions really save

Two weeks after the text is installed, from this plan's folder:

    python3 events.py 14 <an empty folder>
    python3 compactions.py <that folder>

Read the block "the plan at the moment of a compaction": how many compactions had no plan written
since the one before (57 of 226 on 2026-12-26), and how many minutes and replies lay between the
last write and the compaction. Saving works when the first falls towards none and nine in ten of the
minutes lie well under the 38 of the long driver. To see that the wait was started at all, search
the extract's calls for `--own`.

## Open questions

[DECISION: drivers stop handing over for size. The user, 2026-12-27: "yes, drop the hand over at
300k rule". Measure again two weeks after the install, with `handover_cost.py`.]

- [NEEDS CLARIFICATION: Shall the setting for Opus go from 600k to 400k for all sessions?
  Recommended: yes. Without an answer it stays at 600k.]
- [UNVERIFIED: that quality does not suffer from more compactions. The replay prices tokens only.]

## Attachments

- `how_full.py` — committed, 3 KB, attached 2026-12-26
- `replay.py` — committed, 4 KB, attached 2026-12-26
- `wakes.py` — committed, 4 KB, attached 2026-12-26
- `after.py` — committed, 1 KB, attached 2026-12-26
- `events.py` — committed, 9 KB, attached 2026-12-26
- `carried.py` — committed, 6 KB, attached 2026-12-26
- `handover_cost.py` — committed, 6 KB, attached 2026-12-26
- `four_ways.py` — committed, 3 KB, attached 2026-12-26
- `overhead.py` — committed, 5 KB, attached 2026-12-26
- `timeline.py` — committed, 2 KB, attached 2026-12-26
- `trace.py` — committed, 4 KB, attached 2026-12-26
- `compactions.py` — committed, 9 KB, attached 2026-12-26
