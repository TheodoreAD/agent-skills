---
status: in-progress
updated: 2026-12-25
---

# One desk for deciding

The desk is the pages on which a person answers a project's open questions, corrects what was
understood and sees what became of an answer. This plan makes it generic, on top of the decision
ledger (`skills/plan-conveyor/scripts/decisions.py`). "Desk" is a working name.

## Context

A game project built such pages for itself and tried them on eight real questions, all answered.
They are about 90 KB: a listener on this computer only, a check on each question's length and parts,
one question a screen, and a page that stays alive after the answers are sent. They read that
project's own question files and draw its pictures, so no other project can use them.

Questions there live in five places: the project's question files, the ledger, the records of
`sessions.py ask`, the open-question tags in plans, and chat. The aim is one record a question, with
the ledger's number, however it is shown.

Rules given with the task: one session a project, the driver, puts questions on the desk; the person
never waits for the agents, and the agents seldom for the person; a desk shows its own project only;
a change in a tool belongs to the tool's repo.

## What was compared

### Where the code lives

| **Place**                        | **Who can use it**                                                       | **Cost**                                                                                     |
| -------------------------------- | ------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------- |
| **plan-conveyor** (taken)        | Anybody with the ledger, also a single session that starts no others     | The skill grows, and its description has to be measured for the new requests                 |
| **A skill of its own**           | Nobody without plan-conveyor too: it needs the records and their routing | Skills cannot import each other, so a second reader and writer of the record format          |
| **parallel-agents-taudelta**     | Only who drives several sessions                                         | The same second reader, and one session alone has no desk                                    |
| **Ledger and desk, a new skill** | Whoever decides, with or without plans                                   | `decisions.py` stands on `plans.py` for routing, the stores and the tags: all of that copied |

### What a project adds

| **Way**                      | **For**                                                      | **Against**                                                               |
| ---------------------------- | ------------------------------------------------------------ | ------------------------------------------------------------------------- |
| **A file it writes** (taken) | No code crosses; any language; the desk starts nothing of it | The project draws first, then calls the desk                              |
| **A Python hook**            | Draws only what is shown                                     | The desk would run in the project's environment, with its dependencies    |
| **Everything in the record** | One file a question                                          | Crops, screen sizes and captions are about drawing and not about deciding |

### Who writes the answer into the ledger

| **Who**                         | **For**                                                         | **Against**                                                              |
| ------------------------------- | --------------------------------------------------------------- | ------------------------------------------------------------------------ |
| **The waiting command** (taken) | Exact, since the page sends the option's key; nothing to retype | It writes in the working tree, so only the driver may run it             |
| **The listener**                | Written the moment it is clicked                                | A process nobody watches would edit a repo, and clicks are still changed |
| **The agent, with `reply`**     | As today                                                        | One more step to forget. It stays as the way for a pasted message        |

### `sessions.py ask`, `questions` and `settle`

| **Way**                                 | **For**                                             | **Against**                                                              |
| --------------------------------------- | --------------------------------------------------- | ------------------------------------------------------------------------ |
| **A pointer to a record** (taken)       | One text, one answer; the sidebar and `finish` stay | Works only where there is a ledger, so the old form stays for the others |
| **`ask` writes into the ledger itself** | One command                                         | One skill calling another by its installed path, which this repo forbids |
| **Remove them**                         | Least code                                          | Breaks who has no ledger, the sidebar, and the check in `finish`         |

## Recommended direction

### The parts

- `skills/plan-conveyor/scripts/desk.py`: the command line. Beside it the listener, the page, one
  style file and the scripts. Standard library only, Python 3.11.
- The desk reads and writes records through `decisions.py`. It has no question format of its own.
- What it keeps itself, under `~/.local/state/plan-conveyor/desk/<repo>/`: answers clicked and not
  yet sent, the inbox of what was sent, how far the agent has read, and "read, doing, done". None of
  it is needed once an answer is in the ledger.

### What goes where in a record

- **An option**: an answer. **Own words**: an answer once the agent has read them, exact where rule
  3 allows it.
- **A correction after sending**: a further answer on the same record.
- **An answer taken back**: that answer is removed, if nothing was recorded after it; otherwise the
  agent is told.
- **Not now**: `put-off`. **Show me more**: nothing is written; the agent is told.
- **What the agent understood**: the answer's `effect`, so the page and the ledger show the same
  sentence.
- **Done, with a page or a commit**: `carried-out`.
- **A question of the agent's about an answer**: stays with that answer, and the reply is a further
  answer. It gets no number.

### Rules for an answer

From the first eight real answers, and from reading the design against a crash and a public repo:

1. **Nothing is lost while no agent waits.** The listener keeps every answer on disk the moment it
   is given. `ask` turns what is there into records, at its start too. An answer leaves the state
   folder only when its record is written and reads back equal.
2. **An option without words is written by the command. An answer with words is not:** they may take
   the option back ("I need to know more first"), so the words win. The record stays open until the
   agent has read them and says what it understood, or says on the page that the question is still
   open.
3. **In a published repo the record gets the effect and "by user", never the words.** Those stay in
   the state folder, and the agent is told. A repo whose visibility is unknown counts as published.
   The page says where the words go.
4. **"Understood" can be a short list**, each point with its own state: one real answer held about
   ten wishes.
5. **The next set is offered right after Done.**

Tests for 1: two quick Dones, a correction during the write, `ask` killed halfway.

### The page, from its first use

- **Text**: 14 px, 15 on a wide screen. The first pages' 18 to 22 px were too large for somebody who
  comes from a terminal.
- **Own words are whole paragraphs**, up to some 250 words: a field as wide as the reading text,
  about seven lines, growing. Enter is a new line, Ctrl+Enter saves.
- **"Look at this and say what you see" is a question too.** It has no options, no advice and
  nothing to undo, so those rules do not apply to it. It needs the short question, at least one
  picture in sight, and what happens without an answer. Its heap is "for the eye", and its answer is
  own words, so rule 2 holds. No options and no picture stays refused: that is a question for the
  chat, or one not thought through.
- **Everything to look at is on the page**: no image viewer, no loose files. A result shown with
  "done" is there too.

### Finding every desk

Each desk's state folder holds a `desk.json`: the repo, the title and the port. The folders together
are the register, so no two desks write one file, and a start page or a sidebar can list them. A
repo under a client's root is marked so and never listed beside others: its name alone would tell.

### The commands

- `desk.py ask`: checks, builds, starts the listener if none runs, opens the page once and waits. It
  ends when something was sent: it writes down what rule 2 lets it, prints everything, and so wakes
  the agent. The next `ask` goes on. The driver commits the records.
- `desk.py check`: why an open question is not shown. The limits are those of the first pages
  (question 15 words, what sets an option apart 12, and so on).
- `desk.py say <number>`: understood, doing, done, or a question back.
- `desk.py build`, `answers`, `stop`.

An open question that passes the check is on the desk as soon as it is in the ledger, so there is
always a next set, and what holds up work comes first.

### What a project adds

One JSON file, `desk.py ask --extras <file>`: by record number, picture files with captions and alt
texts, which of them stand beside an option, "now" beside "new", tables, and links. Also a title and
colours. The desk copies the files it names and refuses any outside the project. With no such file
the desk works with words alone, and pictures already in a record's rows show.

### The listener

As built and tried: `127.0.0.1` only, `Host` and `Origin` checked, nothing served outside the built
folder, ends by itself. New: one listener and one port for each project, chosen once and kept, so
that no project's page can reach another's questions and a browser keeps its drafts apart.

### The pointer in `sessions.py`

- `ask --decision <number> --title … [--blocks …]` keeps only the title, what it holds up, the
  session and the path of the record. The sidebar shows it as today.
- It counts as open until the record holds an answer, is put off or is withdrawn. Every run of
  `sessions.py` looks and closes it, so `finish` still refuses while one is open and nobody has to
  `settle` it.
- `settle` on a pointer refuses and names the ledger's command. `--filed` is the ledger's `put-off`,
  `--moot` its `withdrawn`.
- Without a ledger all three work as before.

## Open questions

- The sidebar shows a pointer as open until the next run of `sessions.py`. If that is noticed, its
  mod can read the record's path itself: a change for that repo.
- Whether plan-conveyor's description should name deciding: to be measured against its neighbours
  before it changes.
- The name, the colours and the look are the person's choice. Until then: "Desk", and the first
  pages' style.

## Order of work

1. `desk.py check` and `build`, tried on a copy of the game project's records and on this repo,
   which has no pictures.
2. The listener, `ask` and `say`, tried in a headless browser on a port and a state folder of their
   own.
3. `ask --decision` in `sessions.py`, after the other change to `finish` that is under way there.
4. The guide: how to put a decision to somebody with the least to read. Then README, disclosure and
   the description.
5. Close-out: what lasts moves to `references/`, and this plan retires.

The first pages are still changing. Steps 2 and 4 take over their second round once it is merged.

## Progress

- 2026-12-25: the design, from reading the first pages' code, their findings, the ledger,
  `sessions.py` and the sidebar's reader. Nothing built.
- 2026-12-25: agreed with the driver of the game project, with the rules for an answer above added.
  The change to `finish` in `sessions.py` that goes first is on the branch `worktree-leftovers`.
- 2026-12-25: `desk.py check` is built (`tests/unit/test_desk.py`). Tried on a copy of the game
  project's records: 106 are open, 9 of them put off or waiting. All eight questions already written
  for its own pages pass every rule about words. Four of them lack only pictures, which its file has
  to bring; 89 have no short question yet. This repo has no records, so it still needs a trial with
  questions of its own.

- 2026-12-25: `check` is accepted and waits for its merge. From the first pages' use came the text
  size, long answers, and questions without options.

## Next

0. `check` accepts a question without options that has a picture to look at.

1. `desk.py build`: the page as files, from `check`'s desk. Take the style and scripts from the
   first pages once their second round is merged.
2. Then the listener, `ask` and `say`, by "Rules for an answer". `plans.py` cannot say whether a
   repo is published: it classifies whole roots, and one root holds public and private repos. So a
   repo with no remote is not published, for any other the host is asked (`gh`), and no answer
   counts as published.
