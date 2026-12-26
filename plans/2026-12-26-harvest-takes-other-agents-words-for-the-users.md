---
status: in-progress
updated: 2026-12-26
---

# Harvest takes other agents' words for the user's

## Context

`harvest.py` finds what the user said, but labels much that they did not say as theirs. A harvest
carries the user's words on into plans and rules, so another session's proposal can end up recorded
as the user's decision.

Measured 2026-12-26 with the functions of `skills/session-harvest/scripts/harvest.py` over 24
session transcripts (part of a 949 MB sample). The truth is the `origin.kind` that Claude Code
writes on each message:

- **Found**: 277 of the 278 distinct messages of a person.
- **Labelled `user` or `mid-turn` and not a person's**: 448 distinct texts, in 13 of the 24
  sessions. Counted by entry, 387 are messages from other sessions (`<cross-session-message`), 51
  are compaction summaries, 6 are tasks a session was started with, 5 are idle notices. The rest are
  single cases.
- 315 of them are in one driver session.

**Why**: `queued_messages` reads `queue-operation` entries, which hold no sender, and
`classify_turn` judges by the text. It knows `<agent-message from=` and not
`<cross-session-message`. `user_turns` does not look at `isCompactSummary`.

**The other readers here were checked too**: `sessions.py` (`typed`) judges by origin and is right;
the three messages it drops start with `<hc>` and are Herdr's. `closing.py`, `leftovers.py`,
`audit.py` and `fitness.py` do not collect the user's words. `plans.py` only looks up the
transcript's path. `pr_scribe.py` and `library.py` read no transcript.

### Shown with a made-up transcript

```json
{"type":"user","uuid":"u1","sessionId":"s1","timestamp":"2026-12-01T08:00:00.000Z","isSidechain":false,"origin":{"kind":"human"},"promptSource":"typed","message":{"role":"user","content":"Paint the door blue."}}
{"type":"queue-operation","operation":"enqueue","timestamp":"2026-12-01T08:02:00.000Z","sessionId":"s1","content":"Make the window green too."}
{"type":"attachment","uuid":"u3","sessionId":"s1","timestamp":"2026-12-01T08:02:05.000Z","isSidechain":false,"attachment":{"type":"queued_command","prompt":"Make the window green too.","commandMode":"prompt","origin":{"kind":"human"},"humanTurn":true}}
{"type":"queue-operation","operation":"enqueue","timestamp":"2026-12-01T08:03:00.000Z","sessionId":"s1","content":"<cross-session-message from=\"pipe\" from-name=\"other\">\nThe roof should be red.\n</cross-session-message>"}
{"type":"attachment","uuid":"u4","sessionId":"s1","timestamp":"2026-12-01T08:03:05.000Z","isSidechain":false,"attachment":{"type":"queued_command","prompt":"<cross-session-message from=\"pipe\" from-name=\"other\">\nThe roof should be red.\n</cross-session-message>","commandMode":"prompt","origin":{"kind":"peer"},"isMeta":true}}
{"type":"user","uuid":"u5","sessionId":"s1","timestamp":"2026-12-01T08:04:00.000Z","isSidechain":false,"isCompactSummary":true,"message":{"role":"user","content":"This session is being continued. The user wants a blue door."}}
```

`user_turns` and `queued_messages` give today: the door as `user`, the summary as `user`, the window
as `mid-turn` and the **roof as `mid-turn`**. Right would be the door and the window alone.

## Open questions

- [UNVERIFIED: which versions of Claude Code write no `origin` on a `queued_command`. The oldest
  version in the sample is 2.1.224. Without an origin the text rules have to stay as the fallback.]

## Recommended direction

1. Judge by `origin.kind` where it exists: `human` is the user, `peer` another session, the rest the
   machine. Take the sender of a queued message from its `queued_command` attachment, and keep
   `queue-operation` for messages that never got one.
2. As the fallback by text, add `<cross-session-message` and `[Cross-session idle notice` to what is
   not the user.
3. Label `isCompactSummary` as `summary`.
4. Give other sessions' messages a kind of their own (`peer`) and count them, so the report says how
   many there were.
5. The transcript above becomes the test. The first test to change is the one on hand-backs in
   `tests/unit/test_harvest.py`.

## Progress

## Migrated to

- `skills/session-harvest/references/rationale.md`, "Who said it": the measurement, the rule, and
  what is not known.
- Not migrated: the made-up transcript, which is the test in `tests/unit/test_harvest.py`.

All five steps are done (2026-12-26, branch `harvest-words`). Two things differ from the plan:

- **`plans.py` reads the user's words too**: `migrate ledger` (`transcript_user_messages`) had the
  same fault, and takes the same rule. The plan said it only looks up the path.
- **A started session's first task is marked `origin.kind: human`** (seen on a session started on
  2.1.358). Both readers label it `task`, by the two openings `parallel-agents-taudelta` writes: the
  starter's words, not the user's own. A task from anything else still counts as the user's.

Not done: `capturing.md` and SKILL.md say nothing of the new kinds, because
`worktree-harvest-review` rewrites or deletes both; `turns` prints what it left out. The old
hand-back tests passed unchanged. No behaviour run.
