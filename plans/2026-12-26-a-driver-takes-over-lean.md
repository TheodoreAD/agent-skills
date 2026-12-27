---
status: landed
updated: 2026-12-28
source_repo: # a private repo
source_session: 0d201c3f-76f7-4e86-a9e0-577107b2c1b8.jsonl
source_moment: 2026-12-26T18:40:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# A driver takes over lean, and stays lean

**The user, 2026-12-26**: "see if you can do something about what you read on handover efficiency in
the orchestration skill." Before that they asked why a driver stood at 170,000 tokens after half an
hour. In scope: what `parallel-agents-taudelta` makes a new driver read, and what a driver reads for
its workers. Out of scope: the compaction setting, which the user decides.

## Measured on 2026-12-26 (transcripts of four days on one machine, list prices as a measure of shares)

- **A handover starts at some 63,000 and does not stay there.** After its first 20 replies main-2
  stood at 142,000, main-3 at 238,000, main-4 at 178,000, main-5 at 169,000, main-6 at 181,000. An
  automatic compaction of an Opus session leaves 158,000 (median of 60). So today a takeover wins
  little over the compaction it replaces. Part of those 20 replies is real work; how much was not
  separated.
- **What main-6 read**, by its transcript, the largest first: this skill's SKILL.md (32,000
  characters), 200 lines of a design page (26,000), one shell call that joined a search with four
  other things (23,000), a repo's own skill for parallel work (21,000), one plan (20,000). The page,
  that plan, and two more plans were read to write one worker's brief, and the worker read them all
  again.
- **main-3 looked at five screenshots.** What they cost in tokens was not measured.

## Wanted

1. **A rule for writing a brief**: name the paths, and open a file only to check a fact the brief
   states, with a search or the lines it stands in. The worker reads the whole, not the driver. It
   belongs beside "Try every command in it, and look up every fact, before you send it", which today
   reads like an invitation to read everything.
2. **What a new driver reads, in the first message of `handover --succeed`**: the handover, `job`,
   and nothing else until a task needs it. Say which parts of this skill a driver needs at once. Try
   whether SKILL.md can be split, so that a driver who takes over loads a short part and opens
   "Across repos", "Worktrees" and "Handing a job over" when they come up. SKILL.md must not grow.
3. **Taking in results**: what a driver may leave to a reader (a long diff of documents, a page as
   the user sees it) and what it has to read itself. Today the rule is "read the diff, not the
   report". Keep that for code and for whatever cannot be undone, and propose what holds for the
   rest. A reader costs tokens too, so say from which size it pays.
4. **The number, seen**: `room` or `job` says what this session took in since it began, against a
   target for a finished takeover. 100,000 is the filing driver's guess, not a measurement: 61,000
   are fixed there, the handover file is some 4,000, the two skills some 13,000. Drop this if it
   needs more than a few lines.
5. **Proof**: the next real `handover --succeed` with the new text, its size after 20 replies beside
   the five above.

## Progress

Built on 2026-12-26 on the branch `worktree-lean-driver`:

1. **Done**: `references/briefs.md`, "Name the paths, and don't read them for the agent". The
   handover recipe says the same of the handover.
2. **Done**: SKILL.md went from 32,887 to 22,164 characters. `briefs`, `worktrees`, `across-repos`
   and `handing-over` are references, named in a table by task. A successor's first message says to
   run `sessions.py job`, read nothing else, and load the skill only when it starts, closes or asks.
3. **Done**: "Taking in what they made": code, instructions and what cannot be undone are read by
   the driver; documents from 20,000 characters may go to a Haiku reader, from 40,000 to a Sonnet
   one. The numbers are in `references/rationale.md`.
4. **Done**: `job` says what a successor holds, beside `TAKEOVER_AIM` (100,000, a guess). `job` also
   names the old driver's background commands by their description (fault 5 of
   `2026-12-26-a-driver-hands-over-and-one-ledger.md (retired)`).
5. **Prepared**: see "Proof".

Sentences that a command makes needless were cut from SKILL.md: what `close` asks for when it
refuses (the LEFT list, `--answered`, `--unreviewed`, `.worktree-rebuildable`), what the old driver
does after `--succeed`, and where the status files are.

Added on the driver's word the same day: the saving step of
`2026-12-26-one-system-for-plans-harvest-and-orchestration.md` (`wait --own`, the driver's mark 75).
It also answers fault 6 of the handover plan for this one wait: `room` no longer counts it.

Merged as pull request 5 (`5f74295`) on 2026-12-26, after the full gate on `efab548`. **Not
installed**: `npx skills update` refused it with `SKILLS_AUDIT_BLOCKED` (Snyk, critical), which is
`2026-12-26-the-orchestration-skill-is-blocked-by-its-audit.md` (retired). The older installed copy stays, so
nothing above reaches a session that loads the installed skill.

`reader_cost.py` beside this plan gives the reader's start size again
(`python3 reader_cost.py <days>`). The count of characters by `replay.py` takes a picture as its
base64 text, so it is no measure where screenshots were read.

## Proof

Open until the next real `handover --succeed` made with this text installed. Whoever next works on
this plan measures; the new driver does nothing extra.

1. When the successor has had 20 replies, run
   `python3 plans/2026-12-26-a-driver-takes-over-lean/how_full.py 2` and take its row: "start k" and
   "after 20".
2. Run `python3 plans/2026-12-26-a-driver-takes-over-lean/replay.py 2` for what it read first, after
   adding its name to the list in `main()`.
3. Write one row below, then judge: under 100,000 after 20 replies closes this plan. Above it, say
   what it read that no task needed.

| Successor  | Start | After 20 | Read before its first task |
| ---------- | ----- | -------- | -------------------------- |
| **main-2** | ~63k  | 142k     | old text                   |
| **main-3** | ~63k  | 238k     | old text, five screenshots |
| **main-4** | ~63k  | 178k     | old text                   |
| **main-5** | ~63k  | 169k     | old text                   |
| **main-6** | ~63k  | 181k     | old text                   |

## To know

- `harvest-review` is about to publish in this repo, and each push to main before it costs that
  session half an hour. Work on a branch, and run the full gate only after it has published.
- plans/2026-12-26-a-driver-hands-over-and-one-ledger.md (retired) there holds what was built today and seven
  faults of the first real handover. Fix those that lie on the way; leave the rest.
- Whether the skill can be installed depends on its audit
  (plans/2026-12-26-the-orchestration-skill-is-blocked-by-its-audit.md). Nobody goes around it.

## Attachments

- `how_full.py` — committed, 3 KB, attached 2026-12-26
- `replay.py` — committed, 4 KB, attached 2026-12-26
