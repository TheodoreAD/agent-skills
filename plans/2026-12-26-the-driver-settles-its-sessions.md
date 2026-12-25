---
status: in-progress
updated: 2026-12-26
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

## The next batch, for a fresh session

Chosen by the driver session on 2026-12-26 from a page in the user's `dev` vault,
`30-resources/knowledge-tooling/the-life-of-a-subordinate-session.md`, "What it means for ours" (its
numbers in brackets). In this order, each a small commit with a test, and SKILL.md not longer than
its 5591 words.

1. **`wait`, with six words for how a session stands** (1, 2): works, asks, finished, rests on
   purpose, stopped without an end, gone. The driver runs it in the background, like `gh run watch`:
   no hook, no timer. It takes in what `watch` does, so that a driver has one waiter.
   - `watch` is most of it already: `unsettled` in `sessions.py` tells finished, rests, stopped,
     gone and never began. Missing are "asks", and what the user typed. So rename and extend it;
     don't build a second one.
   - `rest` is set by the driver today. The page wants a line from the session,
     `RESTING: <why>, until <what>`. Both should give the same word.
   - **That it wakes an idle driver and survives its compaction is proven**, both on 2026-12-26:
     every background command of the session that wrote this woke it when it ended, and a watcher
     that the driver had started before a compaction ended eight minutes after it and woke the
     driver as usual. After a compaction the harness itself tells the driver each running command
     with its id.
2. **The LEFT list as a session's first act** (first idea): every deliverable on it, struck out as
   it is done; `close` reads the last state.
   - [PITFALL: today a reply with a list headed LEFT means "I am done", for `unsettled`,
     `still_needed` and `tidy_up`. A session that writes one first would be named as delivered, and
     `tidy` could close it when its driver is gone. So the list of the beginning needs another
     heading, or a mark that says it is not the end, before the closing words ask for it.]
3. **`start` refuses inside a session that was itself started** (3), and says the way out: ask the
   driver for a sibling. A session that was handed its job may start others.
4. **`close` checks each file named in `--left`** (6): it exists and git holds it. Look before the
   worktree goes, in the worktree, the repo and the plans store. An item without a file ("for you:
   merge") is allowed.
5. **`job` and `adopt`** (4, 5): the whole of a job on one page after a compaction. The record keeps
   only the first line of the task, so keep the brief's path too. `take_over` in `sessions.py`
   already makes the next driver in the same repo the starter of one whose own is gone;
   `adopt <name>` is the same by hand, and tells the session who drives it now.
6. **What the user typed into a worker, word for word**, in `read` and `wait` (8). `typed` finds
   those turns already. And one sentence in the skill: two tries, then up (9).
7. **Points 11 to 13 above** are written and were never run: `apply-points-11-to-13.py`, attached,
   changes `sessions.py` and its tests when it is run once from the root of the repo. It was written
   against the commit that builds points 1, 2 and 4. The rule on trust was tried on 39 real records:
   all 37 sessions that ran were in a trusted folder.

Then 8, 5, 6, 9 and 10 of the list. Not now: `--after` (7). Not at all: patrols, mail, heartbeats
and a second level (10).

## Progress

- 2026-12-26: 3 is committed (75c6f94). 1, 2 and 4 are built and in the gate, and were tried on that
  night's 18 open records, read only: two that had delivered and two that never began were named,
  and none that was at work. SKILL.md had 5596 words before and has fewer now. **Next**: 11 and 12,
  then 8, 5, 6, 9, 10, and the plan for 7.

## Attachments

- `apply-points-11-to-13.py` — committed, 11 KB, attached 2026-12-26
