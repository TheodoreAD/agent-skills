---
status: planned
updated: 2026-12-26
source_repo: personal/ataraxia
source_session: 0d201c3f-76f7-4e86-a9e0-577107b2c1b8.jsonl
source_moment: 2026-12-26T18:54:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# Do our plans, our harvest and our orchestration work as one system, and is the concept right?

**The user, 2026-12-26**: "focus on our orchestration patterns and handovers. if the concept is flawed, push back where needed. if we're working against how claude operates efficiently, it's important to know." "i still want you to evaluate how session harvest, conveyor plans and agent orchestration work together, and how it compares to what the pros in the community are doing. this relates to memory and planning systems too. didn't we already start an effort for this?"

## What there is already: the answer to "didn't we already start"

In parts, and nobody has put them together. Read these before searching for anything new:

- **Our flow**: the store's agent-skills/2026-12-23-the-flow-of-long-unattended-work.md (plans, harvest and compactions, measured); 2026-12-25-how-well-plan-conveyor-works-for-us.md; 2026-12-25-how-one-person-works-with-many-agents.md (the user's side, with a trial that runs until 2027-01-08); this repo's plans/2026-12-26-a-driver-hands-over-and-one-ledger.md, 2026-12-26-the-driver-settles-its-sessions.md, 2026-12-23-many-cheap-agents-and-a-shared-limit.md; the review of session-harvest that the session `harvest-review` is about to publish.
- **What others do**: the dev vault, 30-resources/knowledge-tooling/: the-life-of-a-subordinate-session.md (nine projects read in the source), deciding-across-many-agents.md, indexing-agent-sessions.md, querying-a-knowledge-base-with-agents.md; 30-resources/context-window-size.md.
- **Material to dig into**: the store's _unscoped/2026-12-26-one-reader-and-a-small-store-over-agent-sessions.md. Its first question (shall it be built) is open; it is the user's.

## Measured by the driver on 2026-12-26 (four to five days, one machine, list prices as a measure of shares; the scripts are attached)

- **Drivers hand over far too often.** On that evening main-2 to main-6 followed each other within some three hours, and main-5 drove for 29 minutes. The rule is 300,000 tokens, and a driver reaches that in half an hour to an hour.
- **A handover against a compaction, 20 replies later**: 179,000 tokens after a handover (5 cases), 226,000 after a compaction near 367,000 (10, Opus), 265,000 after one near 567,000 (45, Opus). Those 21 replies cost $2.73, $4.03 and $4.31. **Not counted for the handover**: the old driver's writing and its tail, asking every session what is written nowhere, moved waits, the user writing into the wrong tab. So it is open which is cheaper.
- **A compaction itself leaves little**: 50,000 tokens from 367,000, and 74,000 from 568,000, on top of some 61,000 that every session starts with.
- **Waking a session that rested over an hour is cheap**: 26 times, $23 of $1,824. Resting sessions are no problem.
- **Of what all sessions spent, a message from another session set off 26 percent, a finished background command 24, the user or a brief 50.** A message costs $1.35 and seven replies on average.
- **Compactions cost little work**: the flow plan found cheap harm in 7 of 162 details. This was before the driver's job existed.

## To answer

1. **Should a driver hand over at all?** Compare on numbers and on what was lost: (a) handing over at 300,000 as now; (b) one lasting driver started with `claude --autocompact 400k`, whose plan is true at every moment; (c) a driver that stays small because it reads less (`lean-driver`, being built); (d) no lasting driver: each job driven by a script or a plan, and a fresh session for each decision. Count what the handover costs both sides, from the transcripts. The user's reason for handovers was a session that compacted from 568,000 to 185,000 at a limit of 600,000. Say whether the limit was the fault and not the compaction.
2. **What works against Claude**: caching, the 61,000 at every start, messages between sessions, waits in the background, skills loaded whole, rules read by every session. For each: what it costs, from data, and what to do. Leave out what costs under one percent.
3. **The three skills as one system**: who writes what, where, when, and who reads it. Follow three real things from birth to end through the transcripts and files (a decision of the user's, a finding, a piece of unfinished work). Where is a thing written twice, where nowhere, which text of which skill contradicts another, and what could go without loss? The size of the three skills counts.
4. **Against the community**, as of December 2026: what people who run many agents every day do about memory, planning and handing over, from their code and first-hand reports, not from summaries. Name the three best ideas we lack and the ones we have and they don't, with how sure each is. The vault's pages come first; search only for what they don't have.
5. **The verdict**: what to keep, change and drop, at most seven points, the most valuable first, each with its number and the way to undo it. Be blunt. "The concept is wrong here" is a wanted answer where it holds.

Out of scope: building any of it, and which model does what (the trial of other agents has its own plan, in herdr-tsukimori).

## Attachments
- `how_full.py` — committed, 3 KB, attached 2026-12-26
- `replay.py` — committed, 4 KB, attached 2026-12-26
- `wakes.py` — committed, 4 KB, attached 2026-12-26
- `after.py` — committed, 1 KB, attached 2026-12-26
