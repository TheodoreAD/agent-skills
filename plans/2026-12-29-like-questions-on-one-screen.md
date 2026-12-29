---
status: landed
updated: 2026-12-29
---

# Like questions on one screen

## Context

On 2026-12-28 the user's inbox on Crowley held 31 entries, many of them the same question about
another thing ("close it?"). Each needed its own opening, press and next. The user on clicks: "the
more clicks it needs the more energy i need to expend".

A sketch of the screen stood on Crowley as `s-0e6256`, and the user answered "fine" on 2026-12-29:
build it. The sketch is not kept in this repo, because it lists the person's own matters.

## What was asked for

- A subject with several open questions of one kind gets one screen: a line for each, with number,
  short question, the reason of its advice, its options as buttons and Open for the whole question.
- The advised option is picked on each line. Pressing another changes that line, and it is drawn in
  a colour of its own.
- One button sends them all, with their number on it: "Send all 9". Beside it: "1 differs from the
  advice".
- Each answer goes out as an answer of its own, so records, receipts and waiting sessions need no
  change. One Undo for all of them belongs in the line at the top.
- **Never on this screen**: a question that is hard to undo, one without advice, one whose advice is
  not sure, one with a picture or a table to judge, one put off.

## As built

- **Of one kind**: the same subject, and at least three that qualify (`FEWEST_ALIKE` in
  `desk_screens.py`; `unlike` says why one does not). "One question each" and "No subject" are no
  subject. Also left off, beyond what was asked: a question whose option needs words, one that came
  back after an answer, and one in whose own field words are typed.
- **The list keeps every question** by its number. The screen is one more row, "6 like questions",
  before the first of them, so that it opens by itself. Once shown, it stays while two are left.
- **An answer given on a question's own screen** leads back to the screen with the lines, where the
  next question stands on it.
- **What was changed on a line** is kept in the browser, so it survives Open, a reload and Undo.

## Tried on copies of the real desks, 2026-12-29

Two subjects had enough questions, 10 and 9 open. The rule takes 6 of the first, so it gets a
screen. Of the second, the "close it?" questions that the sketch was drawn from, only 2 qualify: the
other 7 say `leaning`, which the page calls "Unsure", and "one whose advice is not sure" was to stay
single.

[DECISION: `leaning` advice goes on the screen too, the line saying "Unsure" with the advised option
still picked. The user, 2026-12-29: "yes, put the unsure ones on the joint screen too". This
replaces "one whose advice is not sure" above; the other reasons to stay single hold. `taste` has no
advised option, so it stays off.]

## Steps

- [x] The user's answer taken.
- [x] The rule for "of one kind", tried on copies.
- [x] The screen, with browser flows in `tests/browser/test_flows.py`.
- [x] Looked at on copies, in Playwright's Chromium at 1600, 1100 and 600 wide.
- [x] Tests on Linux (672), full gate on Windows (3579), pushed as `71f2cb1`, CI green.
- [x] Installed; the real page shows one joint screen of 6, nothing pressed; `s-0e6256` said done.

The browser tests' own project now seeds its questions as `taste`, so that only the flows about like
questions get a joint screen.

Unsure advice on the screen: pushed as `0ab3c00`, CI green on `a2dc168`, installed, and seen on the
real page on 2026-12-30 (screens of 9 and 10 lines, nothing pressed). The restart after an install
redraws the desks one by one, so a desk read in the first seconds still shows the old grouping.

How to try, test and install: `2026-12-29-crowley-what-is-open.md`, in the plans store.
