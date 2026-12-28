---
status: landed
updated: 2026-12-28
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

## Rulings (the driver, 2026-12-25)

The driver session read the design and approved it with one change. These are its rulings, not the
user's words.

1. **`sessions.py close` refuses while scratch is unreviewed**, with `--unreviewed "<why>"`. The
   price stays low: one answer may cover all that is left ("drop the rest: one-off probes, results
   in plans/x.md"), and a folder that is empty, or holds only what the script can prove, needs no
   answer. Measure on three real closes what the review costs in tokens and minutes. Over about two
   minutes, make it less.
2. **Gone at once is only what is large or can be made again.** Small dropped entries go to a
   holding folder in the state directory for 14 days, and the next `apply` of any session empties
   what is older. The limit comes from the data, so that a normal close holds a few MB.
   `closing.py dropped <word>` says where a thing is and until when. The reason: 145 entries hold 95
   % of the size, and a pattern answered wrongly would be gone for good. If this takes more than
   some thirty lines, ask the driver before building it.
3. **Declarations get a file of their own**, data only and never executed. Built last, and only for
   what was measured: the browser profiles first.
4. **`closing.py old` shows for each folder whether it is in use**: open in a live process or a
   running session, or written to today. The driver reviews its output with the user. No session
   deletes any of it by itself.

This changes two lines above: "Drop" and "Order of work", step 3, now include the holding folder.

(closed here: UNVERIFIED: that `/clear` is why a folder is used under a later session's id. It was
inferred from who wrote where. The design holds either way, since it never takes the id as proof.]

## As built

**Step 1, `closing.py old`** (2026-12-25), 9 to 17 seconds on the Windows machine:

- **Whose folder it is comes from the transcript's own record** of what Claude Code told the session
  at its start. All 29 running sessions had one. Paths that a session merely printed don't count:
  otherwise the output of this very command would mark every folder as in use.
- **If a running session doesn't state its folder, no folder without a known owner is called free.**
  The first version looked in the wrong field of that record and found no owner at all, without a
  word. This makes such a miss visible.
- **What it doesn't see**: a program that only holds a file open, without having the folder as its
  working directory or in its command. The rename in `apply` finds those on Windows.
- **A folder of an ended session that a running one names in its commands is "free", with "named by"
  beside it.** Look at those first.
- First count: 150 folders with files, 31.7 GB. In use 42 (7.5 GB), written today 7 (25 MB), free
  101 (24.2 GB). 30 have no known owner. The count includes folders by project name, from before
  Claude Code changed its layout, which the 115 above leave out.

**Steps 2 to 5** (2026-12-25), where they differ from the design:

- **The record is JSON**, one file for each session, since `dropped` and a second review read it
  again. The path is `closings/<date>-<session>.json`.
- **A third answer, `ask`**: the thing stays where it is, for a person. In a worktree it is refused,
  because it would go with the worktree.
- **The limit for the holding folder is 5 MB for each entry.** On the folders measured above a close
  then holds 0.5 MB in the median and 4 MB in three of four.
- **Output of background commands needs no answer up to 5 MB**: it is the harness's own copy, and is
  held like the rest. More than that needs one.
- **A clone goes unasked only if its remote is another machine**, it has no commit, stash or file of
  its own, and its settings name no program that git would run.
- **A list over 25 entries is summed up by kind.** The largest scratchpad had 2,124.
- **`tidy` closes a session that did not review its files, and leaves them**: nobody is there to ask
  it, and the tab would stay for good. The record of the session says so.
- **`sessions.py close` looks at the worktree again after the clean-up**, and keeps it if ignored
  files could not be taken away.
- **A running session may write its output to the folder of an old session id.** `old` called one
  such folder free, and the session living there said so when asked. The transcript has the path in
  `backgroundOutputPath`; `old` and `apply` go by that now.

(closed here: UNVERIFIED: a review in a real close, with its cost in tokens and minutes. `list` and
`check` take 1 to 2 seconds on this repo's own session. Three real closes after the merge give the
rest.]

## The old folders (2026-12-25)

All 82 free folders with files in them were looked into, and the answers are in the records on that
machine. **Nothing was removed; that waits for the user's yes.** 23.6 GB: 22.5 would go at once,
0.65 would be held for 14 days, 0.45 needs a person. How it was judged:

- 492 notes stood in no repo word for word. About fifteen of them hold findings or research; each
  was looked up by its subject, and a vault, a doc or a plan has it. The others are briefs, texts of
  pull requests, old status notes and copied pages, and were judged by name and first lines.
- No plan or doc points to a file in a scratch folder.
- 15 clones with commits on no remote hold no file at their tips that no repo has. The others are
  trials in throwaway repos.
- Pictures were judged by the folder they lie in, not one by one.
- The five sessions that name a folder were asked, and need nothing.

After the yes: `closing.py apply --folder <path>` for each. It judges again, and refuses what is in
use by then.

**The browser profiles** come from Edge, started by hand with `--headless` in sessions of one game
repo: 156 on 2026-12-12, 5 on 2026-12-22. After the yes:
`closing.py answer --declared "drop
temp/HeadlessEdge*: <the user's words>"`, then
`apply --declared`.

## Step 6, the declarations, as built (2026-12-25)

**Where the profiles come from**, tried on Windows with four starts each way: Edge with `--headless`
and no `--user-data-dir` leaves one `HeadlessEdge<digits>` folder for each start. With that option
it leaves none. Chrome leaves none on Windows (one start) or on Linux (two).

- **No script or skill of ours starts Edge that way.** The code that starts a browser goes through
  Playwright or names a folder. The commands were typed by sessions, most of them for pictures of
  the game repo's catalog pages. Since 2026-12-23 every one found in the transcripts names a folder,
  in the scratchpad or `.cache`, which the review covers.
- **The cure stands where a session meets it**: in the declaration's text, which `list` and `old`
  print, and in a plan filed for the game repo, for its page on the catalog. No rule for every
  session: it would cost each of them, for a habit that has already changed.

**How it differs from the design:**

- **The declaration only puts things on the list. It never answers for them.** So `remove` is gone:
  with it, a cloned repo's file could have had things deleted that nobody looked at. The one thing
  that goes unasked is a profile with Edge's own name for it. A browser profile with another name
  may hold somebody's logins.
- **`where` takes one name in the temp folder, no state or cache folder.** Nothing was measured
  there. The name begins with four plain characters, and never fits the harness's scratch folders.
- **Younger than the session does not prove that the session made it**, since others run at the same
  time. So `drop *` leaves declared things out, and one in use stays without failing the close.
- **On Linux, what was written to within the hour stays**: only Windows refuses to move an open
  file.
- **Older ones are never the session's own.** `old` counts them, and `--declared` is for them, after
  the user's yes. There each needs an answer, Edge's profiles too.

(closed here: UNVERIFIED: macOS, for the profiles and for the script.]

## Progress

- 2026-12-25: measured, and the design written.
- 2026-12-25: approved by the driver, with the rulings above. Step 1 built and tested.
- 2026-12-25: steps 2 to 5 built and tested, both skills changed, `harvest.py` fixed for Windows.
  The old folders reviewed. Next: the user's yes on those; the driver's merge, so that the installed
  copies have it; three real closes measured; then step 6, the declarations.
- 2026-12-25: paused by the driver. **Done and committed**: steps 1 to 5, on the branch
  `worktree-closing`, not merged and not pushed. **Half done**: nothing in the code. **Waits**: the
  user has not been asked yet about the old folders, the empty ones, the browser profiles and the
  four cases to judge (two folders of private documents and disk copies, six unpushed commits for
  somebody else's repo, Claude Code's own `bundled-skills`), so none of them may be removed. The
  driver has the page with the numbers; the answers are in the records under
  `~/.local/state/session-harvest/closings/`. **Next step, exactly**: when the driver writes, ask
  whether step 6 comes before or after the merge. Then build the declarations: read
  `references/leaves-behind.toml` of the installed skills and `.leaves-behind.toml` from a repo's
  default branch in `closing.py`, as data only, with the profiles of the headless Edge as the first
  one. After the merge: one real close each of three sessions, measured in tokens and minutes; this
  session can be the first, its answers are written.
- 2026-12-25: merged, pushed and installed by the driver, full gate green. The user is asked about
  the old folders and the profiles; the answer comes through the driver. Step 6 built. **Next**: the
  driver's merge of it; the old folders after the yes; three real closes, whose cost the driver
  reports; then step 7.
- 2026-12-25: the first real review, by a session of about ten hours with 107 MB of scratch: 5
  calls, the last 5 seconds long, and one thing found that was worth keeping. Two things were
  unclear and are mended: the refusal of `ask` in a worktree says where to move the file, and `list`
  shows a large or mixed folder one level deeper. Two more real closes to come, and what `apply`
  says.
- 2026-12-26: three real closes, all under the two minutes the driver set. The first: 5 calls for
  the review, 8 things taken away, the whole close within two minutes. The second: 50 seconds, 29
  things. The third: 36 seconds and 3 calls of the driver's, 153 things, its review complete before
  anybody asked. **Next**: the old folders after the user's yes, then step 7.

## Migrated to

- Built in: d74a028, b20f60b, ec2e947, 573140d, 8f3b8c0 (closing.py).
- Still open: plans/2026-12-28-loose-ends-from-retired-plans.md, under orchestration.
- Not migrated: the reasoning and rejected alternatives above, read back with `plans.py archive`.
