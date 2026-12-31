---
status: in-progress
updated: 2026-12-28
source_repo: personal/herdr-tsukimori
source_session: d347580a-439a-4516-a33f-b567891699c1.jsonl
source_moment: 2026-12-23T11:38:00Z
source_plan: # facts, no plan there owns them
---

# Herdr skill: what subagent files and scrolling really do

## Context

`herdr-mods-taudelta` gives a rule that caused a bug, and lacks what a day of work on the sidebar
and the Session panel found out. All of it is in the public code of herdr-tsukimori too, in comments
at the lines concerned.

## Evidence

**The wrong rule**: `references/files-and-processes.md`, rule 5: "A finished subagent whose
`.meta.json` says so is never read again." The user, 2026-12-23: "the main session of a project has
three subagents but only two are showing. i've seen this yesterday too". The third had finished, was
sent another message and ran again (herdr-tsukimori #90).

**Claude Code's subagent files** (`<session>/subagents/agent-<id>.meta.json` and `.jsonl`), each
measured on this PC:

- `"finished": true` is written when a subagent ends by itself, and **taken out again when it is
  sent another message** (#90).
- One that is **stopped gets no mark**. The last record of its transcript says "[Request interrupted
  by user". Of two weeks' subagents, 777 had the mark and all 17 others ended on that record (#98).
  The user saw it: "the subagent still shows in the left panel".
- The transcript **opens with messages queued in the session, with their own older times**: in 26 of
  60 the first record was more than a minute older than the first prompt. When it began is the time
  of the first `user` or `assistant` record (#93).
- `toolUseId` is the id of the call in the session's transcript that started it (#96).

**Reading**:

- Many small files are read together: 228 `.meta.json` took 11 ms with `Promise.all`, and 38 to 299
  ms one after the other. No program starts.
- `hc file read` past the end of a file answers with its number of lines, so the last lines cost two
  calls whatever its size. Over 64 MB it refuses, and the last bytes are read instead.
- What is read "now and then" must be spread. 248 files each due at every 20th poll were all due at
  the same one: 10 to 28 s (#95).

**Herdr**:

- `scroll_to_item` scrolls no further than it must: an item taller than the area shows its end. A
  second request a frame later shows its start. Asked before the content has loaded, it moves as far
  as there is content (traced: 101 px), so ask again when it is there (#97).
- A block with a width of 0 counts as on screen: it gets its mod's commands and draws nothing (#91).
- A command goes only to a view on screen. To tell something to a view that is just coming up, leave
  a shared value with the time in it, and let the view's own timer carry it out and forget it (#96).
- `herdr-app do` answering `ok` says that the mod is loaded, not that the command did anything.

- **`unlink` and `mkdir` are refused outside `~/.config/herdr-app`.** `files-and-processes.md` says
  to use them natively (its line 52, and rule 7 under it), and the skill's own probe example does so
  inside that folder, where it works. herdr-sessions followed the skill and saved nothing on a new
  computer, while here the folder was already there (#106). Say where they work, and what to do
  elsewhere.
- **`layout.show` of a panel that opens for the first time chooses its own tab a moment later**, and
  undoes a `layout.select` sent right after it. Wait about 1.5 s, or look again
  (`tasks/showcase.py`, #109).
- What a panel has read and which rows are open are two things. Clearing the first and keeping the
  second leaves "Reading…" for good (#108).

**The test that was missing**: a second Herdr with an empty home (`HERDR_APP_HOME`, `HC_SESSION`,
its own `USERPROFILE` and `LOCALAPPDATA`; `tasks/demo/window.py`). It found the first and the third
of these within a day. It belongs in `probing-the-live-app.md`, and before every release of a mod.

**Method**: three faults of the day passed every test and showed only in the running app: the
timeline that did not scroll, the scroll that came too early, the stopped subagent. Each was found
by looking or by the user's click.

## Open questions

None.

## Recommended direction

1. Correct rule 5: a finished one is read seldom and in its turn, and its small file at every look.
2. The subagent files in `references/claude-code-transcripts.md`, the reading in
   `files-and-processes.md`, the rest in `api-facts.md`.
3. Raise the first in SKILL.md's list of failures that say nothing: an end mark in a file is not for
   good, and may never come.

## Migrated to

- rule 5 of `skills/herdr-mods-taudelta/references/files-and-processes.md`, corrected; the reading facts and where `unlink` works there
- `skills/herdr-mods-taudelta/references/claude-code-transcripts.md`, `api-facts.md`, `probing-the-live-app.md`; failure 11 of SKILL.md
