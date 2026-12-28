# Why session-harvest is as it is

The decisions that still hold, each with what it beat. What was cut on 2026-12-26 is in git:
`git log -- skills/session-harvest/references/`.

## What it is for

A session's end loses what is only in the conversation, and nothing reports what is still running.
The test for keeping something, _would a later session go wrong without it?_, comes from
[`melodykoh/learning-loop-skill`](https://github.com/melodykoh/learning-loop-skill), as does running
it by name: they found starting it from a description alone unreliable.

**No hooks and no schedule** (the user, 2026-11-29). The systems around `PreCompact` and `Stop`
hooks capture everything and judge nothing. An agent that knows what to run is the aim, here as in
every skill of this repo.

## No memory tier

No harness's memory store is a destination, for anything (the user, 2026-08-29). It is invisible to
other agents, to review and to other repos, and it ties the work to one vendor. Configuration
describes the harness; what describes the work is a plain file. An earlier wording explained why the
store is a poor home, and a session argued its way around the explanation. So it is stated as a ban.

## Plans belong to plan-conveyor

The harvest notices that a plan is stale and hands over. How a plan is corrected, moved or retired
is not repeated here.

## The checkpoint reads events (2026-12-23)

Eight agents checked every plan of one repo that day: 148 of 193 needed a correction and 69 had a
wrong status. Against that answer key, checks on a plan's text alone ("names a file that does not
exist") went on firing on corrected plans, which rightly mention their history. So a plan is listed
for events later than its own last edit. The list moved to `plan-conveyor` as `plans.py check` on
2026-12-26, in place of a command that compared a plan's status with the commits citing it and found
1% of the wrong statuses. Without the plans that only name a changed file it lists 69 of 193, 66 of
them rightly, with 90% of the wrong statuses; with them 113, 102 rightly, with 97%.

What the checkpoint asks for by name comes from eight automatic compactions read by hand: the
summaries kept every statement of the user, but 71% of the promises, 64% of the failed attempts, 61%
of the decisions and 55% of the findings.

**The checkpoint is for the next session (2026-12-28).** In a controlled task with planted wishes,
facts and promises, four sessions that wrote no notes lost none of 480 across 20 compactions, on
Sonnet 5.6 and Opus 5.6 at limits of 100k to 400k, while a fresh session with only the files knew
none of 16. Real sessions are messier, as the eight above show, so what a summary drops is still
asked for by name. The same day the user chose to have sessions save only when a piece of work ends,
and no longer watch for 75% of their context.

"Test again what you believe is impossible" comes from the same runs. One refused command became
"the shell is denied here". Single commands worked twice afterwards and the summaries said so, but
the belief went through twelve compactions and cost the session a part of every later answer and all
its commits.

## The review of 2026-12-26

342 runs on two machines were counted and 48 read whole.

- **41 of 48 wrote down something no file had.** Plans made in a harvest were opened later in other
  work about as often as any other plan (69% against 73%). That is what the skill is for, and it
  stayed.
- **Most checks found nothing.** Rows on processes, sockets, docker images, missing paths and the
  research library gave 6 real findings against 22 false alarms and 30 that led nowhere. Processes
  went to `leftovers.py`, which can tell whose they are; the others were cut.
- **A count of "gate green" claims was cut**: 121 runs, no false green. In eight cases the exit code
  had been hidden by a pipe, and each run again held. One line in SKILL.md asks for it.
- **Five of seven step references were never opened** in the 61 runs after the text was split
  (2026-12-10), and nothing got visibly worse. What they said is one page now, `judging.md`.
- **Improving the skill in every run is what grew it.** More than a third of the plans harvests made
  were about harvests. Learning from many sessions is a separate, occasional run instead: count with
  a script, read a sample whole, then change the skill.
- **Whose commit it is** was read from the receipts git prints, and `git commit -q` prints none. It
  is now read from the time of the call that made it, subagents' calls included.

## Who said it (2026-12-26)

A harvest carries the user's words into plans and rules, and over 24 transcripts `harvest.py`
labelled 448 distinct texts as theirs that no person wrote: 387 entries were other sessions'
messages, 51 compaction summaries, 6 first tasks of started sessions. It now goes by the
`origin.kind` Claude Code writes on each message, and by the text only where none is written (a
`queue-operation` entry holds no sender). A started session's first task is marked `human`, so it is
told by the two openings `parallel-agents-taudelta` writes; `plans.py migrate ledger` takes the same
rule. Not known: which versions of Claude Code write no `origin` on a queued message (the oldest in
the sample was 2.1.224), which is why the rules on the text stay.
