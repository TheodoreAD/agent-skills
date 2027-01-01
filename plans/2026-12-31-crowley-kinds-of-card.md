---
status: in-progress
created: 2026-12-31
---

# Crowley: each card says what it wants of the person

## Purpose

A shown thing said "nothing is asked" while the person was being asked to validate it. Built
2026-12-31. How it behaves is in `skills/plan-conveyor/references/decisions.md`, "On the page".

## Decided, in the person's words

- "we should have a clear delineation between "this blocks me, i need an answer" and "i did this on
  my own, should we keep it?". however, they are both decision points"
- "think about the emoji for the cards holistically and how they speak to me in terms of sorting the
  cards"
- Four kinds, Stopped, Start?, Keep it?, Read: "that seems fine, let's try it that way." Read lives
  in the Reading tab. "Keep it?" is called "Accept?" since 2027-01-01:
  `plans/2027-01-01-crowley-card-words-and-layout.md`.

## Where it stands

Built and tested; this plan is retired once the person has judged the signs on the page.

## Open

- The traffic light of Start? is a thin dark shape on the dark page. It is drawn larger in the list;
  whether it reads well enough is the person's to say. Answered 2027-01-01 on decision 21: too thin,
  more candidates wanted. The card is back with a green dot, a rocket and a key. The answer goes
  into `SIGNS["start"]` in `skills/plan-conveyor/scripts/desk_words.py`, the comment above it and
  `desk.css`'s `.row .sign` size, which is only there for the traffic light. [DECISION: 2027-01-01,
  decision 21, answered again: C, the key. Not in the code yet.]
- A question is Stopped only where its record has `--blocks`. Records written before say nothing, so
  they all stand under Start? until their sessions say what they hold up.
- A waiting asker alone does not make a question Stopped: every session is told to wait in the
  background and go on with other work.
- `tests/unit/test_desk.py` took over 8 minutes for 109 of its tests on a loaded machine, against a
  gate that runs it with one worker. Not looked into.
