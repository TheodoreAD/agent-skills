---
status: landed
updated: 2026-12-26
source_repo: personal/ataraxia
source_session: dfdd6449-a4f3-4f4d-aeee-d966b59813dc.jsonl
source_moment: 2026-12-26T04:40:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# A resting session is reported again after a compaction

## Context

`sessions.py rest <name> --for "<what>"` marks a session that waits for the user, and
`sessions.py wait` then leaves it out. On 2026-12-26 between 05:43 and 06:39 `wait` ended four times
for such a session: "SESSION: rt-small: delivered 11 minutes ago, not closed", the same for
harvest-review and gf-setup, each marked before.

## Evidence

- The last reply was word for word the one read at the first mark, but `read` printed another read
  mark (rt-small f94799c6, then ca1ef106; harvest-review af06afcb, then b56f836c).
- Their context stood at 0% afterwards, where it had been at 52% for harvest-review: an idle session
  near its limit is compacted, which writes to its transcript and moves its last activity.
- Likely, not shown: resting ends as soon as the session has done something after `resting.since`,
  and a compaction counts as that.

Each time costs the driver a turn, at full context.

## Open questions

None.

## Recommended direction

Let resting end by what the session says or is told, not by any activity: a new reply or a new
prompt from the user or a peer. A compaction, a status line or a title is neither. The same for the
read mark, so that `close --read` is not refused after a compaction either. A test with a transcript
that gets a compaction's lines after the mark.

## Migrated to

`skills/parallel-agents-taudelta/scripts/sessions.py`: `said_or_told()` and `reading()`, with their
docstrings (commit 0069424); test `test_a_compaction_is_no_word_of_a_session`.
