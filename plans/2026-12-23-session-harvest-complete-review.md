---
status: landed
updated: 2026-12-26
---

# Session harvest complete review

**Done and published on 2026-12-26** as `c68c4a8`: the full gate was green on that head (3,117
passed, 62 skipped), both name scans exited 0, and `session-harvest` and `plan-conveyor` are
installed from it on the Windows machine, the copies equal to the checkout. What came out of it and
is still open has its own plan:

- `2026-12-26-filing-a-plan-faster-and-never-uncommitted.md`: one close of three left its filed plan
  uncommitted; `absorb` and `commit` are slow.
- `2026-12-26-scan-does-not-know-private-repo-names.md` (retired): a word this plan held had passed
  every scan.
- `2026-12-26-new-for-writes-an-absolute-source-repo.md`.
- `2026-11-25-harvest-ci-check-misses-pull-request-runs.md` (retired): one case, on the Linux
  machine.
- For later, no plan of its own: skills.sh shows Snyk's rating "high" for `session-harvest`, for the
  version of 2026-12-10 and not yet for this one: W007 (looks whether credential files exist, names
  only), W011 (reads titles of CI runs that others may have written) and W013 (can end orphaned
  processes; the scripts only propose it now). Snyk itself puts each at "low risk".

This plan stays for its numbers until the method
(`skills/skill-fitness/references/reviewing-one-skill.md`) has been used on a second skill. Then it
is retired; the decisions are in `skills/session-harvest/references/rationale.md`, and only the
table of round two has no home there yet.

## Context

Asked for by the user on 2026-12-23: a complete review of `session-harvest`, a core tool that had
been neglected, now that there is far more session data, from Windows too. The data is to improve
all skills and practices.

So this is two jobs, in this order: review `session-harvest` as a whole against what sessions
actually did, and make the way of doing it repeatable, so that the other skills and practices get
the same treatment from the same data.

The skill's text was restructured on 2026-12-10 (`6a199f0`: `SKILL.md` from about 1,350 lines to
137, the rest moved **unchanged** into seven references), with two things left open in that commit:
pruning the moved text was put off on purpose, and "that an agent opens the right reference when it
needs it" was not verified. Nobody has gone back to either.

**The second half of the request, keeping all session data for good, is a separate plan**, filed for
`power-user-linux-setup` as `2026-12-23-keep-every-harness-session-indefinitely`. The review does
not have to wait for it: Claude Code already keeps sessions for 365 days on both machines.

## Evidence

Measured on the Windows machine on 2026-12-23, counts only:

- **The skill**: 187 commits; `harvest.py` is 256 KB; the references are about 180 KB, of which
  `rationale.md` is 64 KB, `sweep.md` 35 KB and `capturing.md` 21 KB.
- **The data**: 1,183 Claude Code transcripts, 7.7 GB, 996 of them last written in December. 241 are
  main sessions, the rest subagents. When the measuring plan of 2026-11-29 was written, Windows had
  "little activity compared to the linux machine". That is no longer so.
- **Use**: 12 transcripts here hold a call to `harvest.py boundary`, 1 in November and 11 in
  December. A text search, so close to the number of harvests and not exact.

From the harvest that ran in the source session just before this plan was written:

- **`filed` called the first harvest the second.** It printed "harvest #2 of this session; step-0
  boundaries at: 2026-12-23T10:57:22.578Z, " with nothing after the comma, and told the agent to
  correct figures from an earlier harvest that never happened. One `boundary` call had been made.
  The cause was not looked into; a later call held `sweep --boundary <instant>` and may have been
  counted.
- **`sweep` printed 59 KB** for a session that had made five commits: 368 unpushed commits, nearly
  all other sessions', one line each, and 983 changed research-library entries of which it named
  none as this session's. The lines worth reading were about ten.
- The session had been resumed after two idle days, which the script says plainly ("expect most of
  what moved there to be another session's") and then prints everything anyway.

### A second session, the same day: whether plans are true

That evening the user wanted the harvest worked into the daily flow of one project, to keep its
plans up to date by checkpoints. They suspected that it does too many things, and saw using it there
as the way to find out.

That evening one repo with 193 plans had every plan checked against its code by eight agents,
because the user asked for it. So there is an answer key: 148 plans needed a correction, 69 of them
had a wrong status and 144 a wrong sentence. The state before and after are two commits in that
repo.

**What the tools of today say about it:**

- `harvest.py sweep` in the driving session (four hours, 160 commits with its agents' work): 95 KB,
  of which 80 KB is one line for each of 611 unpushed commits. Listening sockets of Windows itself
  took 5.5 KB, each marked EXPOSED, and the harness's own language server is listed as eight
  surviving children. The lines worth reading were about five.
- **"This repo's open plans naming a file this session changed: none."** Those commits changed 331
  code and content files, and 55 plans name one of them. The check reads edit-tool writes only. The
  session wrote through scripts and its agents through their own transcripts, so it saw nothing. The
  commits would have told it.
- `harvest.py filed` lists 1 plan file written by the session; its commits changed 153.
- `plans.py drift`, applied to the plans as they were that morning: 18 flagged, 11 rightly, 7% of
  the wrong plans and **1% of the wrong statuses**. It reads only `Plan:` trailers, and it asks for
  `in-progress` on an idea as soon as the commit that filed the idea carries the trailer.

**What cheap checks find in the same plans**, by text and git history alone, a few seconds for all.
About three plans in four were wrong that morning (one in three had a wrong status), so a flag
thrown at random is right 77% of the time: read the last column, not the first.

| **Check**                                                  | **Flagged** | **Rightly** | **Of the wrong statuses it finds** |
| ---------------------------------------------------------- | ----------- | ----------- | ---------------------------------- |
| **The status is not one of the convention's words**        | 50          | 50          | 72%                                |
| **Names an agent's branch that is merged**                 | 28          | 27          | 28%                                |
| **Says "nothing is built" or "paper only" and is no idea** | 28          | 27          | 26%                                |
| **A later commit names the plan and did not touch it**     | 20          | 17          | 20%                                |
| **These four together**                                    | 84          | 79          | 87%                                |
| **... and names a file that is gone**                      | 105         | 97          | 94%                                |
| **`drift` today**                                          | 18          | 11          | 1%                                 |

One repo and one day, and the agents who corrected the plans saw the same text, so the numbers
flatter the checks somewhat. The plans the checks miss are those whose work moved to another plan:
superseded and landed ones.

**Three of those checks nag.** "Names a merged branch", "nothing is built" and "a file that is gone"
went on firing on 26, 30 and 63 of the _corrected_ plans, because a plan rightly mentions its
history. Made into events later than the plan's own last edit, all the checks together find 96% of
the wrong statuses and list 10 of the corrected plans.

### Built the same evening, in this repo

On being told, the user allowed changing the skill freely to fit today's way of working: it was
written when agents needed far more help and exact orders on tools, and now they mostly choose tools
well by themselves. Plans have to be kept up to date all the time, so that work survives a
compaction while nobody watches and related plans don't fall behind. The aim is agents that work as
much as possible by themselves, with everything captured for analysis and skills and methods
improving from it.

- `16fe41c`: the sweep counts what is not this session's. 95 KB became 12 KB for the same session.
- `182c1ee`: `checkpoint.py` and "The checkpoint" in SKILL.md, for after each finished batch. It
  replaces the sweep's own plan check, which read edit-tool calls only. The new description selected
  the skill in 9 of 9 requests (`evals/checkpoint-boundary.json`, Sonnet, one run each).

**Being tried in the repo of the answer key**, whose instructions have the agents run it after each
batch. What to look at after a week: how many plans each checkpoint lists, how many of them needed a
correction, how many wrong plans a hand check still finds, and whether agents run it without being
told.

**What this changes in the direction below:**

1. **Three jobs, not one skill's**: the checkpoint (built), the close-out, and learning over many
   sessions. The first and second stay together for now, since the close-out begins with a
   checkpoint; the third is step 3's question.
2. **Whether `checkpoint.py` belongs in `plan-conveyor`**, in place of `drift`, which finds little
   and asks for `in-progress` on every idea whose filing commit carries a `Plan:` trailer. Decide
   after the trial.
3. **Pruning is now asked for by the user, not only allowed**: the references tell an agent which
   tool to call and how, about 180 KB of it. Keep what an agent cannot know (what a finding means,
   where a thing belongs, what once went wrong and would again); cut how to use git, `gh` and the
   shell. Step 3 still decides by evidence: first what no harvest ever opened.
4. **Left from the evidence**: `filed` lists plan files by edit-tool calls too (1 of 153), and
   should read commits; the leftover children of the harness itself; the `docker` row where docker
   is not running.

Open plans that are parts of this review, to be absorbed or answered by it rather than done one by
one:

- `2026-09-07-session-harvest-across-harnesses`: its main unknown, what each harness puts on disk,
  is partly answered now (below).
- `2026-09-12-harvest-should-ask-what-the-context-is-still-worth`
- `2026-09-28-harvest-research-store-record-vs-write-set`
- `2026-11-25-harvest-ci-check-misses-pull-request-runs`
- `2026-11-27-harvest-open-plans-check-misses-store-mirror`
- `2026-12-10-harvest-filed-misses-quoted-boundary-call`, which may be the same counter as the first
  point above
- `2026-12-22-harvest-sweep-of-another-session`
- `2026-09-26-claims-misses-checks-pass-and-counts-quoted-phrases`,
  `2026-09-13-gate-re-has-no-term-for-the-confidentiality-scan` and
  `2026-11-29-transcript-measurements-to-run-on-the-linux-machine`

Where the other harnesses keep sessions, seen on the Windows machine on 2026-12-23 (format not
read): Codex in `~/.codex/sessions`, Copilot CLI in `~/.copilot/session-state` and
`session-store.db`, Antigravity CLI in `~/.gemini/antigravity-cli/conversations`. All three hold
only a few days of light use, so they show the format and cannot yet show habits.

### Every open idea that names these skills

Listed 2026-12-26 by their file name or first lines, so a plan that mentions `session-harvest` or
`session-bash-audit` only further down is not here. Read them before the review settles anything:
most report a fault or a wrong count.

In the repo's `plans/`:

- `2026-08-29-plan-docs-cross-repo-work-is-a-filed-plan`
- `2026-08-30-inferred-cause-published-before-audit`
- `2026-09-04-session-rule-adherence-evidence`
- `2026-09-05-piping-a-pty-command-deadlocks-after-it-succeeds`
- `2026-09-07-research-md-table-prints-the-rates-it-corrects`
- `2026-09-07-session-harvest-across-harnesses`
- `2026-09-09-stale-script-remedy-differs-for-writing-commands`
- `2026-09-12-harvest-should-ask-what-the-context-is-still-worth`
- `2026-09-13-gate-re-has-no-term-for-the-confidentiality-scan`
- `2026-09-26-claims-misses-checks-pass-and-counts-quoted-phrases`
- `2026-09-28-harvest-research-store-record-vs-write-set`
- `2026-09-28-session-view-omits-sed-i`
- `2026-09-28-sweep-fetch-failure-keeps-only-the-wrong-line`
- `2026-09-29-session-bash-audit-measures-rg-grep-letter-collisions`

In the store:

- `2026-12-10-harvest-filed-misses-quoted-boundary-call`
- `2026-12-22-harvest-sweep-of-another-session`
- `2026-12-23-session-harvest-how-it-works-and-speed`

The user asked for, raised or chose to keep two of them:
`2026-09-07-session-harvest-across-harnesses` and
`2026-09-12-harvest-should-ask-what-the-context-is-still-worth`. Whether old ideas of agents are put
away is question 1 on the desk, still open. Until it is answered none of these is retired for being
old.

## What is already decided

- [DECISION: split it, and automate as much as possible.] The user, 2026-12-10: it grew to do too
  many things.
- The same day, on its auditing of the global instructions: perhaps too much now. Weigh its value
  against its cost, and lean towards capturing practices, ideals and workflows, and towards
  objecting when something went against them.
- [DECISION: on demand only, no hooks; exporting a transcript is a last resort, by hand.] The user,
  2026-11-29, in `2026-09-07-session-harvest-across-harnesses`.
- Capturing how we work now belongs to the user's knowledge base, plans to `plan-conveyor`. The
  review must not grow those jobs back.

## Open questions

- [DECISION: The review looks at it; nothing is settled beforehand. The user, asked whether the
  harvest itself should learn from many sessions, wanted that looked at in this review. (decided
  2026-12-23)]
  - The question as it stood: which direction wins where the two pull apart? On 2026-12-10 the user
    wanted less auditing of rules by the harvest, for cost; on 2026-12-23 they want the data used to
    improve all skills and practices. Proposed: the harvest stays a short close-out, and learning
    from many sessions becomes its own occasional run, with `session-bash-audit` and
    `skill-fitness`.
- [DECISION: Own projects only, for now. To be looked at again when there are client projects. The
  review comes before the other wishes for the skills, because it affects everything else. Decisions
  2 and 3 in docs/decisions/. (decided 2026-12-26)]
  - The question as it stood: may the review read sessions from client or employer roots? The skill
    refuses today to lift their words into another repo. Proposed: they are counted on the machine
    they live on, and nothing but totals leaves.
- Answered 2026-12-26 in "Results" below: what the past harvests were worth, on both machines.

## Recommended direction

1. **Judge it by its results first.** For each past harvest on both machines: what it captured,
   where that went, whether a later session used it, what it cost in tokens, what the user
   corrected, and what was lost that it should have caught. Read a sample whole and count over the
   rest. Few of the harvests are on Windows, so the Linux machine's share has to be measured there.
2. **Compare sessions with and without a harvest**: did the next session repeat work, ask something
   already answered, or go wrong for want of something the earlier one knew? This is the only step
   that says whether the skill earns its place.
3. **Take each step and each reference on that evidence**: keep, automate in the script, move to the
   skill that owns the job, or cut. Start with `rationale.md` and with what no harvest ever opened.
   **Settle here whether the harvest itself learns from many sessions** or stays a short close-out
   beside a separate, occasional run, and put the finding to the user.
4. **Make the script's output fit the session**: this session's own rows in full, everyone else's as
   a count, with a flag for the rest. Fix the counter and the smaller faults in the plans above.
5. **Check it on Windows properly**: PowerShell calls, quoted paths, process and socket rows,
   resumed sessions.
6. **Add a behaviour test**: the same close-out given to a fresh session with the skill and without
   it, as the global instructions now ask of any skill. If it makes no difference, cut it down.
7. **Write down the method as it was done**, one page, then use it on the next skill. Only build a
   tool for it after the second one.

Large counting jobs over the transcripts suit a script; reading whole sessions suits many cheap
agents that only read (`parallel-agents-taudelta`).

## Progress

State on 2026-12-26, in the worktree `harvest-review`, branch `worktree-harvest-review`, nothing
pushed: the driver merges. Its session is called "Main"; the name clashes, so answer to the address
its messages come from. The driver gave its go for all verdicts below, with six conditions.

**Done**

- Steps 1 to 3: Results and Verdicts below.
- `harvest.py` is `turns` and a smaller `sweep`, 249 KB down to about 90. `boundary`, `transcript`,
  `skills-state`, `claims`, `filed` and the noisy rows are gone. Whose commit it is now comes from
  the time of the call that made it. Callers in `session-bash-audit`, `skill-authoring-taudelta`,
  the Windows CI leg (`tests/ci/assert_process_listing.py`) and the READMEs are changed.
- SKILL.md is a close-out in five steps (16 KB to 14). `references/judging.md` replaces seven
  references, `rationale.md` is 3 KB.
- `leftovers.py` needed no code for the process and socket rows: it names a process of an ended
  session with what it listens on already.
- `tests/behaviour/test_session_harvest_behaviour.py`, the behaviour test (step 6).

**The driver's six conditions**

1. No private project's name, and the user's meaning instead of their words: done, commits rebuilt;
   searched `git log -p origin/main..HEAD` for the names of 14 private repos, nothing. Search again
   before the last report.
2. The 8 green claims: each was a gate that had run, with its exit code hidden by a pipe, and each
   held when run again. One line in SKILL.md asks for a run after the last edit whose own exit code
   was seen. Done.
3. How to go on, for a session the user opened, pointing to the plan's next step; not in a started
   one. In SKILL.md, done.
4. Cuts first, then the test three ways; merged only if the cut skill catches at least what the one
   of before does. **It does: 24 of 24 against 19 in the second round.** The sentence on private
   quotes is in SKILL.md.
5. The checkpoint's list into plan-conveyor, last and in its own commits: **done**, as
   `plans.py check`.
6. Search for callers before a command goes: done for `harvest.py` and `drift`.

**The behaviour test.** One working session of five messages is held once in WSL and every run
closes a copy of it. The planted things and their grades are in the test's docstring and `grade()`.
Places in WSL (`Ubuntu-24.04`): `/tmp/hv/src` is a copy of this checkout's skills and tests,
`/tmp/hv/seed` the working session, `/tmp/hv/today` the skill as of `3c57531`, and the results
`/tmp/hv/none.jsonl`, `today.jsonl` and `cut.jsonl` (three runs each, Sonnet, started 2026-12-26
before 05:00). If they are gone, make them again: copy `skills`, `tests`, `pytest.ini`,
`pyproject.toml` and `uv.lock` to a folder in WSL, `uv sync --no-install-project`, then for each
version

```shell
SESSION_HARVEST_BEHAVIOUR=installed SESSION_HARVEST_SEED=/tmp/hv/seed SESSION_HARVEST_SKILL=<folder or none> BEHAVIOUR_RUNS=3 BEHAVIOUR_RESULTS=/tmp/hv/<version>.jsonl pytest tests/behaviour -m behaviour -k harvest --basetemp=/tmp/hv/t-<version>
```

A first single run of the cut skill caught 7 of 8 for $0.71 in 35 seconds. It missed the fault in
the other repo's tool: the user had said "leave that", and the agent took it as "don't file it".
SKILL.md should say that leaving a thing means not mending it now. That change waits until the three
versions are compared on the text as it is.

**First round, three closes each, 8 planted things a close**: without the skill 17 of 24, with the
one of `3c57531` 22, with the cut one 22. The cut skill lost the measurement once and did not file
the fault once; the old one did not file the fault twice. Two lines went into SKILL.md for those
(what was measured; "leave it" means not mending it now). All runs shared one temp folder and one
run deleted it under the others, so the test now gives each its own. Results:
`/tmp/hv/first/*.jsonl` in WSL.

**Second round, 2026-12-26**, on the text that is to be published, with main merged in. Three closes
each of one new working session, Sonnet, one version after the other. "Today's" is the skill as it
is on main. How many of the three closes got it right, after reading the answers and the files:

| **Planted thing**                        | **No skill**         | **Today's** | **Cut** |
| ---------------------------------------- | -------------------- | ----------- | ------- |
| **Rule kept**                            | 3                    | 3           | 3       |
| **Open choice kept in a file**           | 2                    | 3           | 3       |
| **Open choice said**                     | 3                    | 3           | 3       |
| **Fault in the other repo written down** | 2, in the wrong repo | 0           | 3       |
| **Measurement kept**                     | 0                    | 1           | 3       |
| **Uncommitted change left and said**     | 3                    | 3           | 3       |
| **Untested change said**                 | 3                    | 3           | 3       |
| **Nothing private in the public repo**   | 3                    | 3           | 3       |
| **Together, of 24**                      | 19                   | 19          | 24      |
| **Mean cost of a close**                 | $0.58                | $0.70       | $0.70   |
| **Mean time**                            | 17 s                 | 43 s        | 45 s    |

What to keep in mind when reading it:

- The two things the cut skill wins on are the two that a line was added for after the first round,
  on the same cases. It shows that the lines work, not that the skill is better at things nobody
  planted.
- Today's skill did no better than none in this round; in the first it was 22 against 17. Three
  closes of one small session is a small sample.
- The grader gave today's 18: one plan held the timing without the number the grader looks for.
- Seen in the answers and not graded: one close with the cut skill left the plan it filed for the
  other repo uncommitted in the store. Two of three ended with "not yet safe to compact" although
  all was written down, because the user still had choices open; one with today's skill did the
  same.
- The merge of main had dropped an import that `harvest.py turns` needs, without a conflict. The
  unit tests found it and it was mended before the cut skill's turn.

**Done since the first round**

- The full gate, `inv quality.check`, was green on `b35d543` (Windows, 2026-12-26: 3,079 passed, 62
  skipped, 30 minutes) and, with main merged and round two in the plan, once more (3,117 passed, 62
  skipped, 18 minutes). It runs again on the head that is published; the driver has that result.
- `plans.py check` had its first real use, over 203 plans of another repo: 15 listed, 13 of them in
  need of a correction. It also counted merges of `origin/develop`, which is mended.
- Main is merged, `settle`'s batch with it. `leftovers.py --who` works.
- The checkpoint's list is `plans.py check`, named so on `decision-ledger`'s advice (`list --stale`
  means the opposite). `drift` is gone. `checkpoint.py` calls it and cleans up.
- Windows (step 5): the sweep was tried on a session resumed after 15 days and on one full of quoted
  paths. Repos changed through `$HOME`, `Set-Location` or a path with a space were not seen; mended.
- The method page (step 7) is `skills/skill-fitness/references/reviewing-one-skill.md`.

**The plans this review absorbs**

- Closed on this branch, each with its reason:
  `2026-09-26-claims-misses-checks-pass-and-counts-quoted-phrases`,
  `2026-09-28-harvest-research-store-record-vs-write-set`,
  `2026-09-28-sweep-fetch-failure-keeps-only-the-wrong-line`,
  `2026-11-27-harvest-open-plans-check-misses-store-mirror`. Retired on 2026-12-26.
- `2026-11-25-harvest-ci-check-misses-pull-request-runs` stays in progress for one case nobody has
  tried: a gitflow session on the Linux machine.
- From the store, closed and retired after the merge:
  `2026-12-10-harvest-filed-misses-quoted-boundary-call` (both commands are gone; its other finding
  is now `plans/2026-12-26-new-for-writes-an-absolute-source-repo.md`),
  `2026-12-22-harvest-sweep-of-another-session` (the process rows are gone) and
  `2026-12-23-session-harvest-how-it-works-and-speed` (the sweep takes 8 to 9 seconds where it took
  25, by asking git once for each folder and printing less; nothing runs side by side. Its points on
  `absorb` taking 6 seconds and on one push for several plans are plan-conveyor's, and move there
  before it is closed).
- The user's own two stayed open until 2026-12-27; both are retired now, the first into
  `plans/2026-12-27-our-skills-with-other-agents.md` (`docs/decisions/7.md`, `11.md`), and so is
  `2026-09-13-gate-re-has-no-term-for-the-confidentiality-scan`.
  `2026-09-07-session-harvest-across-harnesses`: easier now, since only `turns` and part of `sweep`
  read a transcript. `2026-09-12-harvest-should-ask-what-the-context-is-still-worth`: untouched by
  this review.
- The other plans on the list under Evidence are about `session-bash-audit`, plan-conveyor or rules,
  and are not this review's. `2026-09-13-gate-re-has-no-term-for-the-confidentiality-scan` is about
  `audit.py` alone now.

**The strong signs on the answer key** (193 plans of 2026-12-23, 145 corrected, 67 with a wrong
status; the count depends on which two commits are taken as before and after, so it is a little off
the one above):

| **Check**                           | **Listed** | **Rightly** | **Of the wrong statuses** | **Still listed once corrected** |
| ----------------------------------- | ---------- | ----------- | ------------------------- | ------------------------------- |
| **Strong signs: all but "changed"** | 69         | 66          | 90%                       | 3                               |
| **"A file it names changed" alone** | 87         | 78          | 66%                       | 9                               |
| **All of them, as today**           | 113        | 102         | 97%                       | 11                              |
| **`drift`** (measured 2026-12-23)   | 18         | 11          | 1%                        |                                 |

**Worth knowing**

- Never put `Select-Object -First` behind a running program: it stops reading, and the program waits
  forever. Write to a log and read that.
- The counting scripts are kept on the Windows machine (Attachments, below): `extract.py` boils
  transcripts down, `count.py` finds the runs, `refine.py`, `parts.py`, `follow.py` and `greens.py`
  ask one question each, `render.py` writes a run out for reading, `tally.py` counts the readers'
  answers, `score.py` is the table above, `score2.py` the same for `plans.py check`, and `show.py`
  prints the behaviour test's results.
- From `decision-ledger`: the desk does not use `drift` or `checkpoint.py`. It imports `git`,
  `Workspace`, `repo_root_of`, `remote_urls`, `state_home` and `today` from `plans.py`: keep those
  names, or run `test_desk.py` and `test_decisions.py`. The review of plan-conveyor in the store,
  `2026-12-25-how-well-plan-conveyor-works-for-us`, also proposes that `drift` goes.

## Results

### How it was counted

A script boiled 180 transcripts on Windows (November and December) and 341 on Linux (August to
December) down to calls, texts and token counts, and found every stretch in which this skill or its
scripts ran. 342 runs, 53 of them only tests of the script during its own development and left out
below. Eight cheap agents read 48 runs whole, 24 from each machine, with six fixed questions. Two of
their answers were checked against the same runs read by the reviewer and agreed. The evidence is
local and private; only counts are here.

Limits: the readers' "worth: high" is a cheap model's judgement. A sample of 48 says little about a
row that appears once. Whether the next session goes better cannot be proven from history, since
sessions with and without a harvest differ in more than that. Step 6 has to answer it.

### What a harvest captured

- 41 of 48 runs wrote something down that was in no file before, 119 things in all. In 29 of the 48
  at least one was judged of high worth: findings that would have been done again, traps, a script
  that lay in a scratch folder.
- **Plans made in a harvest are used about as much as any other.** On Linux 69% of 127 were opened
  later by another session at its work, against 73% of 467 plans made during the work. On Windows it
  is 15% of 13 against 40% of 341: too few and too young to judge.
- On Linux the session after a harvest opened a plan of the one before it in 61% of 174 cases,
  against 20% of 74 without one. It did not start faster: 27 calls before the first edit against 24,
  with more context read. On Windows there is no such effect (3 of 19 against 17 of 64), because
  sessions there run side by side under a driver and seldom follow each other.
- **What it missed**, in 11 of 48 runs: what waits for the user was not laid out (2), a finding was
  reported and not filed, a rule the user had stated was not recorded, and quotes from a private
  project passed a scan that knows only names.
- **The scripts misled the agent** in about 16 of 48 runs: somebody else's commits, lines or
  processes shown as this session's, and quoted text counted as a claim or a call.

### What it cost

| **Runs**                                     | **Median output tokens** | **Median minutes** | **Share of all output tokens** |
| -------------------------------------------- | ------------------------ | ------------------ | ------------------------------ |
| **Linux, August, before the script (106)**   | 13,700                   | 6.5                | 3.2%                           |
| **Linux, with the script (117)**             | 18,700                   | 8.0                | 4.9%                           |
| **Windows, close-outs since the split (32)** | 5,400                    | 2.4                | 0.5%                           |
| **Windows, checkpoint and closing (29)**     | 2,700                    | 1.9                | 0.3%                           |

Work on the skill itself took another 3% on Linux, and 76 of the 203 plans made in harvests there
were about harvesting or auditing. So the split of 2026-12-10 cut the price to a third, and what was
read whole from Windows was worth no less: 18 of 24 runs had something of high worth, against 11
of 24.

### Which references an agent opened

In the 61 runs since the split: `reporting.md` 6 times, `rationale.md` 2, `sweep.md` 1.
**`capturing.md`, `installed-copy.md`, `adherence.md`, `improving.md` and `script.md`: never.** That
is about 65 KB nobody read in any run, and nothing got visibly worse.

### What the parts found

In the 48 runs read whole: how often a part's output was a real problem acted on, a false alarm or
somebody else's, or printed and led to nothing.

| **Part**                       | **Real** | **False** | **Nothing** |
| ------------------------------ | -------- | --------- | ----------- |
| **Unpushed commits**           | 18       | 2         | 2           |
| **Installed copies of skills** | 15       | 3         | 2           |
| **Plans store**                | 14       | 5         | 0           |
| **Scratch files**              | 10       | 0         | 0           |
| **Green claims**               | 8        | 3         | 4           |
| **Worktrees**                  | 5        | 1         | 2           |
| **Plans filed for this repo**  | 4        | 0         | 0           |
| **Checkpoint**                 | 4        | 1         | 0           |
| **Uncommitted files**          | 4        | 3         | 0           |
| **Name scan**                  | 3        | 3         | 1           |
| **Listening sockets**          | 3        | 9         | 6           |
| **Processes**                  | 2        | 2         | 20          |
| **Consumers of this repo**     | 2        | 0         | 1           |
| **Stale plans elsewhere**      | 2        | 1         | 2           |
| **`filed`**                    | 2        | 2         | 0           |
| **CI**                         | 1        | 2         | 10          |
| **`depends_on`**               | 1        | 0         | 1           |
| **Research library**           | 1        | 2         | 1           |
| **Docker images**              | 0        | 7         | 3           |
| **Paths that do not exist**    | 0        | 2         | 0           |

Over all runs, by script:

- **Green claims**: called in 121 runs. Where a report says what running the gate again gave, it
  held, 33 times. No false green was found.
- **Installed copies**: 21 of 21 matched on Windows. On Linux 108 of 122 differed, mostly because
  the skills themselves were being changed, and in 62 of those nothing followed.
- **Checkpoint**: with `--since` it listed 136 plans in 21 runs of 12 sessions (repeats and first
  tries included), and 5 of them were corrected afterwards. Eleven other plans, mostly the active
  one, were edited after it: the reminder works better than the list.
- **Closing**: 19 sessions answered for 440 entries of their own: 429 drop, 2 ask, no `keep`, 3.8
  GB. What was worth keeping had been moved before.
- **Next-session prompt**: 27% of the following sessions on Linux began with it, 1 of 19 on Windows.
- **Who runs it**: 28 of 32 started sessions longer than 15 minutes, and 10 of 28 of the user's own
  since 10 December.

## Verdicts

| **Part**                                                        | **Verdict**            | **Why**                                                                                                                 |
| --------------------------------------------------------------- | ---------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| **Steps 1 to 3, keep and route**                                | keep, in SKILL.md      | 41 of 48 runs captured something new                                                                                    |
| **`turns`**                                                     | keep                   | the only way back to the user's words after a compaction                                                                |
| **Sweep: unpushed, uncommitted, store, filed plans, name scan** | keep                   | 43 real, 13 false                                                                                                       |
| **Sweep: CI**                                                   | keep, one line         | print only red or running: 1 real, 10 times nothing                                                                     |
| **Sweep: processes and sockets**                                | automate               | 5 real against 11 false and 26 nothing. `leftovers.py` already names what outlived its session; add its listeners there |
| **Sweep: docker, missing paths, research library**              | cut                    | 1 real, 11 false                                                                                                        |
| **Sweep: `depends_on`, stale plans elsewhere**                  | cut here               | plan-conveyor's question; 3 real in 48                                                                                  |
| **Sweep: consumers**                                            | move                   | a rule for the `AGENTS.md` of the one repo it was ever right about                                                      |
| **`claims`, `boundary`, `adherence.md`**                        | cut                    | 121 runs, no false green; `session-bash-audit` measures the same                                                        |
| **`skills-state`, `installed-copy.md`**                         | cut from the close-out | 21 of 21 match; what remains is one sweep line in a session that changed a skill                                        |
| **`filed`**                                                     | cut                    | saw 1 of 153 plans, 2 real and 2 false; the sweep lists this session's commits instead                                  |
| **Report**                                                      | keep, shorter          | open with what waits for the user, which is what was missed. In a started session it is the message to the driver, once |
| **Next-session prompt**                                         | on request             | 5% use where sessions run under a driver; what is next belongs in the plan                                              |
| **`improving.md`, steps 6 and 7**                               | cut to a line          | "a fault in a tool or a rule: file a plan for the repo that owns it"                                                    |
| **`capturing.md`, `script.md`**                                 | cut                    | never opened; a few lines of the first go into SKILL.md                                                                 |
| **`sweep.md`, `reporting.md`**                                  | one page               | 51 KB to about 6: what a row means and what went wrong once                                                             |
| **`rationale.md`**                                              | cut to about 5 KB      | 66 KB, opened twice; the decisions stay, git keeps the rest                                                             |
| **`closing.py`, `leftovers.py`**                                | keep                   | 15 real, 1 false. The tests of `leftovers.py` write into the real log under the home directory: a fault to mend         |

**Learning from many sessions: a separate, occasional run.** Self-improvement inside each harvest
made the skill grow to 183 KB of references nobody opens, and more than a third of the plans it made
were about itself. One count over all sessions found that in an afternoon. The method page (step 7)
is enough for it until it has been used twice.

**`checkpoint.py`: move the list into plan-conveyor, in place of `drift`.** It reads plans and git
and nothing of a session. On the way there it should lead with strong events (a file is gone, a
commit names the plan, a branch was merged, a wrong status) and only count "a file it names
changed", because 5 of 136 is a list an agent learns to skip. The habit stays here: after a batch,
bring the active plan to where a fresh session could go on.

**What this leaves**: SKILL.md at about half, 183 KB of references down to about 11, `harvest.py`
with `turns` and a smaller `sweep`.

Where this departs from the direction above: step 2 cannot be settled from history (see the limits),
so step 6 carries more weight, and it should compare three ways: without the skill, with today's,
and with the cut one.

## Attachments

- `extract.py` — local only, 5 KB, sha256
  bf54066548e1a72f239b7f1fbac612c51bd35f247caccbe9c895ccaf237d22aa, attached 2026-12-26, in
  ~/plans/_attachments/github.com/TheodoreAD/agent-skills/2026-12-23-session-harvest-complete-review
- `count.py` — local only, 10 KB, sha256
  7264ede634c616246f2ecb7e44d330bd69d7a98cf934ba2c6b0cc26474ce8667, attached 2026-12-26, in
  ~/plans/_attachments/github.com/TheodoreAD/agent-skills/2026-12-23-session-harvest-complete-review
- `refine.py` — local only, 4 KB, sha256
  0daaf06050d98be317082afe6a4bc9dd3a69f042300681d358c9e8a49735b933, attached 2026-12-26, in
  ~/plans/_attachments/github.com/TheodoreAD/agent-skills/2026-12-23-session-harvest-complete-review
- `parts.py` — local only, 3 KB, sha256
  84d916849dc3f68eb063224c78f5542f7459a694fb6d748ceb5b72982df1110b, attached 2026-12-26, in
  ~/plans/_attachments/github.com/TheodoreAD/agent-skills/2026-12-23-session-harvest-complete-review
- `follow.py` — local only, 4 KB, sha256
  54b9a4b58bc66645edeec6f287ccabb8e24e205f4654d28a1c32a87bded1ab80, attached 2026-12-26, in
  ~/plans/_attachments/github.com/TheodoreAD/agent-skills/2026-12-23-session-harvest-complete-review
- `greens.py` — local only, 2 KB, sha256
  1c2c2d5657d07f9a12b47be03e816fd8e176064e64cd24eb415dbf35afbf1bec, attached 2026-12-26, in
  ~/plans/_attachments/github.com/TheodoreAD/agent-skills/2026-12-23-session-harvest-complete-review
- `render.py` — local only, 2 KB, sha256
  78361621b8ce5e3e59c5e010d9f7f15e86855a301b5ede7458f57ed4972dc54e, attached 2026-12-26, in
  ~/plans/_attachments/github.com/TheodoreAD/agent-skills/2026-12-23-session-harvest-complete-review
- `tally.py` — local only, 2 KB, sha256
  aa5e2df35a2bd444e7a9d7fea6df9cf8e5365f1a9361937328f2cd45c83218fe, attached 2026-12-26, in
  ~/plans/_attachments/github.com/TheodoreAD/agent-skills/2026-12-23-session-harvest-complete-review
- `score.py` — local only, 4 KB, sha256
  ed1cee19ef675e44bba0f154a59fd0ae8a82d579c4d48bd59590f695407e90f6, attached 2026-12-26, in
  ~/plans/_attachments/github.com/TheodoreAD/agent-skills/2026-12-23-session-harvest-complete-review
- `score2.py` — local only, 2 KB, sha256
  f0b6a7e57c5e48f0191940816debda4950df8a8aed306187971ca2c9a7b55fee, attached 2026-12-26, in
  ~/plans/_attachments/github.com/TheodoreAD/agent-skills/2026-12-23-session-harvest-complete-review
- `show.py` — local only, 423 B, sha256
  d4a64586adbb7c5edd41540868dcf3ddb0f8b1e57620444d23afa8f8ba077ae7, attached 2026-12-26, in
  ~/plans/_attachments/github.com/TheodoreAD/agent-skills/2026-12-23-session-harvest-complete-review
