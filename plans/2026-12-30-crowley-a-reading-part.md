---
status: landed
updated: 2026-12-30
source_repo: ~/plans
source_session: 5f51a623-1d91-46b7-a6a5-44caa2621db9.jsonl
source_moment: 2026-12-30T14:11:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# Crowley a reading part

## Context

The user, 2026-12-30, to the game's driver: "i'll need the results of reserach in the catalog
somehow, i won't read it from here", then "they can go to crowley too, no problem, just need them
somewhere organized" and "and easy to reference inside our own system". It fits decision 423 of the
game (2026-12-25): lessons, vocabulary, studies and the library move beside the decisions; nothing
shows them there yet.

Today a thing is put there with `crowley.py show --text`. Read in the code (head office,
2026-12-30): it stays until the person says something on it and a session takes that; `take` then
drops it, files and all (`desk.py` `_take_sight`, `desk_state.py` `drop_sight`). So a piece read and
commented on is gone.

## Progress

- **2026-12-30, point 6 is built.** `take` on a shown thing keeps it on the desk and writes it, with
  its text, pictures and the person's words, to `docs/reading/<number>.md`
  (`skills/plan-conveyor/scripts/desk_reading.py`). A published repo keeps that file in the plans
  store (`_reading/<repo>/`), and without a store it holds neither text nor words. An answered thing
  can be opened from the Archive for 30 days; points 1 to 4 give these files a lasting list.
- **2026-12-30, points 1 to 5 are built.** A Reading tab in Crowley; `crowley.py reading` writes a
  piece and `readings` finds one; `take r-<n>` adds what was said, and the piece stays. Kept shown
  things are pieces too. Unit tests in `tests/unit/test_desk.py`, three flows in
  `tests/browser/test_flows.py`.
- **Taste, taken the plainest way, for the user to change:** the name is "reading 12"; a fifth tab
  rather than a list beside the questions; new pieces stand first under "New", newest first; the
  labels are chosen with the existing Group box, plus Day; the search box is in that tab only; a
  piece is answered with "More" or a few words; a press on the tab opens the newest piece, which
  then counts as read.
- **Left:** a piece's pictures are kept outside git, so another computer shows the piece without
  them. No project's research is written as pieces yet; whoever studies next uses `reading`.
- **Seen and left:** an answer to a _question_ that is changed before any session reads it keeps
  only the newest words in the record; the earlier ones stay in the desk's `done/` folder.

- **2026-12-31, read, ask and link** (the user, 2026-12-30: "i'd like a mark as read or similar
  button", "send prompts about them", "do some opeartions with the pages being linked to one
  another"). A piece is unread until "Mark as read"; opening only counts it as started, so what the
  old code had marked by opening shows as started and unread, its record untouched (one piece on
  this computer). Every send is kept and shows sent, taken or done. Links are `[[./3|title]]` under
  `## Links`, both ends shown. A link made on the page reaches a session like any send, and `take`
  writes it: the page itself writes no file of a repo. Proven by `tests/unit/test_desk.py` and
  `tests/browser/`.
- **Choices a session made, for the user to change:** what is sent waits 10 minutes for a writer
  that is at work but not listening, then goes to anybody who waits; the Reading tab keeps the last
  piece and the scroll place in this browser; done means a follow-up (`--answers`) or
  `say --state done`.
- **For a move into the dev vault, not built:** files are bare numbers that collide across repos
  (links are relative, `./3`, so they hold beside each other only); a piece in the store that links
  to one in a repo does not resolve in Obsidian; pictures are `pic:` names that Obsidian cannot
  show; read, opened and done state is outside the file, keyed by the document's path in its repo;
  unknown frontmatter keys survive a save. **Stop here on numbered files** (the user's design
  session, 2026-12-31): no more that needs a numeric id, no mover or copies of notes, no new link
  kinds; the design of one knowledge system is not decided by the user yet.
- **Not tried:** the links in Obsidian itself; two tabs sending at the same moment.

## Recommended direction

A **Reading** part beside the questions.

1. Organized by labels, not a tree (subject, project, day, who asked); new and unread first; found
   by a word.
2. Each piece has a short, lasting name, usable in speech, commits, plans, decisions and pages, like
   a decision's number; links both ways between a piece and the decisions and plans that rest on it.
3. A short version first: a picture or two, one sentence, five points, how sure it is, three minutes
   at most; the long page one press behind. The page in the project's repo stays the only original:
   Crowley shows it and holds no second copy.
4. The person can answer there: a word, or "tell me more", and the piece stays afterwards.
5. Published nowhere: other games' pictures are for private study.

6. Nothing is lost on submit (the user asked, 2026-12-30: "are we losing information after
   submitting it in crowley?"). Checked that day: an answer to a question goes into its record in
   git, and every answer stays as JSON under the desk's `done/`. But `take` on a shown thing deletes
   its text and pictures, and what the person said on it is then only in `done/` on this one
   computer, outside git. Keep the shown thing, and put the words where they last.
