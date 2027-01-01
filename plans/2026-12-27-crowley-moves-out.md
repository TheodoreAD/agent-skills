---
status: in-progress
updated: 2027-01-02
source_repo:
source_session:
source_moment:
source_plan:
---

# Crowley moves out: a tool of his own

## Context

Crowley is the page where the user answers what their sessions ask, today
`skills/plan-conveyor/scripts/desk*.py` and `decisions.py`. The user, 2026-12-27: "crowley can be a
standalone creature of my eternal night, fits my dark theme (: we should be fluid about how our
tools evolve."

[DECISION: he becomes a tool of his own (the user, 2026-12-27).]

[DECISION: the order is, first a game of the user's that has an older page of its own moves onto
Crowley and gives that page up, then Crowley moves (the look over all our tools, agreed by the
driver, 2026-12-27). Its page changed 28 times in December beside this one; moving first would leave
three versions.]

Of step 1 the five gaps below are closed; the game's change-over and all of step 2 are not begun.

## Step 1: what the game's page has and ours lacks

Read from both pages' code on 2026-12-27, not from memory.

**Ours had to gain, before the game can live on it. All five were built on 2026-12-27:**

1. **A moving picture**: the first frame, with a Play button, so that nothing moves by itself. Five
   of the game's picture sources make them, though none of its twelve open questions has one now.
   The check for a light ground has to look into one, and today only a plain PNG passes it.
2. **"What comes next"**, one line for the whole batch, shown when nothing is left to decide.
3. **The order of subjects.** The game's subjects carry a number. Ours come by name, after those
   that hold work up.
4. **Links to related questions** under Details. 38 of its records name some; ours reads the field
   and does not show it.
5. **Small copies for the list.** Ours loads the whole picture to show it as a stamp, and the game's
   are large.

**Small, only if somebody misses it**: a picture that is text; a subject of more than eight
questions cut in two, where ours only tells the agent that it is too full.

**Ours stays as it is, and the game's questions follow:** three options at most (one of its twelve
open ones has four), and 40 words to explain a thing where the game allows 90. The user asked for
bites.

**Stays in the game**: drawing the pictures, the mark under them, darkening one that was drawn
light, and the check that two options do not show nearly the same picture. They run before a picture
leaves the game.

**Named as missing before, and there already**: now beside new, several views of one picture, words
above a choice, an option that asks for words or opens a table, a crop, tables, a second round on
the page.

Then, by a session in the game's repo, while nothing there is half answered: a step that writes its
pictures and tables as the `--extras` file, its `AGENTS.md` naming Crowley, and its own page and
listener deleted.

## Step 2: the move

- **Takes along**: the page, the listener, the pictures, the answers, and `decisions.py`. The page
  cannot do without it, and `plans.py` never calls it.
- **Stays in each repo**: the records, as plain files in `docs/decisions/`. A project without
  Crowley still has them.
- **What he needs from plan-conveyor**: where a repo's records lie, and whether its folder is a
  client's, so that nothing private gets out. He asks `plans.py where --json`, half a second a call.
  Read on 2026-12-27: it gives the root, the store and the folder. It does **not** say whether the
  root counts as public, so that one key is added there. Where plan-conveyor is not installed:
  `docs/decisions/` in the repo, and the project counts as private.
- **How he is called**: a command `crowley` on the path, installed with `uv tool install` from his
  repo, and a short skill that says when to ask and how. `desk.py` and `crowley.py` in plan-conveyor
  go on for a while as two lines that call him and say so.
- **State**: `~/.local/state/crowley/`. The old folder is read until nothing in it is open, and
  nothing is moved while a session waits.
- **What breaks in plan-conveyor**: `guide decisions`, three places in its `SKILL.md`, its
  disclosure, the tests. In parallel-agents-taudelta: the places that name `decisions.py`. The
  game's sidebar in Herdr reads `waiting.json`; its address changes.

## Open questions

[DECISION: Public from the start (decision 18, 2027-01-01). (decided 2027-01-02)]

The question as it stood: is his repo public or private? The user's to say.

[NEEDS CLARIFICATION: who installs him on each machine? Proposed: `win-configs` on Windows and
`power-user-linux-setup` on Linux, each by a plan filed there.]

[UNVERIFIED: the page on Linux, and in a browser other than Chromium.]

- [DEFERRED: a way to try a branch's wording on the page before it is merged. The page shows the
  main checkout's text and adds only questions and answers from other worktrees, so a question
  reworded on a branch is not seen until the merge. An answer cannot land on other options by it:
  `take` compares the text that was answered with the record, and stops where they differ. A trial
  view that takes no answers would do. Found by the game's session, 2026-12-27.]

## Recommended direction

1. The game changes over, by a session in its repo, once this version is installed.
2. `plans.py where` says whether the root is public.
3. His repo, with the gate, the tests that exist, and the command. Then the short skill, the
   installs, and the two lines left behind.
