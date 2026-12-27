---
status: landed
updated: 2026-12-28
---

# The driver settles its sessions

A session that starts others makes sure that nothing of theirs is lost, and closes them. What a
script can notice, it notices; the skill says only what is left.

## Context

The user, 2026-12-26: "i don't want to close the sessions myself. i want whichever session
orchestrator started it to make sure somehow - by talking to its subordinate session i imagine -
nothing is lost and close the subordinate session after the latter delivered all its proceeds to the
former, and cleanup ensues somehow as well". And: "make sure we have all this in our
skills/agents/etc, whichever part is driving the orchestration methodolofy".

The day before: "do you have a way to monitor how much of the window we have?" and "make sure to
also check your compaction windows from time to time and save plans before auto compaction".

The driver session made a list of what went wrong that night, below. Its rules for the work: check
each against the skill as it is; a script where a script can, a sentence only where none can; the
skill must not grow, so count its words before and after; small commits, each with a test; try it on
the real records, read only. Report when 1 to 4 stand.

## The list

1. **A report that is said and not sent.** Two sessions finished cleanly and lay idle; one held a
   fault that was live for strangers. `start` must tell a session to send its report to the one that
   started it, not only to say it. `room`, `list` and `watch` name one that delivered and is not
   closed, or stopped without a word.
2. **Resting on purpose** needs a word and a reason: `rest <name> --for "<what>"`, shown in `tree`.
3. **Both limits**: the 5-hour window (nothing large from 75%, save at 95%, wake after the reset)
   and each session's context (plan saved at 85%, the driver's own at 90%).
4. **A driver that is gone**: `start` and `close` give what `tidy` may not close to the next driver
   in that repo, never to the user. session-harvest's close-out runs `tidy`.
5. **Several repos: who depends on what is about to change?** Before a name, branch, tag or default
   changes, look up who reads it in the other repos, then set the order. A default branch was
   changed before anybody had read that a public installer takes it.
6. **A correction by the user reaches every session it touches at once**, in their words, the live
   thing first.
7. **Private projects in public text**: `scan` does not know the names of the user's own private
   repos. File a plan for plan-conveyor: learn them from the host (`gh repo list` with visibility,
   kept locally). Not to be built now.
8. **A new branch without an upstream** makes the outgoing scan read all of history and fail on old
   finds. `start --worktree` sets the upstream to its base, or the scan says what to do, whichever
   is cleaner.
9. **The driver looks at what is delivered**, as its reader would, before it merges; and sees what
   goes to the user first. Shorten it if the skill says it.
10. **Questions for the user go one way**: where a repo has the decision desk (`decisions.py`,
    `desk.py`), sessions write records there; `ask` and `questions` are for repos without one.
    Settle with the session `decision-ledger` what the two share.

11. **A folder that Claude Code does not trust yet.** The new tab waits at "Trust this repository?"
    and the brief never arrives. `start` looks for trust before it opens anything (the folder's
    entry in Claude Code's own config, read only) and says in one line that the user has to open
    that folder once themselves. No script answers that question with yes.
12. **A session without a transcript cannot be closed**: "its transcript was not found", and
    worktree, branch and record stay. It has nothing to lose, so `close` ends it when its program
    has ended and its worktree is clean and holds no commit of its own. One such record (session
    48d7d327) still says open.

13. **A worktree that the session removed from git itself**: `close` prints "worktree kept at ...:
    fatal: ... is not a working tree" and leaves an empty folder. A folder git no longer knows and
    that holds no file can go; one that holds files is named with their count.

A session `how-others` reads how other projects run this lifecycle. Its page is input for the
design; nothing waits for it. Points 11 and 12 come after 1, 2 and 4.

## Rules that hold for all of it

- Nothing closes by a timer alone, and nothing without the check for work that is nowhere else.
- The user's own sessions and those handed over stay out of it.
- The session that works on the tab display is told the name of the new field in the records:
  `resting`, `{"for", "since"}`.

## Where each point went

- **1, 3**: `stands`, `wait`, `room` (`sessions.py`). **2**: `rest --for` and `--until-merged`, and
  a session's own line `RESTING:`.
- **4**: `take_over`, and `adopt <name>` by hand. **5, 6**: a sentence each in SKILL.md, "Across
  repos".
- **7**: `plans/2026-12-26-scan-knows-the-users-private-repos.md`.
- **8**: the scan reads what the remote lacks, so `start --worktree` needs no upstream.
- **9**: SKILL.md said it already ("Read the diff, not the report", "The driver runs the joint
  check").
- **10**: settled with `ask --decision`, before this batch.
- **11, 12, 13**: `need_trust`, `never_began`, `clear_folder`.

From the page in the `dev` vault, all built but two:

- **The LEFT list as a session's first act**: not built. The brief holds the deliverables and the
  record now keeps its path, which `job` prints; and a list at the beginning reads as "I am done" to
  `unsettled`, `still_needed` and `tidy_up`.
- **`--after`**, patrols, mail, heartbeats and a second level: not now, or not at all, as decided.

## What the driver saw on 2026-12-26, and what became of it

- `watch --context` refused the driver's own name: taken now. Its own context was watched before
  too, from 90%, under the name "this session".
- `watch` told the same again: it remembers now. The old word still works beside `wait`.
- `rest` by hand for every pull request: `--until-merged <branch>`.
- `--left` typed again: `--left-as-said`.
- Five lines in `list` for a session at work: one.

## Not tried for real

- [ ] `wait` with a live driver over a real merge, a real question and words the user typed. It was
      run against a copy of the real records only.
- [ ] `close` on a worktree of gigabytes, and one held by a background command of the driver.
- [ ] `adopt` and `job` by a driver after its compaction.
- [ ] All of it on Linux.

The next driver that uses it answers these here. Then this plan is retired.

## Migrated to

- Built in: f9cefa7, 32ab375, 80f4bdd, 82ecbc4.
- Still open: plans/2026-12-28-loose-ends-from-retired-plans.md, under orchestration.
- Not migrated: the reasoning and rejected alternatives above, read back with `plans.py archive`.
