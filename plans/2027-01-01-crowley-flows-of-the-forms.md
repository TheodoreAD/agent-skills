---
status: landed
updated: 2027-01-01
created: 2027-01-01
---

# Crowley: what each press does, and one clear way to end a form

## Purpose

The user, 2027-01-01: "if a form has multiple options, and i make choices on each, then the way i
make a decision at the end of the form should be clear about what's happening. i'm not sure about
the flow today. reason about the ux holistically, define flows, as if you were building a regular
front end app. find out how the pros do it and if there are deterministic ways of
defining/structuring the flows". They want what experts have solved, not our own invention, and they
suffer from migraines.

Nothing of the redesign is built before they answer. Colours, contrast and fonts belong to another
session.

## Today, form by form

Read from `skills/plan-conveyor/scripts/desk.js` and `desk_page.py`, and pressed through on a trial
project on 2027-01-01. "Sends" means that a session can read it from that moment.

| form                                    | sends at once                                                                     | only marks or keeps                                                                 | its end                                                  |
| --------------------------------------- | --------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------- | -------------------------------------------------------- |
| **Question**, with or without pictures  | Choose, Missing, Wrong, More, Later, each with the typed words; Send, words alone | typing (a draft); Choose where the option needs words, or is hard to undo ("Sure?") | up to eight buttons that all send                        |
| **Shown thing**: Accept, Rework, pieces | Accept; Send; Rework if a word or a mark is there                                 | Like and No (a draft); typing; Rework if nothing is there: it waits for words       | three buttons beside each other, two or one meaning each |
| **Similar questions**                   | Send all                                                                          | another answer on a line (kept in the browser)                                      | one button; the advice is picked beforehand              |
| **Round**                               | Send                                                                              | every answer, Later and More (kept in the browser); words (a draft)                 | one button; nothing is picked                            |
| **Reading**                             | More, Link, Send; Mark as read takes effect at once                               | typing (a draft)                                                                    | no end: it stays open                                    |

- **Undo** is the same for all: it takes back the last press, or all answers of one Send, until a
  session has read them. It is gone after a reload, and the page reloads itself after an update.
- **After a press** the next item opens, and the line on top names the question, never the answer:
  "Outbox: New signs for the door".

## Where nobody can tell what will happen

1. **The same look does two things.** Later sends on a question and only marks in a round. Like and
   No look like Accept and Rework on the same card, and do not send.
2. **The shown thing has three ends.** Send, Accept and Rework stand in one row. No on Sign A and
   then Accept arrives as "The new one stays" with "No: Sign A", which says two things.
3. **Rework sends or does not send**, by whether something was marked before.
4. **Nothing says what was sent.** This is what made them write "i thinki pressed keep".
5. **Similar questions are sent unseen.** Four answers go out with one press, the "Unsure" ones too,
   and nothing tells which the person chose. They asked for the picks themselves, to save presses
   (`plans/2026-12-29-like-questions-on-one-screen.md`), so the picks stay.
6. **A round skips "Sure?".** What can hardly be undone is asked twice on its own screen and goes
   out with the rest from a round.
7. **"Send 3" counts Later and More as answers.**

The two worst are the shown thing with several pieces (1 to 4) and the round (1, 4, 6, 7).

## How it is done well

- **One way of saving in one form.** "Never mix save patterns in a single form", and "There should
  only be one save button on a page" ([Primer, GitHub](https://primer.style/ui-patterns/saving)).
  Nielsen Norman says the same of switches among fields that need Submit: people "can't be sure
  whether their toggle choice will take immediate effect"
  ([toggle switches](https://www.nngroup.com/articles/toggle-switch-guidelines/)).
- **One main button.** More than one "makes it harder for users to know what to do next"
  ([GOV.UK, button](https://design-system.service.gov.uk/components/button/)). Apple: too many
  prominent buttons increase "cognitive load"
  ([buttons](https://developer.apple.com/design/human-interface-guidelines/buttons)).
- **Say it back before it goes.** GOV.UK's
  [check answers](https://design-system.service.gov.uk/patterns/check-answers/) makes clear that
  nothing is complete until it is confirmed. W3C's
  [guidance for cognitive accessibility](https://www.w3.org/WAI/WCAG2/supplemental/patterns/o4p05-form-undo/)
  asks for a summary and an easy way back, since a mistake being "theoretically reversible is not
  enough".
- **Pick nothing for them.** A picked answer makes people "not realise they've missed a question" or
  "submit the wrong answer"
  ([GOV.UK, radios](https://design-system.service.gov.uk/components/radios/)).
- **Ask twice only for what is grave**, and say what will happen, never only "sure?"
  ([Nielsen Norman](https://www.nngroup.com/articles/confirmation-dialog/)).

Not read: Material's page on switches came without its text. All sources are in the research
library.

## The rules

1. **A form is of one kind.** Either one press is the answer, or presses only pick and one button
   sends. A question, and a shown thing of one piece, are the first kind. Several pieces or several
   questions are the second. Reading is no form: each of its presses stands alone.
2. **The second kind has one button that sends**, at the end, the only filled one on the screen.
3. **Above it stands what it will send**, a line for each item, also those that stay.
4. **The line on top says what was sent**, with Undo, on every form.
5. **Nothing is picked beforehand**, but for similar questions. There the lines say which answers
   are the person's own and which are the advice.
6. **What is hard to undo says so where it is sent**: on its button ("Sure?") in the first kind, in
   its line above Send in the second.
7. **No answer is not an answer**: a line that was left alone says what then happens.
8. **Escape takes a half-done press back**, and nothing typed is lost.

**What it costs in presses**: nothing for a question, a round or a shown thing of one piece. On a
card with several pieces, accepting all is still one press, because the button then reads "Accept
both". Rework of one piece is mark, then Send: one press more than Rework with words typed today,
and the same as Rework without.

**Against an earlier direction**: decision 16 was asked with "Each press will send at once". Rounds
and similar questions have left that already; this makes it a rule for which forms do.

## The charts

Two charts hold for all forms. A row is a state, and each press leads to another. **Bold** sends.

**One press** (question; shown thing of one piece):

| state           | press, and where it leads                                                                                |
| --------------- | -------------------------------------------------------------------------------------------------------- |
| **open**        | **option → sent**; option hard to undo → asks again; option that needs words → needs words; type → typed |
| **typed**       | **option → sent**, with the words; **Send → sent**, words alone; hard option → asks again; clear → open  |
| **asks again**  | **the same option → sent**; Escape → open                                                                |
| **needs words** | **type and Send → sent**; Escape → open                                                                  |
| **sent**        | Undo → open, with the words; a session reads it → read                                                   |
| **read**        | no way back: more is said in the Outbox                                                                  |

**Pick, then Send** (shown thing of several pieces; round; similar questions):

| state              | press, and where it leads                                                                              |
| ------------------ | ------------------------------------------------------------------------------------------------------ |
| **nothing picked** | pick or type → picked; on a shown thing **Accept both → sent**; similar questions begin in `picked`    |
| **picked**         | pick → picked; the last pick taken back → nothing picked; **Send → sent**; words missing → needs words |
| **needs words**    | type → picked; Escape → picked                                                                         |
| **sent**           | Undo → picked, all as it was; a session reads it → read                                                |
| **read**           | no way back: more is said in the Outbox                                                                |

**Reading** has one state for each piece, unread or read, turned by Mark as read. Its words go the
way of `typed → sent`, and the piece stays open.

## What a chart gives, and whether a library is worth it

Statecharts are the deterministic way: every state, every press in it and where it leads, written
down once ([what a statechart is](https://statecharts.dev/what-is-a-statechart.html), the W3C
standard [SCXML](https://www.w3.org/TR/scxml/)). XState runs them in a page, and its `xstate/graph`
walks every path to make tests ([the docs](https://stately.ai/docs/graph), its code in
`packages/core/src/graph`).

**A table in our own code is enough.** The charts are 11 states and 25 presses, flat, with no timers
and no nesting, which is what a library is for. XState 5.33.5 is 2.2 MB unpacked and would be the
page's only dependency; a skill is installed by copying files. Tried: the two charts as plain data
and a walk over them, 40 lines without a library, found every state reachable, no press that leads
nowhere, and no Send without an Undo.

- **Tested from the table**: those three rules in the gate; in `tests/browser`, one test for each
  press, so 25, in place of hand-picked ones.
- **Drawn from the table**: which buttons show in a state, and whether a press sends, which is what
  gives the button its look. The tables above, for the docs.
- **Written by hand**: the words, and the summary above Send.

## Next, once decision 22 is answered

[DECISION: 2027-01-01, decision 22, answered A: one Send, which lists the answers first. Nothing of
it is built yet.]

1. The table in `desk_logic.js`, with the three rules as a unit test.
2. The line on top says what was sent, on every form.
3. Shown things with several pieces: Accept and Rework on each piece, one Send.
4. Round and similar questions: the lines above Send, and the line for what is hard to undo.
5. A browser test for each press of the table; `skills/plan-conveyor/references/decisions.md`, "On
   the page", says the two kinds.
6. Close-out: this plan is retired into that page.

Undo after a reload is a wish of its own: it needs the last press kept in the browser.

## Done

- Escape takes back a Rework that waits for words, and "Sure?". Before, words typed after Escape
  still went out as Rework.
- What has to be understood before a choice is read down again, with its pictures at full width. The
  row of Like and No had put heading, words and picture beside each other.

## Migrated to

- `skills/plan-conveyor/references/decisions.md`, "On the page": the two kinds of form and their
  rules.
- `skills/plan-conveyor/references/design-rationale.md`, "How a form on Crowley ends": the person's
  words, the sources, what was rejected and why no statechart library.
- `skills/plan-conveyor/scripts/desk_logic.js`, `CHARTS`: the two charts themselves.
- `tests/browser/test_charts.py`: a test for each press.
- `plans/2027-01-01-crowley-undo-after-a-reload.md`: the one wish left over.

Not carried over: the table of how each form behaved before, and the seven faults in it. They are
gone with the change.
