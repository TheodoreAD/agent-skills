---
status: landed
updated: 2026-12-28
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

Given with the task: the person never waits for the agents, and the agents seldom for the person; a
desk shows its own project only; a change in a tool belongs to the tool's repo. That one session a
project puts the questions is tried, and is no rule.

**What limits the person is loading a subject into their mind, not answering.** So the unit is the
subject: they pick one, get all of it at once, and can put any of it off for nothing. Questions
gather while nobody looks.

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

### The page: build it, or take one that exists

Read in their source on 2026-12-25 (clones in the research library). Nothing was run: starting a
stranger's server was refused by the harness, and Plannotator's start also writes itself into every
agent's configuration.

| **Tool**                 | **Licence**             | **Needs**                    | **Sends out**                                                            | **Pictures as options**   | **Putting off**         | **Answers back**                       | **Windows**                                                      |
| ------------------------ | ----------------------- | ---------------------------- | ------------------------------------------------------------------------ | ------------------------- | ----------------------- | -------------------------------------- | ---------------------------------------------------------------- |
| **Plannotator Inbox**    | MIT or Apache 2.0       | One program file, no runtime | A daily ping, usage totals and an update check, each can be switched off | Yes, one in each choice   | Until a time            | JSON, by command (`inbox call`) or MCP | Yes, a build of its own                                          |
| **shariqh/agent-inbox**  | MIT                     | An Electron app              | Nothing of its own                                                       | Not seen                  | Yes                     | Over MCP                               | No download offered                                              |
| **ilias-t/agent-inbox**  | FSL 1.1, MIT only later | A Cloudflare account         | Every question, to Cloudflare                                            | Not looked at             | Yes, hidden from agents | `wait`                                 | In a browser                                                     |
| **whitel1ght/decisions** | MIT                     | Rust, a terminal             | Nothing, unless Telegram is set up                                       | No                        | To the end of the pile  | Markdown files, MCP                    | Not supported                                                    |
| **hanafusay's board**    | MIT                     | Python alone                 | Nothing                                                                  | On the card, not a choice | No                      | A file                                 | Untested by its author; uses a Unix signal at start. In Japanese |

**Three more, read the same day.** Each has one place where agents ask and go on working, and none
is fit to carry the page:

- **Readyroom** (`therebelrobot/readyroom`; "Unlicense" in its package file, no licence file; 22
  commits in two days of October, nothing since). One local page for every agent, grouped by who
  asked; `ask_human` returns at once and `wait_for_answer` fetches. Sends nothing out unless it is
  put on Cloudflare. **A question runs out after a day at most**, and then the agent's own default
  holds: that is the opposite of putting off. Options are plain text, pictures belong to the
  question.
- **ukagai** (`Asugawara/ukagai`, MIT, one author, a release every one to two weeks). The nearest to
  our page: every session in one list, reasons, a diagram, two drafts side by side, an answer that
  reaches an idle session as a message. No address outside the computer in its code. **Not for
  Windows.** It writes hooks into the agents' settings, holds back each first question until the
  agent has explained it, and takes only questions of the agent's own dialog. Typing in that
  session's terminal cancels its open question, so nothing lasts for days. No subjects.
- **Agentdesk** (`Inndy/agentdesk`, MIT, five commits on one afternoon, no release). One program,
  also for Windows, with SQLite, "Defer", and a lease so that one session takes an answer. A service
  for each project, not one place for all; no pictures.

**Worth taking from them**, whichever page it becomes:

- An answer is marked as the person's, and a default that was applied as a default (Readyroom).
- "None of these" with its reason: an option is missing, the premise is wrong, more evidence, later
  (ukagai).
- The asking session ends its turn, and the answer wakes it as a message (ukagai).
- A comment on a place in a picture, sent with a marked copy (Readyroom and ukagai).
- An answer can be taken back for five minutes (Readyroom).
- The advice is shown and never selected beforehand (Agentdesk). **Only Plannotator can carry the
  page.** It also has what we would still have to build: a recommendation with its reason, "Holds
  up", "Stakes", "Decided" lines, a ranked list, text size, drafts, messages the person starts.

**What it lacks for us**, from its source: a subject with a way back in, putting off until the
question changes, "if you say nothing" as a field, a receipt point by point, and a client's project
kept out of sight (a second data folder may do that). Its risks: it is before 1.0 and had three
release candidates on one day; its store is large and its own; a change of theirs can break an
adapter.

**Decided 2026-12-25: we build our own**, since it has to fit one person, and take from the others
what is useful. No trial of Plannotator.

## Recommended direction

### The parts

- `skills/plan-conveyor/scripts/desk.py`: the command line. Beside it the listener, the page, one
  style file and the scripts. Standard library only, Python 3.11.
- The desk reads and writes records through `decisions.py`. It has no question format of its own.
- What it keeps itself, under `~/.local/state/plan-conveyor/desk/<repo>/`: answers clicked and not
  yet sent, the inbox of what was sent, how far the agent has read, and "read, doing, done". None of
  it is needed once an answer is in the ledger.

### The accepted design

This holds where a later section says otherwise.

- **Files in git stay the store of what was decided.** Tried against databases and trackers: 451
  records are read in 0.5 s, 4,500 in 2 s. One fault was found: an answer merges without a conflict
  with a question that was reworded on another branch. So an answer carries a mark of the text it
  was given to, and `check` reports one whose question reads differently now.
- **One core, several fronts.** `screens.json` holds each question ready to draw and `desk.py give`
  takes an answer, so a page or a sidebar only draws and has no rules of its own.
- **Each session waits for its own questions**: `desk.py wait <number>`, in the background, ends
  with the answer. `desk.py take <number>` writes it into the record in that session's checkout. Any
  session of the project may take one whose asker is gone. This replaces `ask` for one driver.
- **An answer is in one place at any time**: in the state folder until its record is written and
  reads back equal, then in the record. A stop at any moment loses nothing and writes nothing twice.
- **Writing is the main way to answer**, a click the second. Long words keep their paragraphs.
- **What a person asks for beyond the choice is a list of wishes in the record**, each open until it
  names a plan, a commit or a no with its reason. `check` names those that go nowhere.
- **Silence is never an answer.** What is asked is waited for while the agents do something else;
  what is cheap to undo they decide themselves and list. So `dear-from` is not built.
- **A thing to look at with nothing asked** is a kind of its own (`desk.py show`): "fine", or
  "something is wrong" with words. It holds nothing up.
- **One listener and one start page for a person's own projects.** A client's project has a listener
  of its own and is not listed.
- **Pictures of a question stay out of git.** 5,000 decisions with every picture would be about 600
  MB in each clone for good, against 15 MB of words. They lie in one folder outside every repo,
  named by content; the record holds what the picture shows, its name and how to make it again. Two
  weeks after the answer those of what was not chosen can go. If the folder is lost, decided
  questions lose only their pictures, and an open one cannot be shown until they are made again.

### Subjects

- **The first screen lists the subjects**: how many questions each holds, what they hold up, and
  about how long they take. The person picks. What holds work up is marked and stands first; nothing
  is chosen for them.
- **The record's `topic` is the subject.** It exists already: 79 of 106 open questions tried have
  one, in 22 subjects of one to five questions. A question without one stands under "No subject",
  and `check` names it.
- **What one needs to know is said once**, in an optional page `docs/decisions/<topic>.md`: a title
  and a few sentences. The ledger reads only files named by a number, so nothing there changes.
  Without the page the subject's name has to do.
- **The order inside builds up**: a question comes after those it `depends-on`, then what holds work
  up, then by number. No new field.
- **The heaps become marks**: stands still, for the eye, probably yes.
- **The time is worked out** from the words and pictures in sight and says "about". The page
  measures how long an answer really took, and the estimate is corrected from that.

### Putting off

- **One key, for a question or a whole subject.** No reason and no date.
- **It comes back when it has changed**: `put-off: unchanged <fingerprint>`, over the short
  question, the labels and what sets the options apart, the advice, what it holds up, and the state
  of what it depends on. Other fields may be mended without waking it. It stands in the record, so a
  lost state folder loses nothing.
- **A subject put off comes back with its new questions only**, and says so.
- **The person can open what is put off at any time.** Agents go on by `otherwise`.
- A day, or an event in words, stays possible for an agent.

### It fills while nobody looks

- **Asking needs no server.** `decisions.py new` writes the record, and that is all: the desk reads
  the ledger when it is opened, and again while it is open.
- **`desk.py open` starts the listener on demand** and opens the page. The listener lives while a
  page asks it for news and ends some hours after the last one. No session has to wait, and nothing
  runs when nobody looks.
- **The way in is something to click**: a shortcut file, and a button in a sidebar. A bookmark
  cannot be it, since a page cannot start its own server. A tab that wakes after the listener ended
  keeps what was typed and says how to go on.
- Rejected: a listener that starts with the computer (a server left running); a page opened as a
  file (it can save nothing).

#### What the click costs

| **Way**                        | **To install**                                                          | **To trust**                                                               | **Breaks when**                                   |
| ------------------------------ | ----------------------------------------------------------------------- | -------------------------------------------------------------------------- | ------------------------------------------------- |
| **A shortcut file** (proposed) | One file a project: `.lnk` on Windows, `.desktop` on Linux. No registry | Nothing new: only the person can click it. It runs `desk.py open` and ends | The repo, the skill or Python moves               |
| **A protocol handler**         | Registry keys on Windows, a `.desktop` file and `xdg-mime` on Linux     | Any website may call it, and the browser asks each time or is told not to  | The same, and when another program takes the name |
| **A start with the computer**  | A task or a service                                                     | A server that always runs                                                  | It crashes, and nobody sees it                    |

So `desk.py shortcut` writes one file, only when asked, and prints where. It can be pinned to the
taskbar or the start menu. It opens without a console window. Where a start page comes, one shortcut
to that replaces the others. A bookmark still works while the desk is awake.

### Questions from several sessions

- **`asked-by`** is a new optional field of a record: the session that asked.
- **A question asked in a worktree is on the desk before it is merged.** Every number taken is a git
  ref that all worktrees see, so the desk looks in the other worktrees only for numbers the main
  checkout lacks (about 0.2 s with twelve worktrees). Where both have it, the main checkout's holds.
- **Each session writes only in its own checkout.** The answer waits in the state folder. The
  driver's `ask` writes the records its checkout holds, and names the others with who asked; that
  session takes its answer with `desk.py take <number>`. So the words reach the worker unchanged,
  not retold.

### A door out of every question

"Let me think about this subject" stands on every question and every subject: free text, as long as
they like. It is kept as a wish with the subject and the question it came from, and never counts as
an answer. The driver answers with what it understood, point by point, and puts it into a plan.

### What the two studies add

- **A question makes sense alone, in ten seconds.** Visits are short, and nothing says that a
  subject has to be finished.
- **A subject opens with a way back in**: what it is about, what the person last said on it, what
  has happened since. The last two are worked out from its records: the newest answer, and the
  `carried-out` and new questions after it.
- **Silence is "later" and never a yes.**
- **"Wrong question" and a question back** are answers of their own. Neither settles the record.
- **"Decided for you"** is a list of records answered `by agent`, each with one click to reverse.
  The click makes a further answer by the person.
- **The first page says** what runs, what is finished and what is safe to close. `sessions.py tree`
  knows that, and the desk only shows it.

### It must not rot

- An agent withdraws what its work has overtaken: `decisions.py set <number> --withdrawn "<why>"`.
- `check` names a subject with more than seven open questions, a question older than two weeks, and
  one that holds up a plan which is gone or has landed.
- **A full subject is a warning and never a refusal**: a refused question would go to the chat,
  which is where they got lost before.
- The page never shows how long the person has let something wait.

### What goes where in a record

- **An option**: an answer. **Own words**: an answer once the agent has read them, exact where rule
  3 allows it.
- **A correction after sending**: a further answer on the same record.
- **An answer taken back**: that answer is removed, if nothing was recorded after it; otherwise the
  agent is told.
- **Not now**: `put-off`, as above. **Show me more**: nothing is written; the agent is told.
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
  picture in sight, and what happens without an answer. Its mark is "for the eye", and its answer is
  own words, so rule 2 holds. No options and no picture stays refused: that is a question for the
  chat, or one not thought through.
- **Everything to look at is on the page**: no image viewer, no loose files. A result shown with
  "done" is there too.

### Finding every desk

Each desk's state folder holds a `desk.json`: the repo, the title and the port. The folders together
are the register, so no two desks write one file. A repo under a client's root is marked so and
never listed beside others: its name alone would tell.

It holds no counts, since they would be old the moment a question is asked.
`desk.py subjects --json` works them out: a sidebar or a start page calls that, and
`desk.py open --subject <topic>` for a click.

### The commands

- `desk.py open`: the page, with the listener started if none runs.
- `desk.py subjects`: what waits, by subject; `--json` for other programs.
- `desk.py ask`: for the driver. Waits until something was sent, writes down what rule 2 lets it,
  prints everything, and so wakes the agent. The next `ask` goes on. The driver commits the records.
- `desk.py take <number>`: a session's own answer, written into its own checkout.
- `desk.py check`: why an open question is not shown, and what is old.
- `desk.py say <number>`: understood, doing, done, or a question back.
- `desk.py shortcut`: the file to click.
- `desk.py answers`, `stop`.

### What a project adds

One JSON file, `desk.py ask --extras <file>`: by record number, picture files with captions and alt
texts, which of them stand beside an option, "now" beside "new", tables, and links. Also a title and
colours. The desk copies the files it names and refuses any outside the project. With no such file
the desk works with words alone, and pictures already in a record's rows show.

### The listener

As built and tried: `127.0.0.1` only, `Host` and `Origin` checked, nothing served outside the built
folder, ends by itself. New: one listener and one port for each project, chosen once and kept, so
that no project's page can reach another's questions and a browser keeps its drafts apart. It draws
the page from the ledger whenever that has changed, and it writes in the state folder only.

### The pointer in `sessions.py`

- `ask --decision <number> --title … [--blocks …]` keeps only the title, what it holds up, the
  session and the path of the record. The sidebar shows it as today.
- It counts as open until the record holds an answer, is put off or is withdrawn. Every run of
  `sessions.py` looks and closes it, so `finish` still refuses while one is open and nobody has to
  `settle` it.
- `settle` on a pointer refuses and names the ledger's command. `--filed` is the ledger's `put-off`,
  `--moot` its `withdrawn`.
- Without a ledger all three work as before.

Agreed with the session that changes `close` and `finish` first: both, and its new `still_needed`,
read questions through `open_questions()` only, and that function closes a pointer by looking at the
record. So a question put off no longer keeps a session open. The shorter limit is for the tab's
title alone and is checked in `start` and `handover`: older, longer titles are still found, reopened
and closed, with a test for it.

## Open questions

- The sidebar shows a pointer as open until the next run of `sessions.py`. If that is noticed, its
  mod can read the record's path itself: a change for that repo.
- Whether plan-conveyor's description should name deciding: to be measured against its neighbours
  before it changes.
- The name, the colours and the look are the person's choice. Until then: "Desk", and the first
  pages' style.

### Later: numbers claimed between computers

(closed here: DEFERRED: claims pushed to the remote, so that two computers cannot take one number.
Reopen it when a second computer asks questions in the same repo.] Until then git shows the
conflict, since the file is named by the number, and `renumber` settles it. The test that shows why
today's claims would not do is under "Progress". How to build it:

- `new` makes the claim with random contents and pushes that one ref. Refused means the number is
  taken: it fetches the claims and takes the next.
- With no network, no remote or no right to push, the number holds on this computer only, and `new`
  says so.
- Off until a repo turns it on, because it makes `new` push.

## Order of work

1. Done: `check` by subjects, `asked-by`, putting off until the question changes; `subjects` and its
   files; `sessions.py ask --decision`.
2. Done: the core, `give`, `wait`, `take`, `say`, `show`, `screens.json`, and the store for
   pictures.
3. Done: the page and its listener, taken over from the game project's and compared with it on a
   copy: six question screens equal to the pixel, but for the subject in the top line and the bar.
   The start page. The guide for agents, `references/decisions.md`, "On the page".
4. First use in a project without pages of its own. Then the game project changes over: a step there
   writes the desk's file, and its own pages go. Until then its page is the one place to answer.
5. README, and the description measured against its neighbours.
6. Close-out: what lasts moves to `references/`, and this plan retires.

A window inside the terminal app was tried and dropped: it could do everything and is better at
nothing. The page stays in the browser, opened from there with a key.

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
- 2026-12-25: the person said what limits them, and the desk turned round: subjects first, putting
  off for free, filling without a session. The new sections are "Subjects" to "It must not rot".
  Nothing of `check` as built has to go; its order by heap becomes the order inside a subject.

- 2026-12-25: five existing tools compared before building a page. Plannotator could carry it, so
  the page waits for a trial and the person's yes to installing it.
- 2026-12-25: step 1 of the order of work is built: `check` by subjects, `asked-by`, putting off
  until the question changes. Beside it, for links between plans and decisions:
  `decisions.py list --plan`, `list --week`, and the plans that name a decision in `show`.
- 2026-12-25: tested in two throw-away clones with a bare remote: **a pushed claim protects nothing
  today.** Every claim holds the same empty blob, so git answers the second clone "up to date" with
  exit 0, also with `--force-with-lease=<ref>:`. With contents of its own for each claim the second
  push is refused (exit 1), with and without the lease. So a claim has to hold something random, and
  nothing that names a computer or a person, since a pushed ref is public in a public repo. A plain
  clone or fetch does not bring the claims; `git fetch origin 'refs/decisions/*:refs/decisions/*'`
  does.
- 2026-12-25: step 5 is built ahead of the page: `sessions.py ask --decision`, and tab titles of 24
  characters. Not seen in the running sidebar yet.
- 2026-12-25: step 2 is built: `desk.py subjects` with `desk.json` and `waiting.json`, also over
  other worktrees. About a second on 425 records. A desk's folder is named by its place on disk,
  since two clones of one project hold a ledger each. No desk exists until `subjects` has run once
  in a repo.

- 2026-12-25: the core is built, with tests for an answer while nobody waits, two sessions at once,
  a stop between writing and marking, and a question reworded meanwhile. On 451 records: bringing
  the desk up to date 0.9 s, `give` 0.3 s, `take` 1.8 s. Not tried on Linux.

## Next

Step 4. Not tried yet: Linux, a browser other than Chromium, and sessions that wait in earnest.

`plans.py` cannot say whether a repo is published: it classifies whole roots, and one root holds
public and private repos. So a repo with no remote is not published, for any other the host is asked
(`gh`), and no answer counts as published.

## Migrated to

- Built in: af897a4, 3c4999c, 63b6f2d (Crowley and decisions.py).
- Still open: plans/2026-12-28-loose-ends-from-retired-plans.md, under crowley.
- Not migrated: the reasoning and rejected alternatives above, read back with `plans.py archive`.
