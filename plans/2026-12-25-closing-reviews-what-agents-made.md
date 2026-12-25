---
status: draft
updated: 2026-12-25
---

# Closing reviews what agents made

When a session closes, it looks at everything it made outside the project, says for each keep or
drop and why, moves what it keeps into the project, and only then the rest goes. The list stays.

## Context

The user, 2026-12-25, asked whether agents' scratch files may be deleted a week after their work is
merged: "agent cleanup should occur when sessions close, perhaps via session harvest, we should have
some sort of hook system for this, but not claude hooks specifically, something harness agnostic via
skills or something. might not be perfect, and we sometimes might have to investigate manually, but
should try its best to cover all situations. everything agents produce should be reviewed to see if
it's worth keeping while we have the context, ideally."

The same day: "when an agent spawned as a session by another one should also close by the action of
the original agent, otherwise i'll have to clean up things i never started, and i really want the
things i started to be able to live longer".

This answers the open question on scratch in `plans/2026-12-25-leftovers-clean-themselves-up.md`:
not by age. That plan keeps worktrees, branches and processes; this one has the review.

[DECISION: agents' files are reviewed at the close by the session that made them, and what is not
kept goes then. Nothing goes because of its age. The user, 2026-12-25, in the words above.]

## What was measured (one Windows machine, 2026-12-25)

Transcripts of the last 14 days: 134 sessions, 66 of which used a tool, and 891 subagents. There is
no client's root on this machine. The scripts and their data are local and not kept.

**What was left**

- **Scratch folders: 356, of which 241 are empty. 115 hold 562,737 files, 31.5 GB.** 61 of them
  belong to sessions of these two weeks that had been quiet for three hours: 26.1 GB. For 33 no
  session of these two weeks names them.
- **Agents' worktrees: 8 that `leftovers.py` names**, most for a `.cache` folder; 15 worktrees have
  one.
- **Branches made for an agent, without a worktree: 98, of which 85 are merged.** 96 are in one
  repo.
- **Processes: none orphaned** at the one moment looked at. Of 2,905 background commands, 8 have no
  end on record.
- **Beside the scratch folders in the temp folder**: 161 profiles of a headless browser, 6.5 GB, and
  about a hundred folders that repos' own tests and checks left. Nothing there says whose they are.

**Was it opened again?**

- Of 3,005 files written to scratch with a file tool, **79 (3 %) were opened by somebody else after
  their writer had ended, all within the same session**: half at once, nine of ten within 3 hours,
  the last after 14.5 hours. Of 540 written to a worktree's `.cache`, 7.
- **No later session went back to another's scratchpad**, but for one mention within the same
  minute.
- This is a lower bound: a path that a script puts together from parts is not seen.

**What a close-out has to look at**

- A scratchpad has 41 entries at its top in the median, 385 in the largest tenth, 2,124 at most.
- **145 of the 5,686 entries hold 95 % of the size.** Two thirds of it are clones and folders with a
  `.venv` or `node_modules` in them.
- The rest is small and many: 5,060 loose files, 830 MB, half of them one-off Python scripts, a
  quarter pictures.

**What follows for the design**

1. The review goes by group, not by file. A script does the grouping and the sizes, and the session
   gives the reasons.
2. A subagent's files are reviewed when its session closes, not when the subagent ends: that is when
   the 79 were needed.
3. **A folder's name does not prove whose it is.** Later sessions in the same project went on using
   the harness's folder of an earlier one, for up to 71 hours after its last word, in 6 folders. The
   likely reason is `/clear`, which gives a new session id and leaves the folder. So "the session
   with this id has ended" is no proof that a folder is free.

## The design

One script, `closing.py`, beside `leftovers.py` in `session-harvest`, and one step in that skill's
close-out. Python's standard library only and no hook of any harness: an agent of any kind runs it,
or does the same four steps by hand.

**1. List.** `closing.py list --scratch <folder>` prints what the session made outside the project:
the entries of its scratch folder, the ignored files in its worktree that `leftovers.py` would name,
and whatever a declaration (below) points to. One line for each group, with kind, count, size and
date. Loose files of one kind are one group with their names. It proposes an answer only where it
can prove one:

- a clone whose commits are all on its remote, with nothing changed: drop
- folders every repo can make again (`.venv`, `node_modules`, caches): drop
- the same content already in the project's git: drop
- everything else: no proposal

**2. Answer.** The session writes the answers into the list, a line each:

```text
drop  probe-*.py          tried the date formats; the result is in plans/x.md
keep  harbour-map.png     docs/images/harbour-map.png   the plan shows it
```

An answer may cover a pattern. What has no answer is listed as open, and nothing goes while one is
open.

**3. Keep.** The session moves what it keeps to its place: a plan's attachment
(`plan-conveyor attach`), the repo's `scripts/` or `docs/`, or the vault. `closing.py` then checks
that the content is there and committed.

**4. Drop.** `closing.py apply` removes the rest, with the deletion of `leftovers.py`: each path is
named in the output, a link or a junction is taken away and never followed, and a folder in use
stays whole. It judges again right before.

**The record** is the answered list itself, written before the first deletion to
`~/.local/state/session-harvest/closings/<date>-<session>.md`: every entry, with its size, answer
and reason. It stays on this machine, since such names can be private. `closing.py dropped <word>`
searches it.

### How a skill or a repo adds its own step

A small file says what it leaves behind: `references/leaves-behind.toml` in a skill, or
`.leaves-behind.toml` at the root of a repo, read from its default branch.

```toml
[[leaves]]
what = "Profiles of the headless browser that the picture tests start"
where = "{temp}/my-check-*"
review = "Nothing to keep: the pictures are in build/"
remove = "delete" # or "ask", or a command for the agent to run
```

- **It is data. `closing.py` never runs a command out of it**: it prints the command, and the agent
  runs it under its own permissions. Otherwise a cloned repo could have its commands run by the
  close-out.
- `where` counts only below the temp folder, the user's state and cache folders, and the worktree.
  Anything wider is refused, with a line that says so.
- What a declaration finds is listed as "this session's" only if it is younger than the session.
  Otherwise it is listed and kept.
- `.worktree-rebuildable` stays as it is.

### Who closes what

| **Case**                          | **What happens**                                                                                                                                                                                                       |
| --------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **A subagent**                    | Works in its own folder in the session's scratch folder, and its report names what is worth keeping. It deletes nothing. The session reviews it at its own close.                                                      |
| **A session an agent started**    | Lists, answers and keeps before its last message. `sessions.py close` refuses while an entry is open, as it does for ignored files, and drops the rest after the driver has read the reply.                            |
| **A session of the user's**       | Nobody else closes it or touches its files. It does the review in its own close-out, when the user asks for one. A checkpoint drops nothing.                                                                           |
| **One that died without closing** | Nothing goes. `sessions.py reopen` brings the conversation back and it closes itself out, which is the only way to still have the context. Where that is not possible, `closing.py old` lists the folder for a review. |
| **A repo without our tools**      | The same: the scratch folder is not in the repo, and the script needs nothing from it. In another harness the agent gives the folder with `--scratch`. Without Python it follows the four steps in the skill's text.   |

### What stays a job for a person

- Folders whose session is gone and cannot be reopened. `closing.py old` lists them by kind, size
  and date; a session proposes, the user decides.
- What lies in the temp folder with nothing that says whose it is.
- Processes: named and never stopped, as in the plan on leftovers.
- Branches that are not merged, stashes, Docker images.

## Order of work

1. `closing.py old`: read-only, for the driver's review of the 356 folders. It shares the reading
   with `list`.
2. `list` and the answers.
3. `apply` with the record. Tests with a link and a junction out of the folder, a file in use, a
   path over 260 characters, an entry that appears after the answers, and a kept file that is not
   committed.
4. The step in `session-harvest`, and the lines for briefs and for started sessions in
   `parallel-agents-taudelta`.
5. `sessions.py close`: refuses while an entry is open; `--unreviewed "<why>"` goes past it, and the
   record says so.
6. The declarations, tried on one repo first.
7. Close-out of this plan: compare with the numbers above after two weeks, move the reasons to the
   skill's `references/rationale.md`, and retire it.

**Found on the way**: `harvest.py` does not recognise the scratch folder on Windows (`claude\s\…`
where it expects `claude-…`), so its sweep reports scratch files as if they were ordinary ones.
Tried 2026-12-25. Fixed with step 2.

## Open questions

All three are design, and the driver can settle them:

- [NEEDS CLARIFICATION: may `sessions.py close` refuse because of scratch that nobody reviewed?
  Recommended: yes, with `--unreviewed`. Without it the review is only a request in a brief.]
- [NEEDS CLARIFICATION: does what is dropped go at once? Recommended: yes, because no later session
  was seen going back to a scratchpad, and a waiting time needs somebody to end it. The other way is
  a holding folder for a few days.]
- [NEEDS CLARIFICATION: does the declaration get a file of its own? Recommended: yes.
  `.worktree-rebuildable` means "goes without a look", which is a different promise.]

[UNVERIFIED: that `/clear` is why a folder is used under a later session's id. It was inferred from
who wrote where. The design holds either way, since it never takes the id as proof.]

## Progress

- 2026-12-25: measured, and the design written. Next: the driver's word on it, then step 1.
