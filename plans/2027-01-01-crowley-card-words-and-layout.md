---
status: in-progress
created: 2027-01-01
---

# Crowley: a card says which version stays, and each piece stands by itself

## Purpose

The person pressed "Keep" on a before-and-after card and did not know whether that kept the old one,
got Like and No on both versions, and could not tell which piece a button belonged to.

## Decided, in the person's words

- "i wanted to keep the new designs, i'm not sure, i thinki pressed keep, but mayve i shouldve
  pressed change"
- "also, i get a like or no button for the old and for the new versions, i'm confused"
- "make sure to update all the cards that have it when you're done"
- "the way they are arranged makes it hard to work with, it's hard to understand which piece the
  options belong to, and the wrapping throws buttons around"
- An earlier wish: one word on a button if possible, with an emoji.

## Done

- The buttons of a shown thing are Accept and Rework, the kind is "Accept?", and the card and the
  Outbox say "The new one stays" or "Rework the new one".
- `crowley.py show --before "<name>"` names an old version with no buttons of its own; a lone
  `--part` gets none either, and a name ending in "before" counts, so open cards changed with no
  write to them.

## The layout

The person's complaint, as the head office sorted it from screenshots. All but 5 are done, checked
on copies of the real cards at 1100 and 1920 and by `pytest tests/browser`. 5 is done only as far as
the page can: pictures that options carry stand in their cards, but card 21 shows one picture of all
four signs, which only its asker can split, one picture for each option.

1. A piece (player or picture) is one boxed unit: name on top, then the piece, then its buttons.
2. Buttons never wrap; the name does.
3. "Sound file: <path>" goes out of the way, into Details or a tooltip.
4. Pieces are numbered visibly (card 707 asks for numbers).
5. Compared pictures are large, each under the same name as its choice (card 21).
6. Rounds: the answers in one row, the other actions in one fixed row.
7. No question repeated under the title, no bullet list repeating the choices (card 63).

Checked at 1100 and 1920 wide with many pieces, by a screenshot, and `pytest tests/browser`.

## Where it stands

Pushed (1828e15, ce991e4), installed, and the person's page serves it. The rules are in
`skills/plan-conveyor/references/decisions.md`, "On the page"; this plan is retired once the person
has judged the words and the layout and the two things below are done.

- The note of open card s-4e3323 (the game's desk) says "press Change". Its sender shows it again
  with "Rework" and `--before "Before"`.
- Card 21 shows one picture of all four signs. Its asker gives each option a picture of its own.
