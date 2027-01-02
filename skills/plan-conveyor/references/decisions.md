# The decision ledger

Read when a question is put to the user, when they have answered one, or before work that an earlier
decision may bind.

A plan is temporary and a decision is not. The ledger is one small Markdown file for each question
and its answers, `<number>.md`, with a permanent number that a person can say in chat. It sits
beside the plans: `docs/decisions/` in a repo that keeps its own plans, `_decisions/<repo>/` in the
store for one that does not. `scripts/decisions.py` reads and writes it. What belongs to no repo, or
to several, has the [head office](#the-head-office) in the store.

## Contents

- [Before work: what binds it](#before-work-what-binds-it)
- [What gets a record, and what does not](#what-gets-a-record-and-what-does-not)
- [Recording one](#recording-one)
- [A question, and its answer](#a-question-and-its-answer)
- [On the page](#on-the-page)
- [The head office](#the-head-office)
- [One decision replaces another](#one-decision-replaces-another)
- [Numbers](#numbers)
- [What is checked](#what-is-checked)
- [Bringing an old log in](#bringing-an-old-log-in)
- [Why it is shaped like this](#why-it-is-shaped-like-this)

## Before work: what binds it

```shell
python3 <path>/decisions.py find comment review feedback rating reader reply
```

Give it several plain names for the thing at once: it ranks by words, and it says which of yours
nobody used. It reads the records and the `[DECISION:]` tags of this repo's plans. A hit that was
replaced is followed by what replaced it. When nothing fits, search again by the things the work
touches, or read every title with `list --all`. `show <number>` prints a whole record, what replaced
it, what rests on it, and the commits that name it.

**Work that goes against a decision is a question for the user, not a judgement.** Quote the words
and the number, say what would change, and ask whether the change of direction is deliberate.

## What gets a record, and what does not

One test: **would somebody who does not know it do other work, or ask the user again?**

- **Yes**: what the user decided or ruled out. A question that holds work up. A default that work
  goes on by while the question stays open.
- **No**: a choice of your own that is cheap to undo (a `Rejected:` line in the commit, or a
  `[DECISION:]` tag in the plan). A report of finished work. A bug. A fact. An idea.

Several answers in one message are several records. A record for everything is a pile nobody reads.

## Recording one

A decision the user has just made is one command:

```shell
python3 <path>/decisions.py new "Recipes have ratings, never comments" \
  --words "no comments please, stars are enough" --effect "The contact form stays." \
  --other-words "review, feedback, reply, discussion, moderation, stars, score, reader"
```

- **The title states the outcome** and names the thing. "Comments" says nothing.
- **`--words` is what the user typed, verbatim**, typos too, and never anybody else's. Your reading
  of it goes in `--effect`. In a repo you publish the words are published with it: quote only what
  they would say in public, else give the effect alone with `--by user`.
- **`--other-words` is worth the ten seconds.** In a trial on real decisions it is what made the
  difference between finding and missing one, because the next person calls the thing something
  else.
- It prints the nearest records. If one of them is changed by this, link it (below).

Commit the record with the work it belongs to, and name it in the message: `Decision: 414` as a
trailer is enough. `show` finds those commits by itself, so nobody lists them.

**A plan names a decision in its text, "by decision 414", and that is the whole link.** `show 414`
then lists the plans that name it, and `list --plan <plan>` the decisions a plan names or that link
to it (`--blocks`, `--carried-out`, `--evidence`), also after the plan was retired.
`list --week
2026-W52` gives what was asked or answered in one week.

## A question, and its answer

```shell
python3 <path>/decisions.py new "Are baking times rounded?" --ask "Round them, or keep short ones exact?" \
  --choice "A: Round up | one rule" --choice "B: Keep them | no time lost" --row "Time lost: 3 percent | none" \
  --recommend "A: one rule for every recipe" --sure leaning --undo "some work: the cards are printed again" \
  --otherwise "they are rounded up" --blocks plans/2026-12-21-times.md
```

A third part of `--choice` is a short label, for an option whose name is long:
`"A: Round up every time | one rule | Round up"`. **`new` says at once what is not yet fit to be
shown** ("NOT YET FIT TO BE SHOWN"): too many words, a reason of two sentences, an option that does
not say what sets it apart, an unsure advice on something hard to undo. Mend it in the file; `check`
notes what is left. The limits stand in `desk_questions.py` alone.

**What has to be understood first** stands above the choice: in `--context`, each `### A line`
begins one thing to know, in one or two sentences and with at least one picture (`crowley.py keep`
prints the line for it). At most two of them. Where the options carry pictures, these parts follow
the choices instead, since the pictures to compare come first: what has no button goes here too.

`list` shows what waits for an answer. The answer goes on the same record:

- `answer 414 --option B --words "do B, but try eggs in half minutes" --changed`: `--changed` says
  that the words depart from the option. With none of the options near, leave `--option` out.
- `reply "414: yes. 390: on the front page. 392: not now."` reads a whole pasted message. It matches
  each answer to an option's letter or name, takes "yes" for the recommended one, and names what it
  did not understand instead of guessing. A dry run until `--apply`.
- Words in quotes after an option (`414: B: "but in green"`) go with it, and the words hold. A
  number inside quotes starts no answer.
- A correction is a second `answer`. The last one holds and the first stays readable.
- `set 414 --acting-on "A since 2026-12-22 by agent"` while work goes on by a default and the
  question is still open. `--put-off unchanged` when the answer was "not now": it is asked again
  once its words, its advice, what it holds up or an answer it rests on has changed. A day, or
  `--put-off "the photos are in"`, waits for that instead. `--asked-by <session>` where several ask.
  `--waiting-for` when it cannot be asked yet. `--withdrawn "<why>"` when nobody has to answer it.

## On the page

**Crowley** (`scripts/crowley.py`, named after the demon of the crossroads) puts the open questions
of every project on one page, for this computer only: an Inbox, an Outbox, what was put off and an
Archive. The person can take an answer back until a session has read it, so `take` it when you are
ready to act on it. Asking needs nothing but the record: once `crowley.py subjects` or `open` has
run in a project, every new question is on its page by itself.

**A project that has pages of its own for this keeps to them** until its `AGENTS.md` says otherwise:
two places to answer are worse than either.

**A form is of one of two kinds** (2027-01-01, decision 22: with some presses sending and some only
marking, the person could not tell what a press would do).

- **A press is the answer**: a question, a shown thing of one piece, words on something to read.
- **Presses only pick, and one button sends**: a shown thing of several pieces, a round, similar
  questions. That button is the only filled one, and above it stands what it will send, a line for
  each item, those that stay included. What can hardly be undone says so in its line.

After either, the line on top says what was sent, with Undo. Nothing is picked beforehand, but on
similar questions, whose lines say which answers are the person's own and which are the advice. The
two statecharts are `CHARTS` in `scripts/desk_logic.js`: a new press goes there first, and gets its
test in `tests/browser/test_charts.py` of the repo that holds this skill.

**How the page keeps a button with its thing** (2027-01-01, the person could not tell which piece a
button belonged to). Several pieces are each a numbered box: name, player or picture, its own
buttons in one row that never wraps. The choices of a round stand in one row, Later and More in the
next. **So a thing to be chosen between gets its picture in its own option**, not a side-by-side
picture of all of them above the choices: the page cannot take one picture apart, and shrinks it.

1. **One question asks one thing, and makes sense alone in ten seconds**, to somebody who has read
   nothing else: one or two sentences of context, two or three options, four where each is a real
   one, your advice. Is there a "how far" behind the "whether"? Ask the "whether" alone, and the
   rest only if the answer needs it. Several small ones are answered sooner than one that holds
   everything. `--short` has at most 15 words, each option says the one thing that sets it apart,
   and a look needs a picture: `crowley.py keep <file> --shows
   "<what it shows>"` keeps one
   outside git and prints the line for the record. `new` names what is missing. **A matter of taste
   is asked with a rough sketch, before anything is built.** A wrong turn then costs minutes, not
   hours.
2. **`crowley.py wait <number>… --who <your session>`, in the background, and go on with something
   else.** It ends with the answer. Without a number it waits for whatever no other session waits
   for. It refuses at once, with the reason, a question that cannot be shown on the page. Never go
   on by your own advice because nobody has answered.
3. **Read the words before you act.** They can take the chosen option back, and often hold more than
   one wish.
4. **`crowley.py take <number>`** writes the answer into the record, in your checkout. With words it
   wants `--understood "<what it means for the work>"`, `--changed` when they change the option, and
   one `--point "<wish>"` for each thing asked for beyond the choice. `--still-open` when it settles
   nothing, as More never does, nor Missing or Wrong without a word (`take` refuses without it),
   under the rule below. The record then gets their words, not your `--understood`, which would be
   read on the card as part of the question. Commit the record with your work.
5. **`crowley.py say <number> --doing "…"`**, later `--state done --show <picture>`. The person
   reads this and not the chat. A question back goes here too: `--ask "…" --choice "…"`.
6. **Every wish ends somewhere**: `say <number> --point 1 --went-to <plan or commit>`, or
   `--no "<why>"`.

**An answer that settles nothing changes the question or ends it, never only parks it.**
`take
<number> --still-open` refuses, and writes nothing, until one of these holds:

- **It is another question now.** First change what the card says (the advice, `will`, the words,
  options or context, or a picture of it), then give `--new "<one line: what is new>"`. It is asked
  again, with that line on top beside their last words; where the page reads another checkout, after
  the merge.
- **It waits for something.** First `decisions.py set <number> --waiting-for "<what>"`, or
  `--put-off` with a day or what has to happen.
- **Nobody has to answer it.** First `decisions.py set <number> --withdrawn "<why>"`.

A question they answered before is not shown without its line, however it comes back: set it with
`decisions.py set <number> --new "<one line>"`. **What is to be read** (research, a comparison, a
report) goes in the page's Reading part, as **a note**: an ordinary Markdown file with a
`## In short` section. That section is the short view (one sentence that answers, at most five
points, a picture or two), and the rest of the note opens below it. Write it where the knowledge
belongs, commit it, and Crowley lists it; no command is run.

```markdown
---
description: "What this note answers, in the words one would ask with."
created: 2026-12-31
---

# Three ovens compared

## In short

The stone oven bakes best and costs the most.

- It holds its heat through a whole morning.

## Figures

...
```

It is named `<place>/<file name>` ("bakery/three-ovens-compared"), and `aliases:` keeps old names.

**Where notes are read from.** Every project's own `docs/`. A list of places can name more, such as
a folder of notes that belongs to no project:

```sh
plans.py config set notes.places_file ~/.config/<name>/places.toml   # [[root]] path = "..."
plans.py config set notes.root_file <name>.toml                      # looked for in each root
```

A listed root is read only where that file of its own says `audience = "open"`; it may give the
place a `name` and `[notes] include` and `exclude` globs. A root under a projects root that is not
the person's own is never read this way. `crowley.py open` gives a new place its desk.

**A note is unread until the person presses "Mark as read"**, and again when its `## In short`
changes. Those there when a desk first looks count as read. The press writes `read: <day> <mark>`
into the note's frontmatter and commits that file alone, and a changed short view takes it out
again. Nothing is written into a file that git does not track or that somebody has changed, or into
a repo that anybody can read: the desk's own folder holds it then. Nothing you run marks it read.

Studies that were written before, as `docs/reading/<number>.md` files, are still listed and
answered; a note with `aliases: [reading-3]` takes the place of number 3 in the same project.

**Look at what you put there without starting it for them.** `crowley.py open --no-browser` prints
the address. A headless browser, or one that a program drives (Playwright, DevTools with automation
on), leaves no trace. In any other, such as the person's own Chrome, put `?look` before the `#`
(`…/<project>/?look#qr-2`).

**Links are read from the notes**, `[[name]]` and ordinary links to a `.md` file of the same place,
and shown from both ends. Older pieces link with `[[./3|title]]` under `## Links` and
`crowley.py link 3 5`.

**What the person sends on a note** reaches whoever runs `wait` on that project. Then
`take r-<name> --understood "…"` prints their words and the note's path; it writes nothing into the
note. Do the work, say the answer in the note or in a new one, and end it with
`say r-<name> --state done`. On an older piece, `take r-<number>` writes every send into its file.

`crowley.py readings <word>…` finds notes and pieces, so look there before you study the same thing
again. A note in a published repo is public: write it for that.

**Crowley says a short line of his own now and then**, to the person and never to a session: they
are in `scripts/desk_voice.py`, and `voice = false` under `[crowley]` in the config turns them off.

**Plans that ended in the last 14 days stand on one card in the Inbox**, landed, abandoned,
superseded or retired, until the person accepts it; it stays in the Archive. "Reopen" on a line is a
wish that a waiting session gets like an answer, as `p-<mark>`: `crowley.py take p-<mark>` in a
checkout of that repo restores the plan, or gives it the status it had before, and you commit it.

**After three hours without a word from them the Inbox begins with "Since you left"**: what they had
asked for and what came of it. It is as good as the records. Whoever takes a request from them adds
a line to `_unscoped/requests.jsonl` in the plans store:
`{"id": "…", "at": "<time>", "asked": "<their words>", "jobs": ["<session>"]}`, and a line with the
same id for each session that joins later. When it is done, a line says so, since a session may go
on with other work: `{"id": "…", "done": "<time>", "said": "<what came of it, a few words>"}`. A
line may also hold `short`, a title of a few words, `doing`, what is being done in words that they
understand, `waits`, what comes before it when only its turn has not come, and `trouble`, what is
wrong when it cannot go on. Nothing from a client's root goes in.

**The page is dark, and so is every picture on it**, because the user works in dark mode. `keep`,
`show` and `say --show` refuse a picture on a light ground, and one that is no plain PNG, since only
that can be looked into. A question whose picture in the repo is light is not shown. Draw it with
light lines and letters on a dark ground, such as `#121314`: `facecolor` for a chart, the dark
colour scheme for a page in a browser.

**Few subjects, because loading one is what costs the person most.** `--topic` names it. Topics that
belong together get one heading: `group: <title>` in the frontmatter of `docs/decisions/<topic>.md`,
which may also hold the subject's title, `order: <number>` for its place among the others, and what
is to be known about it once. Three or more subjects of a single question stand under "One question
each" by themselves.

**Similar questions of a subject are answered with one press.** Three or more also get one screen
together, a line each with the advised option picked, and a line whose advice is `leaning` says
"Unsure". A question is on it when it has an advised option (`taste` has none), is not hard to undo,
has no picture and no table, no option of it needs words, and it has not come back after an answer.
So keep what has to be weighed for the question that needs it: each answer still comes by itself, to
`wait` and `take` as ever.

**A round asks a few questions on one screen.** Give up to five the same `--round "<plain words>"`:
the words are the screen's title, and the person answers each there by an option, Later or More,
with words beside it or alone, and one Send takes what is answered. Nothing is picked beforehand,
and questions of different subjects may share a round. An option's picture stands there with its
button. **Each question has to be answerable from that screen**, so give it `--ask` that says what
it is and what has happened since, options whose second part says what a press sets going, and the
plan as `--evidence plans/<file>.md`. A sixth is refused, and so is one with `--blocks`: what holds
work up is asked by itself. One that comes back with `--new` stands alone too.

**Show what needs no answer, and ask what does.** A shown thing offers a text box and an end of two
buttons, or of Accept and Rework on each of several pieces with one Send, and nothing to choose
from. "Which one do you like?" or "tell me …" is a question with its choices
(`decisions.py new … --choice`), never a note on a shown thing.

`crowley.py show "<title>" --file <picture>` puts a finished thing there to look at when they like;
`--text <file.md>` a text to read, beside a picture or alone. **Say where it stands**, with exactly
one of these, and the card says it, with what silence and each button do:

- **`--in-use "in the game"`** — it is used already; Rework gets it changed.
- **`--not-in-use "the next release"`** — made, and this is what puts it to use, whether they answer
  or not.
- **`--to-read`** — there is nothing to put to use or to judge. It stands in Reading, not in the
  Inbox, and takes no `--part`.

**The Inbox holds only decisions, by kind.** A question is ⛔ Stopped where its record says what it
holds up (`--blocks`) and the session that asked has not ended, else 🚦 Start?: give `--blocks` only
for work in hand. A shown thing that is used or will be is 🆗 Accept?, with the buttons Accept and
Rework, which reach you as fine and wrong. Not "Keep" and "Change": beside a before and an after
each could mean either (2027-01-01, the person pressed Keep unsure of which). In a note, name the
buttons by these words or not at all.

**What waits for their yes before it is used is a question, not a shown thing**: `decisions.py new`
with its choices. A thing that was shown without a state says so on its card;
`crowley.py stands <id>` with one of the three sets it, and leaves read and unread as they were.
`--part "<name>"`, one for each `--file`, puts an Accept and a Rework under each, for several
different things that they may want to tell apart without being asked to. Nothing marked, the one
button reads "Accept both". Marked, it reads "Send": you get `wrong` where any is to be reworked and
`fine` otherwise, with a line each for `Accept:`, `Rework:` and `Not marked:`; words alone come as
words. **An old version that is only there to compare with is `--before "<name>"`** in place of its
`--part`: it keeps its name and gets neither. Where one `--part` is left, it gets neither too, so
one old and one new is the card's one decision. A name that is or ends in "before" counts as
`--before`. The person replies in words alone, or with a button, which carries what they typed;
`wait` says which. `crowley.py unshow <id>` takes a thing off the page again, for one that is now
asked as a question or no longer true. It refuses while words on it wait to be taken.

When the person has said something on it, `crowley.py take <id>`, with `--understood` wherever there
are words or marks, writes the thing and their words to `docs/reading/<number>.md`; commit that file
with your work. It leaves the Inbox, stays on the desk to be opened, and is cited as "reading 12".
In a published repo the file goes to the plans store instead (`_reading/<repo>/`, committed with
`plans.py commit`), and without a store it holds neither the text nor the person's words. Each
picture and sound in the file is named by its part, and the page shows the name over it, with what
they accepted or not. `say <id> --state done` ends it, and is refused until `take` has had their
words, for a piece (`r-<name>`) too. `crowley.py next "<a few words>"` says for a day what is being
prepared; the person sees it when nothing waits. `crowley.py open` opens the page. Its listener ends
by itself some hours after the last page and session. Under a client's root a project has a page and
a listener of its own, and is on no other page.

**A project's own drawing step** hands its pictures over in a JSON file, `open --extras <file>`: a
file or one for each view, `moving` beside the still, which plays by itself and has a Stop button,
and `small` for the list. A film named alone (a `.gif`) has the button too, and stops at its first
frame. A sound is named the same way, by its file (`.wav`, `.mp3`, `.ogg`, `.opus`, `.flac`,
`.m4a`), and gets a player with a Play button, and its file's full path on the page for a view that
cannot play; in a record too, `![A tune of forty seconds](docs/tune.wav)`. A page that is open says
there is something new when a question's pictures or sounds change and its words do not.

**The person may answer in the chat instead.** Then write it with
`decisions.py answer <number> --by user --option <X> --effect "<what it means>"`. The question
leaves the page; `take` and `say` are only for answers that came from there.

**In a repo that is published the person's words stay out of the record**: `take` leaves them out,
and your `--understood` is what everybody reads.

## The head office

The plans store has a desk of its own, "Head office", first in the list of all projects: for what
belongs to no repo or to several, and for reminders of what only the person can do. Every command
above works from inside the store or with `--path <store>`. The records are in
`_unscoped/decisions/`, with numbers of their own.

- **The store may have a remote, so a card holds no amounts, account or contract numbers, addresses
  or names of other people.** It says where the note with those is.
- **What a repo already asks is linked, not copied**: `--evidence "/<project>/#q12 (<what it is>)"`,
  with the project's name from the address of its page.
- **A reminder is a question with the choices "Done" and "Drop it"**, and "Not now" is always there.
  When they name a day with it, `crowley.py take <number> --until 2027-03-01` asks again on that
  day.
- **Commit a record with `plans.py commit <file> -m "<why>"`**, never with git: that scans for
  private names before anything is pushed.

## One decision replaces another

`--replaces 60` on the new one, or `--replaces "93 (only the soups)"` for a part of it. That is the
only place it is written. The old record then shows as replaced, by whom, and which part, because
that is worked out on reading. `--depends-on 102` says that one rests on another.

## Numbers

**Never pick a number by hand and never hand out blocks of them.** `new` claims the next one as a
git ref (`refs/decisions/`), which every worktree of the clone sees at once, committed or not.

The page reads the main checkout's records, then the other worktrees', and then the default branch's
for a claimed number that no checkout holds: a question pushed from a worktree that is gone stays
while the main checkout is behind, and the command says so. Pictures that are files of the repo are
not read that way, so such a question is listed as not shown until the main checkout has them. A
record that was never pushed or merged goes with its worktree.

Two clones that have not met can still take the same one. The file is named by the number alone, so
git then reports a conflict. Keep theirs in place, save yours elsewhere, and run
`renumber 417 --file <yours>`: it gets the next free number, and the places that cite the old one
are listed for you to look at.

## What is checked

`check` reports a link to a record that is not there, a decision that rests on a replaced one, a
circle, a page or plan that is gone, an answer that is no option, and words that are not the user's.
`check --citations` also reads the repo's files for "decision 60" and names each place that cites a
number nobody has, or a decision that was replaced without saying so.

## Bringing an old log in

`import <file>` takes records in the `--json` form. It is a dry run until `--apply`, keeps every
number as it is, leaves the records that exist alone and numbers only those that have none. How an
old log becomes that JSON is the project's own script, since every log is different. Rules for one:

- Keep the whole old text in `effect`, so nothing is lost by a wrong cut.
- A replacement found in a sentence is a link with a part, never a whole one: a person says that.
- What cannot be told (who, when, whether it was answered) is listed, not filled in.
- Ask the user before the old files change.

## Why it is shaped like this

Measured 2026-12-25 on a game project with about 420 decisions, in a log of 115 KB, thirty YAML
files and the tags of its plans.

- **One file for each decision, named by its number.** Two branches that both add to one log file
  conflict every time. With a slug in the name, git merges two files with one number without a word.
- **Numbers, not hashes or dates**, because the user answers "414: yes". A double number happened
  three times in 416. A number that leads nowhere was the larger fault: 65 of 264 cited ones,
  because an answered question was deleted with its text. So the question stays with its answer.
- **Finding.** 48 work requests were written in other words than the decision they touch, 28 of them
  held back until the end. On those 28 a small model named the right decision 10 and 13 times (two
  runs) with the old files, 16 and 18 times with `find`, for 60 percent of the tokens. Plain search
  over the new files did as well (19) and read twice as much. Changes to the ranking moved nothing.
  With titles that state the outcome, the other words and a fuller list of hits, an earlier round of
  20 rose from 7 to 13.
- **One end of a link is written.** Of 30 decisions said to replace an older one, 13 were not marked
  at the old place.
