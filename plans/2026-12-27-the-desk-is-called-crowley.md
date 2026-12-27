---
status: idea
updated: 2026-12-27
---

# The desk is called Crowley

## Context

The page where a person answers what their sessions ask (`skills/plan-conveyor/scripts/desk.py`)
gets a name and a little character. The user, 2026-12-27:

- "crowley is playful and affectionate in a way, and not evil. [...] this isn't a major project
  really, just a name for it", then "yes, let's go with crowley". Meant is the demon of the
  crossroads, not the occultist.
- "make the tool borrow some of crowley's character [...] witty and al ittle lazy (on the surface,
  very capable otherwise), but fond of the user."
- "crowley can be a standalone creature of my eternal night, fits my dark theme (: we should be
  fluid about how our tools evolve."

The name was checked on 2026-12-27: free on PyPI, crates.io and Homebrew, and nothing well known has
it.

## What is built first, where he lives today

1. **The name** on the pages, in the skill's text and in what is printed for a person, with one half
   sentence on where it comes from.
2. **The command** `crowley.py`. `desk.py` keeps working, since running sessions wait on it, and
   says the new name on stderr only. State folder, port and addresses stay.
3. **The character**, by the rules below, in one file of lines that is easy to add to.

[DECISION: he speaks in five places: the greeting, the empty page, after an answer is sent, after
"not now", and after a long absence. One short sentence, never the same twice in a row.]

[DECISION: he never speaks in a question, its options, its advice, its costs, an error, or anything
that an agent reads or parses. What the commands print for a waiting session does not change.]

[DECISION: dry, unhurried, pretends it is a bother and has long since done the work. Fond of the
user, shown sideways. Never mocking, no guilt about what is open, no pressure, no pet names, no
counting of days. Where something on the page is hard or sad, he is quiet.]

[DECISION: his own words only. No line, catchphrase, manner or picture from a show or a book.
Nothing moves or blinks. One setting turns him off.]

### Which tone

[NEEDS CLARIFICATION: which of three tones? Asked on the page with these nine lines. The thirty are
written in the one that is chosen, not before.]

| **Tone**               | **Something waits**                                                       | **Nothing waits**                                      | **Not now**                                    |
| ---------------------- | ------------------------------------------------------------------------- | ------------------------------------------------------ | ---------------------------------------------- |
| **Few words**          | Three. I have seen worse evenings.                                        | Nothing. Suspiciously well run.                        | Later, then. I had no plans.                   |
| **Grumbling and fond** | Three of them. I would have answered, but you have the better taste.      | Nothing left. Go and sit somewhere nice. I'll lock up. | Not now? Fine. I'll keep it warm. Tell no one. |
| **Lord of the night**  | Three matters seek your judgement. I have had the good chair brought out. | The night is empty. I arranged that. You may applaud.  | Postponed. The darkness and I shall manage.    |

My advice is the second: it is the one that sounds fond.

## Then a tool of his own: a plan, nothing built

[DECISION: he leaves plan-conveyor and becomes a tool of his own (the user, 2026-12-27).]

To be written after the first part, with these answered: what he takes along (the page, the
listener, the pictures, the answers), whether the records and `decisions.py` stay with plan-conveyor
and why, how any project and any agent calls him, and how the old command keeps working. A review of
all tools together reads that plan.

[NEEDS CLARIFICATION: is his repo public or private? The user's to say, asked when the move is
planned.]

## Order

1. The tone question goes on the page once the dark one is installed.
2. Name and command on a branch of their own, from main after the batch of 2026-12-27 is on it.
3. The thirty lines in the chosen tone.
4. The plan for the move.
5. Close-out: this plan retires into the skill's text; the move has its own plan by then.
