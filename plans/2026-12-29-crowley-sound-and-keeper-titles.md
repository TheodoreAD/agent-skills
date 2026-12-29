---
status: in-progress
updated: 2026-12-29
source_repo: ~/plans
---

# Crowley sound, and what sessions and spaces are called

## Context

Four faults of 2026-12-29.

1. The user could not play a question's sound where they looked at it: "i don't see a way to play
   the music for this decision". The page had a player in Chromium and served the file rightly.
2. "the keeper sessions are still called counter": records from before the rename kept the title
   "Counter" and `kept_for` "it is the counter".
3. "the spaces should have the name of the repo, unless there is a clash": a worktree session in a
   repository with no space made one named after the worktree.
4. A session that runs a crew in one repository's main folder is called Foreman ("yes, rename it to
   Foreman"). Head office works across repositories, a keeper looks after one with no crew.

## As built

- A sound has a Play button with a word, which says Stop while it plays; the file's full path stands
  by the question, for a view that cannot play it. An open page is told of new media by a `shows`
  mark of each question, apart from the mark of its words (`desk_screens`, `desk_listen`,
  `desk.js`).
- `sessions.py`: old keeper records are read in today's words (`todays`), a new space is named and
  rooted on the repository (`make_space`, `space_name`), and a keeper's tab is "🏗️ Foreman" while it
  has a crew (`wear_foreman`, `off_duty`).

Why the user saw no player is not known: a tab opened before the question was redrawn is the likely
cause, another view of the page the other. Both are covered; neither was reproduced.

## Steps

- [x] Sound button, path, and news of changed media, with tests
- [x] Old keeper records, space names, Foreman, with tests
- [x] Full gate on Windows (3592 passed), Linux tests (685), pushed as `8133df2`, CI green
- [ ] Install, then see live: a Play button on a question with a sound, and a keeper with a crew
      titled Foreman. Neither was seen outside the tests (no question on the page had a sound on
      2026-12-29). Land this plan then.
