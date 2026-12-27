---
status: landed
updated: 2026-12-28
source_repo: # a private repo
source_session: dfdd6449-a4f3-4f4d-aeee-d966b59813dc.jsonl
source_moment: 2026-12-26T13:30:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# A driver that hands over before it is full, and one ledger of who works for whom

## The user's words (2026-12-26)

"this session is too large and when it compacts it drags along all the conversation, and fills up
half way almost i think. you need to weave this into our model for the orchestration skill. we
should also have a ledger of all the sessions and their relationships of sub/superordination, don't
you think? the problem is the main session needs to hand its work over to a new main session to
solve this, but not disappear, at it will still have to live while waiting to relay what comes from
its dependents to the new main session. or maybe it could let all of its dependents know that they
need to report to a new coordinator. look what the pros do and how best to solve this."

The same day: "it seems to me we are using opus everywhere, and sonnet 5.6 is quite capable too. our
tokens are draining faster than they should."

## Measured on that day, in the driver of a private game repo

- **Eleven compactions.** Each came at about 568,000 tokens and left about 185,000 (177,000 to
  192,000 over the last nine), a third of what fits. The transcript file has 253 MB.
- **A session started fresh begins at 65,000.** So every step of a compacted driver reads three
  times what a new one's does, and before the next compaction nine times.
- **The driver alone was 22 % of all that was spent** by the sessions seen in two days (list prices,
  a measure of shares only), more than any worker. Opus was 95 %, Sonnet 5 %.

## How others do it

From `~/vaults/dev/30-resources/knowledge-tooling/the-life-of-a-subordinate-session.md` (nine
projects, read in the source), and agent-deck's `internal/session/reports_to.go` read again:

- **The address is the role, not the session.** Gas Town's `gt handoff` replaces the session at will
  and keeps the work. agent-deck asks its registry at the moment of reporting who a record goes to
  (`ReportTargetID`), and falls back when that one is gone.
- **firstmate keeps what was reported until somebody has acknowledged it**, so a change at the top
  loses nothing.
- **agent-deck blocks its conductor's compaction and clears it**, relying on written state.
- **Claude Code's own teams cannot do it**: the lead is fixed for life.

## Recommendation

**The second of the user's two ways, with a short tail of the first.** The workers are told once who
drives them now, and later look it up themselves. The old driver stays only until each has answered
the new one and its own background commands have ended; then the new driver closes it. It does not
live on as a relay: every message it passes on would cost its whole context.

1. **`handover --succeed`**: the driver's whole job in one command, not each session by `--take`. It
   takes every open session of this one, resting ones too, their questions and their reasons;
   refuses while one of them could not be reached; and gives the new driver a page made from the
   records (`job`), beside the handover file.
2. **Who drives me: `sessions.py driver`**, run by a worker before it reports. It prints the address
   of whoever the record names now. `start`'s closing words say so in place of a fixed name. A
   driver called like another ("Main" twice) must not confuse it.
3. **The old one's tail**: a state of its own, `succeeded by <session>`. `job` lists what still
   hangs on it: workers that have not written to the new driver, background commands, a page that
   waits for the user's answer. When that is empty it can be closed, by the new driver. A message
   that still reaches it is passed on word for word, with nothing added.
4. **When**: at the first quiet seam after 300,000 tokens or after a finished batch, whichever comes
   first, and never by a compaction. `wait` and `room` say it, as they do for the workers' limits.
   Put the number in the config file.
5. **The ledger**: the records exist (`~/.local/state/parallel-agents-taudelta/sessions/`: driver,
   model, effort, reason, verdict, what was left), but `tree` shows only jobs that are not finished,
   and shares and costs are nowhere. `tree --all [--since]` with each session's parent, model, days,
   share of cost, and who succeeded whom, so that the user's question "who started whom, on what,
   and what did it cost" has one command. Subagents by count and model for each session.
6. **Models**: `start --model opus` asks for a reason and got one every time (18 of 25 since
   midnight). Say in `room` or `start` what share of the last day went to Opus, and what the
   verdicts say of Sonnet (14 of 15 "enough", one "more than needed"). No refusal: a number at the
   right moment.

## Before building

- **The driver of that repo hands over by hand first**, with `handover --take` as it is, and writes
  here what went wrong. That trial decides 1 to 4; begin with 5 and 6, which do not depend on it.
- Check the skill's words against its size: it must not grow. Sentences that a command makes
  needless go.
- (closed here: UNVERIFIED: that a session renamed or started as "Main" beside another "Main" is reached by its
  address, and that background commands of the old one do not end with its tab.]
- The skill is refused by an installer's security rating at the moment
  (plans/2026-12-26-the-orchestration-skill-is-blocked-by-its-audit.md): build and push, install
  nothing past it.

## Progress

Built in `skills/parallel-agents-taudelta/scripts/sessions.py` on 2026-12-26, on the branch
`worktree-succession`, gate green, not pushed:

- **The ledger** (point 5): `tree`, with `--since`, `--why`, `--left`. The driver asked for totals
  by model first, one line a session, and the rest behind flags.
- **Models** (point 6): the `models:` line in `room` and after an Opus start.
- **Who drives me** (point 2): `driver`, by the messaging socket in Claude Code's
  `sessions/<pid>.json`; `start`'s closing words use it.
- **When** (point 4): `hand-over-at-tokens` in the config, said by `room`, `wait` and `finish`.

Left: points 1 and 3 (`handover --succeed`, the old driver's tail), after the driver's trial by
hand; then the SKILL.md text and rationale (it must not grow, 32808 bytes before), where `finish`
and `hand over:` should name `--succeed`; then the full gate and the push.

(closed here: UNVERIFIED: that a session's `total_cost_usd` includes its subagents' cost.] (closed here: UNVERIFIED: the
address `driver` prints works on Linux.]

The trial's findings go below.

### The second handover, with `--succeed` (2026-12-26)

The first real run, by main-2 to main-3, after `lineage` and `dismiss` were added. What main-3 saw,
none of it built:

1. (closed here: DEFERRED: a process that stays while the wait on it changes hands (the decision page's listener)
   has no place in the handover.]
2. (closed here: DEFERRED: Herdr's exit notices still go to the old driver.]
3. (closed here: DEFERRED: the user wrote three times into the old tab; a sign there, "handed over to X, write
   there", would help.]
4. (closed here: DEFERRED: a time written from memory was wrong five times in an evening; print the clock where a
   time gets written down.]
5. (closed here: DEFERRED: `job` lists the old driver's unfinished background commands by id alone; give the
   command or its description.]

### The user on ending the old driver (2026-12-26, typed into main-3)

"close the other main tab when it's released all of its dependents. this should be something our
system can answer. once our system can reliably answer that, you may always close it without my
confirmation and rename yourself Main. again, think of my UX at all times."

[DECISION: `dismiss` asks for nobody's word and stays shut on anything it cannot tell for certain.
"Main" is the tab's title only; the session keeps its own name, by which it is written to.]

Built on branch `dismiss-sure`, after pull request 3. Two limits: a word counts as taken up once the
old driver has sent anything to its successor afterwards, whatever it said; and a session taken from
the first of two old drivers that only wrote to the second keeps the first open.

### Two more faults, from main-4

6. (closed here: DEFERRED: `room` and `start` count a session as an expensive agent at work while it only holds a
   background command (a CI watch blocked a start for minutes; `claude agents --json` said busy,
   ListAgents said shell). If the two cannot be told apart from the JSON, say so in the refusal.]
7. (closed here: DEFERRED: `close` ends a tab and Herdr then tells the starter "exited (exit 1)", which reads
   like a failure.]

### Where this stands (2026-12-26, 17:40 UTC)

- Pull request 3 is merged (main a33e8a6).
- Branch `dismiss-sure`: `dismiss` without the user's word, and the tab titles. Found after its
  first commit: it also accepted a session that had only handed one job over; now `--succeed` chains
  only.
- Next: the related gate and its commit; then, once decision-ledger's pin is on main, rebase, full
  gate, scan, push, pull request to the driver. Until then the driver does not run `dismiss`.

### State before the pull request (2026-12-26)

- All six deliverables are written: points 1 to 6, `references/rationale.md`, and SKILL.md (5612
  words before, 5607 after). The test that holds `TASK_RE` to the wording is in
  `tests/unit/test_sessions.py`, with its couplings. What the list below calls left is done, but for
  the gate, the push and the pull request.
- Open: no real `handover --succeed` has been run; Herdr's notices about a session still go to the
  old driver, and nothing here moves them; the user may still type into the old driver's tab.
- (closed here: UNVERIFIED: `total_cost_usd` includes what a session's subagents cost.]
- (closed here: UNVERIFIED: the address `driver` prints works on Linux.]

### State at about 84 % of the builder's context (2026-12-26)

- Points 1 and 3 are written on `worktree-succession` (`handover --succeed`, `job`'s list of what
  hangs on the old driver, the old driver starting nothing more). Commit follows its gate.
- Left: the SKILL.md text and `references/rationale.md` (SKILL.md was 32808 bytes and must not grow;
  the sentence about writing first to a driver called "Main" goes, `tree`/`job` item 7 and "Handing
  a job over" change), then full gate, scan, push by SHA, pull request.
- Also from main-2: after the handover, Herdr's notice that a session had ended came to the old
  driver and not the new one, and the user still wrote one question into the old tab.
- (closed here: DEFERRED: a test that reads `harvest.py`'s `TASK_RE` (and `plans.py`'s `TRANSCRIPT_TASK_RE`)
  against the opening words `sessions.py` writes, and fails when they part. After pull request 2 is
  merged into this branch.]

### The trial by hand, first findings (from main-2, 2026-12-26, 17:15 to 17:40)

1. `--take` moved all ten sessions, and all could be messaged by name. Nine answered or were at it;
   one (`lease-run`) had not yet.
2. The old driver could not be reached by its name: "Main" clashes with the harness's own "main",
   and the `Main [ref]` the error proposes was refused too. Only the `from` address of its first
   message worked. So the old driver writes first, or its address stands in the handover.
3. Seven of ten sessions held something from the old driver that stood in no file (merge conditions,
   what not to close, an install nobody owned). One question brought it out: "anything Main told you
   that is not written down?" Make it a fixed step of a handover.
4. The two texts contradict: the start text says the old session "does not wait for you and does not
   check on you"; the handover says it lives on until its background commands have ended.
5. Background commands were the real tie: a merge queue, a wait on a page the user was answering, a
   measurement, a subagent. The page moved cleanly ("stop yours", "stopped", "started", under two
   minutes). The queue, the measurement and the subagent stay with the old one until they end.
6. The old driver's scratch folder held the tools and state, and a copied file still pointed into
   it.
7. `rest` notes had gone stale (one session marked as waiting for answers it had long had).
8. `wait` repeated the old driver's news (what the user typed into a session a day before), because
   what was said is kept per driver.
9. The user asked the old driver nothing since. One thing had to be asked of it: which answers were
   replied to but not recorded.

More follows when the old driver closes.

#### What I take from it for points 1 and 3 (not built yet)

- `handover --succeed`: takes every open session of this one; puts the old driver's address
  (`address_of`) into the new one's first message; hands over what `wait` has said
  (`told/<session>.json`); clears or lists `rest` notes; names the old scratch folder.
- A fixed step, in the new driver's first message: ask each taken session what the old driver told
  it that stands in no file.
- One text for the old driver's tail in `handover_words` (no "does not wait for you" for a
  succession): it lives until its background commands and subagents have ended, writes first, then
  is closed by the new one.
- `tree`: `succeeded by`; `job`: what still hangs on the old one.

## Migrated to

- Built in: f1d5201, 534fc11, b2123f1, 3a9a428, f2046c6, 0a423ec.
- Still open: plans/2026-12-28-loose-ends-from-retired-plans.md, under orchestration.
- Not migrated: the reasoning and rejected alternatives above, read back with `plans.py archive`.
