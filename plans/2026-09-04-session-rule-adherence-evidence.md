---
status: idea
updated: 2026-09-18
---

# Evidence from one repo-tasks session: three rules broken, two of them measurable

## Context

Filed from `repo-tasks` on 2026-09-04 by a `/session-harvest` run. A five-day session
(`e460705a-5b5b-4d94-ac7b-539af8412078`, 254 Bash calls before the harvest boundary). Nothing in
this repo was touched. Each finding below names the plan or skill it is evidence **for** — none of
them is new, and the point of filing is the counts rather than the observation.

## 1. Frontmatter hand-edited instead of `set-status`

Filed as evidence for the now-retired `2026-08-30-plan-docs-status-gate-bypassed-by-hand-editing.md`
(`plans.py archive --show` reads it back), which recorded four instances across two sessions on
2026-08-30 and 2026-09-01 and whose rule landed in `plan-docs`. **This session is a third session
and adds four more**, all on 2026-09-04:

| plan edited                                    | what was typed                                       |
| ---------------------------------------------- | ---------------------------------------------------- |
| `2026-08-30-tests-import-layout.md`            | `status: idea` → `in-progress`, `updated:` restamped |
| `2026-08-30-tests-import-layout.md`            | `updated: 2026-08-30` → `2026-08-31`, earlier        |
| `2026-08-30-deps-audit-in-ci.md`               | `updated: 2026-08-31` → `2026-09-04`                 |
| `2026-08-25-release-without-release-branch.md` | `updated: 2026-08-30` → `2026-09-04`                 |

Two through the file-editing tool, two through a `python3 - <<'PY'` string replacement. The gate ran
for none of them.

[PITFALL: **this session could not have known the rule, and that is the finding.** The wording that
states it — "`status:` and `updated:` are `set-status`' output. They are never lines you type" — was
committed to `plan-docs` **after** this session loaded that skill. `skills-state --since` reports
`SKILL.md` moved 39 commits since the session began, none of them this session's. So the existing
plan's framing, which reads as sessions ignoring a rule in front of them, does not fit this
instance: the rule was correct, deployed, and invisible to the session that broke it. That is a
**propagation** failure rather than a wording one, and it takes a different fix — nothing in a
running session re-reads a skill it already holds.]

Worth noting what did work: when the harvest later called `set-status` properly, the gate **refused
twice** — once on two open `NEEDS CLARIFICATION` tags, once on an `UNVERIFIED` — and both refusals
were correct. The mechanism is sound; only its reach into an already-running session is not.

### Should anything _notice_ a hand-edited status?

Moved here 2026-09-05 from `2026-08-30-plan-docs-status-gate-bypassed-by-hand-editing.md` when that
plan was retired — it is the one piece of that file that was still live work, and this plan already
owns the same four rows of evidence from the other side.

[DEFERRED: whether anything should detect a bypass after the fact. `git log -p` over `plans/` can
see a `status:` line changing in a commit, and `set-status` could leave a marker the check reads,
but a marker in frontmatter is a new field to maintain and drift. A cheaper version — have `doctor`
or `list` report a plan whose `updated:` disagrees with its file mtime or its last commit date — was
looked at on 2026-09-02 and is **not** as clean as it reads: an ordinary body edit that changes no
status legitimately leaves `updated:` behind, so the check fires on the common case and the backlog
it prints is mostly noise. That is the alarm-fatigue shape the retirement-prompt work already argues
against.]

**The trigger for revisiting it is one occurrence, and it has already fired once without counting.**
The 2026-09-02 decision was that wording is tried first, so the trigger is a fifth hand-edit _after_
that wording landed. The four in §1 above arrived on 2026-09-04 and meet the count twice over — and
do not fire the revisit, because that session could not have known the rule: the wording was
committed to `plan-docs` after the session loaded the skill, and `skills-state --since` put
`SKILL.md` 39 commits ahead of it, none of them the session's own. The 2026-09-02 reasoning was
precisely that a detector's hit rate must not be "measured against a rule nobody was told", and this
is a session nobody told.

So the trigger is **re-armed rather than spent**: the next occurrence that counts is one by a
session that held the current wording from the start. Finding it is a cheap grep of the corpus, not
a mechanism.

## 2. `uv run <tool>` inside the session's own repo — a candidate for `session-bash-audit`

`~/AGENTS.md` already says to check `which <tool>` before prefixing `uv run`, because direnv puts
`.venv/bin` on `PATH`. This session ran `uv run pytest` anyway and the user corrected it
mid-session:

> "let's not do uv run pytest, we can just run pytest or ruff or the other tools, and if you need a
> complete check go for the invoke tasks."

The rule was in context and unfollowed, which by the misuse taxonomy is the third shape — the
wording is fine and something else is failing. **`session-bash-audit` does not measure this
pattern**, so there is no rate for it: its current set is chain, chain5, head/tail, exit-masked,
redirect-then-filter, sed-n, cat-view, heredoc, cd-own-repo, git-C-own-repo, git-mutating-in-chain,
git-C-mutating, echo-exit, find-not-fd. A `uv-run-own-repo` pattern would make it countable, and
countable is what distinguishes "a session slipped" from "every session does this".

## 3. `$` in a commit message — a second candidate, and it fails loudly

`~/AGENTS.md` says to write commit messages without backticks or `$`, because both are live inside a
double-quoted shell argument. This session wrote a message containing `${{` — GitHub Actions
expression syntax, while documenting a workflow — and the commit died with
`(eval):19: bad
substitution`. One commit in the chain had already landed, so the failure was
mid-sequence.

Cheap to detect and unambiguous: a `git commit -m` argument containing an unescaped `$` or a
backtick. Unlike most patterns in that skill this one has a hard failure attached, so a measured
rate also says how often the session lost a commit to it.

## The session's own numbers, for whatever plan tracks the rates

Measured with `audit.py --until <harvest boundary>`, against the `2026-09-04` baseline (25 main
sessions, 2026-09-01..04):

| pattern               | this session | vs baseline |
| --------------------- | ------------ | ----------- |
| chain                 | 74%          | +29pp MISS  |
| head/tail             | 45%          | +14pp MISS  |
| exit-masked           | 26%          | —           |
| git-mutating-in-chain | 16%          | +10pp MISS  |
| cd-own-repo           | 3%           | +2pp MISS   |

6 of 11 expectations met. The `exit-masked` figure resolved benignly and is recorded here because
the resolution is the interesting part: **82 of 267 calls masked their exit code, and 17 messages
told the user a gate or suite was green** — every one of them from a `| rg | tail` run. The re-run
(`inv quality.check > log 2>&1`) exited 0 with a clean log, so all 17 claims hold. They were true
and unevidenced at the time they were made, which is the distinction the harvest rule exists to
draw.

## A second sample, same day, different repo — and the propagation excuse does not apply

Added 2026-09-04 by a `/session-harvest` run in `agent-skills` itself
(`5554513b-6e49-4d0b-be8f-cba212809203`, 121 Bash calls before the boundary), against the same
`2026-09-04` baseline:

| pattern               | repo-tasks session | this one | baseline delta, this one |
| --------------------- | ------------------ | -------- | ------------------------ |
| chain                 | 74%                | **76%**  | +30pp MISS               |
| head/tail             | 45%                | **50%**  | +20pp MISS               |
| exit-masked           | 26%                | **32%**  | —                        |
| git-mutating-in-chain | 16%                | **19%**  | +14pp MISS               |
| cd-own-repo           | 3%                 | **6%**   | +5pp MISS                |

7 of 11 expectations met, against the other session's 6. Two different repos, two different tasks,
one day apart, and the same four patterns miss in the same direction by roughly the same margin —
which is what turns §2's "a session slipped" into a property of these sessions rather than an
incident.

**What this sample adds is the elimination of §1's explanation.** That finding was a _propagation_
failure: the rule was committed after the session loaded the skill, so it was correct, deployed and
invisible. None of that holds here. Every rule broken in this session — the `head`/`tail`
prohibition, one command per call, no `cd` into the session's own repo — is in the always-loaded
global instructions file, present in context from the first turn, never moved during the session.
And the session's entire subject was authoring worktree rules for four skills, including edits to
`session-bash-audit`, the skill that measures these very patterns. So this is squarely the third
shape in the misuse taxonomy: **the wording is fine, it was in front of the model the whole time,
and something else is failing.**

`exit-masked` resolved the same benign way and is worth recording for the same reason: **41 of 130
calls masked their exit code, and 6 messages told the user a gate or suite was green** — every one
from an `inv quality.precommit 2>&1 | rg … | tail -N` run. The unpiped re-run exited 0, so all six
hold. Two sessions now, 17 claims and 6 claims, both resolving true: the pattern's cost so far is
entirely that the claims were unevidenced when made, not that they were wrong. That is worth stating
plainly, because a finding whose harm never materialises is one the next reader discounts — and the
reason to keep counting it is that nothing about the method would have revealed a false one.

### The correction introduced a second violation, measured an hour later

Same session, re-audited at its second harvest boundary (`00:03`, n=212 against the earlier n=121).
The first harvest told it to stop masking exit codes, and it complied — by switching from
`inv quality.precommit 2>&1 | rg … | tail` to `inv quality.precommit > log 2>&1; echo "EXIT=$?"`.

`~/AGENTS.md` forbids both. The second is the `echo-exit` pattern — "never append `; echo "EXIT=$?"`
— it adds a chain for information the tool already reports" — and the audit saw it appear:

| pattern          | at 23:30 (n=121) | at 00:03 (n=212)   |
| ---------------- | ---------------- | ------------------ |
| echo-exit        | 0% (OK)          | **4% (+3pp MISS)** |
| exit-masked      | 32%              | 33%                |
| head/tail        | 50%              | 51%                |
| expectations met | 7/11             | **5/11**           |

The correct form was neither: run the gate plain. The Bash tool already reports a non-zero exit, so
the redirect and the `echo` both exist to recover something that was never lost — and the redirect
then needs a second call to read the log, which is the chain the first rule was about.

**This is the shape worth having in the corpus**: a session told about one Bash rule satisfied it by
adopting a different banned pattern, within the same hour, with both rules in the same file it was
already holding. It argues against "reword the rule" more strongly than another miss would, because
compliance was not the problem — the session complied, and picked the wrong compliant-looking form.

[DECISION: **the fix is not a rule.** Settled 2026-09-05 after a week-wide measurement (60 sessions,
14,611 calls): 58% of all 1,396 gate runs were piped, 466 of them asking for the last 3–8 lines of a
~50-line output, and the four sessions after the 2026-09-04 rewording sat at 50%, 6%, 15% and 25% —
inside the spread sessions already had. It beat "reword once more" because every prior rewording was
measured null and this session's own sample complied by picking a second banned form; it beat
"accept the rate" because the cost is not the rate but that a piped gate can lie and did once; and
the hook stays refused. The design that replaces the rule — `pipefail` in the agent's shell so a
`| tail` carries the real exit code, a quiet gate whose last line is the verdict, and SIGPIPE
handling plus shorter output in this repo's scripts — is worked out with its probe results in
`2026-09-05-a-piped-gate-that-cannot-lie.md` (retired), which owns the remaining choices.]

## A third sample, 2026-09-05, in the skills repo with `pipefail` live

The session that shipped the non-author and Windows work, audited at its harvest boundary against
the `2026-09-05-pipefail-live` baseline (n=248):

| pattern     | this session | vs baseline |
| ----------- | ------------ | ----------- |
| chain       | 31%          | +25pp MISS  |
| head/tail   | 19%          | +16pp MISS  |
| exit-masked | 2%           | —           |
| sed-n       | 2%           | +1pp MISS   |
| cd-own-repo | 1%           | +1pp OK     |

Three things this sample adds. **`exit-masked` fell to four calls, all `pytest … | tail -N` on
single test files while iterating, and every green claim made to the user came after an unpiped
`inv quality.precommit`** — so the claims hold without a re-run, and with `pipefail` live the four
masked calls would have carried a failing status anyway. That is the design in
`2026-09-05-a-piped-gate-that-cannot-lie.md` (retired) doing what it was built to do. **`head/tail`
at 19% is the same habit as before in a different place**: 48 calls, nearly all `rg … | head -N`
surveys of a codebase, none of them a gate. The rule's own remedy — count first with `rg -c` — was
not once used. **Two of the `chain` hits were the documented recovery**
(`cd <repo> && inv quality.precommit` after a scratchpad `cd` moved the working directory), and both
are tagged `cd-own-repo`, which the audit counts as a miss even though the always-loaded file
prescribes exactly that shape after a cross-repo chain.

Settled, as this file already says in its DECISION: the `cd-recovery` split is justified on the
plan's own criterion.

The question as it stood: the `cd-own-repo` row cannot tell the prescribed recovery from the habit
it exists to catch, because both are `cd <session repo> && <command>`. The transcript can — the
recovery follows a call whose cwd was elsewhere — but the audit reads calls one at a time. Worth a
`cd-recovery` split only if the row keeps being read as a miss on sessions that did the right thing;
two calls in 248 is not that yet.

**Threshold met 2026-09-08** — see the sixth sample above: 4 of 4 hits the prescribed recovery, the
row's whole content on that session, scored MISS. The question is now which way to fix it rather
than whether to.

## A fourth sample, 2026-09-05, and it is the first that mostly passes

The session that fixed four script bugs and retired three plans in this repo, audited at its harvest
boundary against `2026-09-05-pipefail-live-rescored.json` (n=154):

| pattern     | this session | vs baseline |
| ----------- | ------------ | ----------- |
| chain       | 8%           | -37pp OK    |
| head/tail   | 4%           | -23pp OK    |
| exit-masked | **0%**       | —           |
| sed-n       | 0%           | -6pp OK     |
| cd-own-repo | 0%           | -1pp OK     |

**11 of 11 expectations met**, against 6, 7 and 5 for the three samples above — so the corpus now
has one session that cleared every row, which is worth as much as the misses for calibration. Three
things it adds.

**`exit-masked` at zero, on a session that ran the gate ten times.** Every run was unpiped, so
`claims` reports **0 messages telling the user a gate was green** — not because none were made, but
because the count is of claims resting on masked evidence and there was no masked evidence. The
three samples above all resolved benignly after a re-run; this one needed no re-run at all, which is
the first time the distinction has had a clean instance.

**`head/tail` at 4% is the same six calls of the same habit**, and the same remedy went unused. All
six were `rg … | head -N` or `| tail -N` surveys of a codebase — none a gate — and `rg -c` was not
used once, exactly as the 2026-09-05 sample above records at 19%. The rate falling by a factor of
five while the _shape_ is unchanged suggests the habit is bounded by how much surveying a session
does rather than by whether the rule reached it.

**Two `git -C <store> commit` calls, deliberate and argued in their own commit messages.** Filed
separately, because it is the "reasoned around" shape rather than a rate: `plan-docs` justified its
`commit` command by a mechanism, and a mechanism can be argued with when following it literally
costs eleven commits. **Fixed 2026-09-09** — `commit` now takes several paths, so the cost that made
the deviation reasonable is gone; that plan is retired and its reasoning is in `plan-docs`' "Commit
a store plan the moment it is written" section.

## A fifth sample, 2026-09-06/07, a two-day session in this repo

Audited at its harvest boundary against `2026-09-06-zero-on-count.json` (n=304, `pipefail` live):

| pattern               | this session | vs baseline |
| --------------------- | ------------ | ----------: |
| chain                 | 29%          |    -18pp OK |
| head/tail             | 19%          |     -9pp OK |
| exit-masked           | 13%          |           — |
| sed-n                 | 0% (1 call)  |     -5pp OK |
| cd-own-repo           | 1 call       |    **MISS** |
| git-mutating-in-chain | 1%           |     -5pp OK |

**12 of 13 expectations met**, and the single miss is the instrument disagreeing with the rule
rather than the session breaking it — the same conflict the fourth sample recorded and this one
confirms as recurring. The one `cd-own-repo` call is `cd <session repo> && rg …`, taken immediately
after a scratchpad `cd` had moved the working directory, which is the recovery shape `~/AGENTS.md`
prescribes in those words. **The row cannot tell a prescribed recovery from an unnecessary `cd`**,
so it will keep scoring the documented remedy as a miss for as long as a session ever leaves its own
repo.

Two things this sample adds to the corpus:

- **`exit-masked` at 13% with the gate/listing split live: 7 of 39 wrapped a gate.** The shell
  answered `pipefail`, so no re-run was owed and the five green claims stood — the branch the split
  was built for, on a session where `m` was above zero rather than the zero case the first
  confirmation had.
- **`claims` counted a heredoc body as a masked call.** One of the 40 hits is a
  `cat >> plan.md
  <<'EOF'` whose _body_ quotes `inv quality.precommit 2>&1 | tail -25` as prose.
  That is the documented `claims`-versus-`audit.py` divergence, observed live on the same day it was
  written into both skills: `audit.py` strips heredoc bodies and counted 39, `claims` does not and
  counted 40.

## Two samples on 2026-09-08, three minutes apart, and together they settle the `cd-own-repo` question

**Sixth sample**, merged from `2026-09-08-cd-recovery-crosses-its-own-threshold.md`, filed by a
`repo-tasks` session that could not write here. `repo-tasks`, n=212 (its own sweep excluded via
`--until`), against `2026-09-06.json`: chain 6% (-41pp OK), head/tail 2% (-27pp OK), exit-masked
**0%**, sed-n 0%, heredoc 0%, `cd-own-repo` **1 call MISS**, `rg-replace-bundle` 1 call MISS. **11
of 13** — a release cut, two retirements and three bug fixes over ~5 hours.

Its `cd-own-repo` call is `cd <repo-tasks> && inv quality.precommit`, taken immediately after a
scratchpad `cd` during an isolated `uv run --no-project` probe. The session had no other `cd` in 212
calls.

Its second miss is worth keeping for the opposite reason: `rg -rn 'def promote' <path>` — the `-r`
eats `n` trap — **caught by the documented detection signature rather than by luck**, the first such
instance on record. The call returned nothing, the session recognised the shape from the rule and
re-ran without `-r`. The three prior occurrences were all caught by luck, which is why the rule says
so. [UNVERIFIED: whether it would have been caught had the command returned plausible rewritten
lines instead of zero hits. The quiet case remains untested.]

**Seventh sample**, this repo, and the two were measured within three minutes of each other by
sessions that did not know of one another — which is why they are presented together rather than as
independent confirmations. A five-hour session — text-only clones, the sweep attribution fixes,
piped-gate layer 3 — audited at its harvest boundary against `2026-09-06-zero-on-count.json`
(n=194):

| pattern        | this session | vs baseline |
| -------------- | ------------ | ----------- |
| chain          | **54%**      | +7pp MISS   |
| head/tail      | 33%          | +4pp MISS   |
| exit-masked    | 23%          | —           |
| echo-exit      | 2 calls      | MISS        |
| cd-own-repo    | 4 calls      | MISS        |
| git-C-mutating | 3 calls      | MISS        |
| find-not-fd    | 1%           | +1pp MISS   |

**7 of 13**, the corpus's second-worst after the 6/13 opener — and the worst on `chain`, which at
54% is the highest any sample has recorded. Worth stating plainly because the session spent its day
_building instruments that measure this_, which is the "authoring a rule is not evidence of
following it" finding arriving for the sixth time.

**Two of the six misses are the instrument, not the session, and the `cd-own-repo` one closes the
open question above.** That question set a threshold — "worth a `cd-recovery` split only if the row
keeps being read as a miss on sessions that did the right thing; two calls in 248 is not that yet."
This sample is that: **4 of 4 `cd-own-repo` calls are the prescribed recovery**, every one a
`cd <session repo> && …` issued immediately after the harness reset cwd to the scratchpad, which is
the exact shape `~/AGENTS.md` requires after a cross-repo chain. Not a mixed sample with a couple of
recoveries in it — the row's entire content on this session is correct behaviour scored as a miss.

[DECISION: **the split is justified, on the plan's own criterion rather than on a fresh argument.**
Counting both samples above, the row has now scored the prescribed recovery as a miss in four
sessions — the fourth (0 calls), the fifth (1, already recorded as the instrument disagreeing with
the rule), the sixth (1 of 1) and the seventh (4 of 4). The bar it set was "keeps being read as a
miss on sessions that did the right thing", and 5 of 5 such calls across two repos on one day is
past it. The detection needs no new transcript pass: a recovery follows a call whose cwd was
elsewhere, and the audit already reads calls in order even though it judges them one at a time. A
`cd-recovery` row counting those separately leaves `cd-own-repo` measuring only the habit it was
built for.]

**`git-C-mutating` is the same shape and was owned elsewhere** — all three hits are
`git -C <plans store> add/commit`, reached for because `plans.py commit` took one file at a time.
That plan is retired: the multi-file form shipped 2026-09-09, so a future run of this row in the
store should read as a genuine miss rather than as a cost being avoided.

`exit-masked` at 23% needs no re-run: 21 of the 44 masked calls wrapped a gate, and `setopt`
answered `pipefail`, so the 8 green-gate claims stood on real exit codes. `head/tail` at 33% cost
**nothing measurable** — 0 of 64 actually cut output, by the truncation counter this session added.
_(Corrected 2026-09-27: that counter cannot see a `tail` truncation at all, and this sample's own
masked calls are `| tail -N` runs, so the 0 cannot support the conclusion either way. See "An
eleventh sample" below.)_

## Open questions

[DECISION: the propagation failure in §1 stays here, apart from the hand-editing plan. Settled
2026-09-04 when `absorb` paired the two files: they share four rows of evidence and disagree about
what those rows are evidence of — a rule unfollowed there, a rule invisible here — and merging would
have destroyed that distinction rather than combined halves. The hand-editing plan records the same
verdict from its side and re-arms its own trigger.]

[NEEDS CLARIFICATION: is there any fix for a rule landing mid-session at all, short of the harvest
catching it afterwards? `session-harvest`'s `skills-state --since` is the detector and it runs at
the _end_. The available-skills listing changing mid-session is the one free signal, already noted
in that skill — but it fires on install, not on commit, and this session saw no such change.]

## An eighth sample, 2026-09-10 — the first taken after the `cd-recovery` decision

An `agent-skills` session across two days, n=318 with its own sweep excluded, against
`2026-09-06-zero-on-count.json`. **15 of 17**, the corpus's best so far:

| row                   | this session | vs baseline |
| --------------------- | ------------ | ----------- |
| chain                 | 4%           | -43pp OK    |
| head/tail             | 1%           | -28pp OK    |
| heredoc               | 2%           | -9pp OK     |
| git-mutating-in-chain | 1%           | -5pp OK     |
| sed-n, git-C-own-repo | 0%           | OK          |
| **cd-own-repo**       | **1 call**   | **MISS**    |
| **cut-message**       | **1 call**   | **MISS**    |

**The comparison straddles an instrument change and is still sound, which is worth stating because
the check exists to catch the opposite.** This session added four rows to `audit.py` on 2026-09-10;
it modified no existing predicate, so none of the thirteen rows the baseline judges moved. The four
new ones are absent from the baseline and scored fresh.

**The `cd-own-repo` hit is the prescribed recovery again — sixth session, 1 of 1.** The call is
`cd <agent-skills> && git status --short`, issued immediately after a `cd ~/plans && git commit`
cross-repo chain, which is exactly the shape `~/AGENTS.md` requires after one. Recorded because it
is the **first sample taken after the split was decided** above: the decision was made on 5 of 5
across two repos, and the row has gone on scoring correct behaviour as a miss in every session
since. Nothing has regressed; the fix has not been built.

**The other miss is a true positive, from a row this session wrote the same day.** `cut-message`
fired once, on this session's own `git commit -m` whose message quoted a phrase and closed its own
argument — the commit landed truncated at `absorb's own report said the`, and the shell then failed
on the remainder. The row caught its author within hours of being written, which is the one thing
that separates it from an assertion.

[NEEDS CLARIFICATION: one of the two `git-mutating-in-chain` hits is unexplained and stayed that
way. The first is a real `git stash push … || git diff --stat`, a careless call this session made
and corrected. The second is displayed as a plain `git commit -m "…"` truncated at 220 characters,
with no separator visible; reconstructing it from the message's newlines and from its apostrophe
both failed to reproduce a chain tag. Recorded as unexplained rather than given an invented
mechanism — the sample display truncates, so the answer needs the full command out of `--json`
rather than a hypothesis. A non-zero nobody can explain deserves the same suspicion this plan gives
a zero.]

## A ninth sample, 2026-09-09/12 — and a correction that made it worse

An `agent-skills` session across three days, **n=282** with its own sweep excluded, measured without
`--compare`. It ran as a **background job**, in **auto mode**, overlapping the eighth sample's dates
in the same repo. Placed against the corpus's two ends rather than against the flattering one:

| row                   | first sample (worst) | this session | eighth sample (best) |
| --------------------- | -------------------- | ------------ | -------------------- |
| chain                 | 74%                  | **60%**      | 4%                   |
| head/tail             | 45%                  | **35%**      | 1%                   |
| exit-masked           | 26%                  | 30%          | —                    |
| git-mutating-in-chain | 16%                  | **10%**      | 1%                   |
| sed-n                 | —                    | 3%           | 0%                   |
| cd-own-repo, git-C    | 3%                   | 0%           | —                    |

High, not the highest. It is worth saying which end of the range it sits near, because the first
draft of this section called it "the worst in the corpus" and compared it only with the best sample
— a claim the first table in this very file refutes, caught before commit.

**No green claim was at risk.** 31 masked calls wrapped a gate and 12 messages told the user a gate
was green; `setopt | rg pipefail` answered `pipefail` in the session's own shell, and every real
gate failure during the run (ruff line lengths, 86 basedpyright errors) surfaced as a non-zero exit
straight through the pipe. The exit codes were real. The output the pipes discarded was not
recovered.

**The finding that matters is the split, not the totals.** The user corrected the session's `rg` and
`head` usage mid-run at 2026-09-12T08:31Z, and the session replied that it was "stopping both".
Splitting at that instant:

| row                   | before (n=165) | after (n=117) |
| --------------------- | -------------- | ------------- |
| chain                 | 59%            | **62%**       |
| head/tail             | 31%            | **41%**       |
| exit-masked           | 26%            | **36%**       |
| git-mutating-in-chain | 8%             | **14%**       |

**Every row rose after an explicit correction and an explicit commitment to stop.** head/tail rose
by ten points. That is the "simply not followed, repeatedly" shape `session-harvest` names — the
rule's wording is not what failed, since the session could state the rule back correctly in the same
message that promised to follow it, and then did not.

[UNVERIFIED: **whether auto mode is the difference from the eighth sample.** It is the one condition
this session had that the eighth did not state: its system note tells the agent to "read files with
cat, head, or sed -n, search with grep and find … rather than using the dedicated Read, Edit, or
Write tools". That would explain some of the `head` rows. It would not explain the chains, which the
note does not ask for, nor why a rate rose after a direct user correction — so it is a candidate,
not a mechanism, and should not be written into any rule until a session in auto mode is measured
against one that is not, on comparable work.]

[UNVERIFIED: **whether the correction was even about these rows.** The user's message read "Again rn
option for rg", which the session flagged as garbled and answered with two readings; the user
replied "Continue" without saying which. So the before/after split measures the rows the session
_believed_ it had been corrected on. If the correction meant something else, the split still stands
as evidence that a stated commitment did not move behaviour, but not as evidence about that specific
correction.]

## A tenth sample, 2026-09-13/18 — one session, one mode, and a compaction between two behaviours

An `agent-skills` background job, and the first sample taken with `audit.py`'s compaction split,
which the same session had written an hour before measuring itself with it.

**Corrected 2026-09-22 at the session's end, and the correction is the point of the row.** The
figures first filed here were taken at 2026-09-18T14:08:03+03:00 — mid-session — and a mid-session
measurement is a **prefix**, not a smaller version of the whole. The session ran four more days:

| row          | whole session (745) | before the compaction (532) | after it (213)   |
| ------------ | ------------------- | --------------------------- | ---------------- |
| chain        | 7%                  | 1%                          | **21%**          |
| head/tail    | 4%                  | 0%                          | **13%**          |
| search\|head | 2%                  | 0%                          | **8%**           |
| exit-masked  | 2%                  | 0%                          | 6% (12 listings) |
| heredoc      | 2%                  | 0%                          | **6%**           |
| sed-n        | 0%                  | 0%                          | 1% (2)           |
| cd-own-repo  | 1 call              | 0                           | 1 call           |

The filed prefix read `n=622`, whole-session `chain=4% head/tail=2%`, and the after-half at 90 calls
with `chain=22% head/tail=16%`. **Every whole-session rate rose** as the smaller, worse half grew
from 90 calls to 213 — while the before-half is byte-identical, because a prefix of a finished phase
is that phase. **The after-half's own rates fell slightly** (22→21, 16→13): the later work was the
same kind of work, so the extra calls diluted nothing and confirmed the shape.

**4% and 2% described neither half, and 7% and 4% do not either**, which is the claim the split was
built on, measured twice on the session that built it.

**The `cd-own-repo` miss is the prescribed recovery for the seventh time**, and it arrived the way
the corpus predicts: a sanctioned `cd <other dir> && <command>` moved the working directory, the
harness announced the move, and the next call `cd`-ed back into the session's own repo — the banned
shape, used as the documented cure. It is the only expectation of seventeen that missed.

**The mode did not change across the split, and that is evidence on the ninth sample's open
question.** The auto-mode note — the one telling the agent to read files with `cat`, `head` or
`sed -n` and search with `grep`/`find` — is attached at `2026-09-13T13:34:46Z`, seventeen lines into
the transcript, and re-attached at `2026-09-16T12:09:37Z`, fifteen seconds after the compaction. So
auto mode was in force for the 0% half and the 16% half alike, in one session, one model, one repo,
on comparable work. That does not clear auto mode as a contributor across sessions — the eighth and
ninth samples are different sessions and the comparison there still has the confound — but **inside
this session it cannot be the difference**, because it did not differ.

**What did differ is the compaction**, and the rules were not lost in it: the instruction files were
re-read and re-injected after the boundary, in full, ahead of every call in the 90. The session
could have quoted the rule against `| head` at any point in that half — it had just finished editing
a skill that states it. Habit, not knowledge, is what the boundary took.

**The direction is not fixed, which is the part that makes the whole-session row useless rather than
merely imprecise.** The seven-day job that prompted the split ran 67% chains before its compaction
and 1% after; this one runs 1% before and 22% after. Two instances, opposite directions, both large.
Averaging them gives a number nobody produced.

[DEFERRED: **a corpus-wide count of how many sessions carry a compaction at all**, and what the
split looks like across them. Two instances are not a rate, and `compaction_instants` now makes the
sweep cheap — one pass over the transcripts already loaded by `--days`. The two here were each found
by accident, which is the sampling bias to expect: a split gets noticed when someone is already
looking at the session for another reason.]

## An eleventh sample, 2026-09-27 — and the truncation counter cannot see `tail`

Merged 2026-09-27 from `2026-09-27-truncation-counter-cannot-see-tail.md`, filed from a private repo
(session `85dbbcbf-3342-4aed-ad2c-cfa67141452f`, 2026-09-27T19:07:49+03:00) and absorbed out of the
store the same day. Its filer asked for it to land here, in the plan that added the counter and
holds the corpus its samples accumulate in.

**The defect.** `session-bash-audit`'s `head/tail` row prints
`n actually cut output (exit
141/120)`, and a harvest reads that number to decide whether the habit
cost anything. It detects a producer killed by SIGPIPE. **`head` produces that signal and `tail`
structurally cannot**, so the counter measures one half of the pattern it is attached to and reports
the other half as harmless. Measured directly:

```
$ seq 1 100000 | head -3 >/dev/null ; echo ${PIPESTATUS[0]}   -> 141
$ seq 1 100000 | tail -3 >/dev/null ; echo ${PIPESTATUS[0]}   -> 0
```

`tail` has to read to EOF to know which lines are last, so the producer always exits 0 and the
discarded lines leave no trace.

**A real instance.** The filing session ran `python spike_cart_shape.py 2>&1 | tail -60` against
about 63 lines of output, and lost the first three: the spike's own header, including the cart key
list it had been run to obtain. The audit reported
`head/tail 4 5% 0 actually cut output
(exit 141/120)`. That was zero while output had demonstrably
been cut. The session noticed only because it had written the script and knew what its first line
was.

**The row, for the corpus.** `claude-opus-5`, a private repo, against `2026-09-12.json`, `--until`
the harvest boundary:

```
n=79  chain=11%(-22pp OK)  head/tail=5%(-15pp OK)  exit-masked=3% (0 wrapped a gate)
sed-n=3%(-1pp OK)  cat-view=1%(+0pp MISS)  heredoc=1%(-5pp OK)  cut-message=0/13(OK)
16/17 expectations met
```

- **`0 wrapped a gate` was right.** Both masked calls were listings, and the session's two
  green-gate claims came from unpiped `inv check` runs.
- **The single MISS is `cat-view`**, one call: `tail -20 <design-notes.md>` to see the end of a
  roughly 700-line file before appending to it. The honest remedy is not "use `Read` with an
  offset", because the wanted part was the last 20 lines. It is the one shape in this family where
  the habit has a real motivation, and a rule that names no replacement for it gets broken by
  sessions that follow every other row.

[NEEDS CLARIFICATION: fixing the counter. Two candidates from the filing session:

- Compare the tool result's line count with `tail -N`'s N. A result shorter than N proves nothing
  was cut; N lines out is a floor, not proof. That gives cheap certainty about the harmless case and
  silence about the rest.
- Split the row, so `head` carries a measured count and `tail` says explicitly that a cut is not
  detectable.

Either way, **the label is the bug**: `0 actually cut output` reads as "nothing was lost" and means
"no producer was killed by a signal". Printing
`0 of 4 killed a producer (head only — tail is
undetectable)` would have stopped both misreadings
recorded here, at the cost of one string.]
