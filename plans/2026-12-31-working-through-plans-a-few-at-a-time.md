---
status: in-progress
updated: 2026-12-31
---

# Working through the plans a few at a time

A design; step 1 is built. It says how a pile of open plans and issues gets worked off by one person
on Crowley: what agents settle alone, how the rest comes in small groups, and what each answer sets
going.

## Context

The user, 2026-12-31, asked whether to steer the plans by about ten themes:

> i don't want to set up rigid categories, as you go through issues you could group them up by
> subject or repo, or find some themes/larger efforts [...] i don't mind if i got through a few at a
> time, but i still want to be able to write about them like i do here, and i don't want very many
> at the same time, it will make it hard to answer all of them. also the interface would have to
> have some choices, like yes, no, defer, details (send again separately or in a bundle with more
> details) and so on, with whatever terminology we settled on [...] think of the UX through the
> entire flow, not just "let's solve this screen".
>
> think of a tagging system for issues when they are created so we can group by tags too, instead of
> doing so taxonomically.

Also theirs, the same day: a plan that waits on nothing is carried out without them; they want to
say what is still current without looking back at a session; an item must be answerable from what is
on the screen; Crowley is in front when they sit down, with what happened since they left.

And later that day, on the cards, passed on by the session that ordered this: "we should have a
clear delineation between "this blocks me, i need an answer" and "i did this on my own, should we
keep it?". however, they are both decision points, that should be reflected somehow."

## What was counted

- **The pile grows.** `plans.py list --scope family --json`: 664 open plans on 2026-12-28, 683 on
  2026-12-31. They hold 861 open questions.
- **Most of it does not need the user.** One night's sorting of the tooling plans found about 20
  plans that could be done at once (12 jobs), about 37 done or replaced by something else, and 8
  that needed the user. The rest is current and waits for something, or was not read again. Counted
  by hand from that list; tooling only, and a project of taste will have more for the user.
- **Crowley's Inbox held 28 items that day**, before any of this.

So a better screen alone does not shrink the pile. Ten answers a day are fewer than the plans that
come in. Agents have to clear what they can, and the screen is for the small rest.

## The flow

```
made (labels) -> sorted by an agent -> ready ---------------> done ---------> 🆗 keep it?
                                    -> done elsewhere ------> cleared away -> 🆗 keep it?
                                    -> waits for something -> left alone, says for what
                                    -> needs the user ------> 🚦 a group of at most 5
                                                               Yes / an option -> ready
                                                               No              -> dropped
                                                               Later           -> comes back when it changed
                                                               More            -> comes back with details
```

### The kinds, as Crowley shows them

Built in `9b5e7cb`; the user's words on them are in `plans/2026-12-31-crowley-kinds-of-card.md`.
This design uses them and adds none.

- **⛔ Stopped**: work in hand waits for the answer. Never in a group: a question of its own, first.
- **🚦 Start?**: nothing is under way, it begins with the answer. A plan that needs the user's word
  is this, and so is every group of plans.
- **🆗 Keep it?**: done on an agent's own judgement; silence keeps it. A plan carried out because
  nothing waited is this, and so are the plans that were cleared away: one card for all of a day,
  with a line, Keep and Change for each, and Keep all.
- **📖 Read**: nothing to decide. In the Reading tab, not in the Inbox.

The first three are decisions and say so. **A group holds one kind only**, so that nobody has to ask
of each line whether silence is safe.

### 1. Made: an item gets its labels

- **The word is "labels", not "tags".** Crowley says "Labels" already, GitHub issues have them, and
  `plans.py tags` means the markers inside a plan (`[DEFERRED: …]`).
- **One to three free words, given when the plan is made**:
  `plans.py new <topic> --label
  release-notes`. They name the subject or the larger effort.
  Whoever writes the plan picks them. The user never has to.
- **`new` prints the labels in use that are nearest**, so that `release-notes` does not get a twin
  called `releases`. It refuses nothing: a plan without a label is a whole plan.
- **Repo, status, age and what it waits for are never labels.** They are known already, and grouping
  by them works without anybody typing them.
- **No list of allowed labels.** `plans.py labels` shows each with its count and its near twins, and
  `labels --rename a b` merges two. A label that many plans in several repos share is a theme, found
  and not set up.
- **Old plans are not labelled in one sweep.** The sorting agent adds labels to what it reads.
- **An issue on GitHub** keeps its own labels and is read as an item like any other. Later step.

A new field needs a case: `touches:` and `summary:` were tested on 2026-12-23 and rejected, since
the plan's own text did as well. Labels are different in one way, that somebody sees every use of
them: a wrong label puts a plan into the wrong group, in front of the user. Whether they group
better than the text does is tested before the field is added (step 2 below).

### 2. Sorted: an agent reads, about 25 plans at a time

It reads each plan against the code and `git log`, and gives one of four verdicts. It writes the
verdict into the plan as one dated line, so that nobody reads it again until something changes.

- **Ready**: waits on nothing, can be undone, publishes nothing, costs no money, goes against no
  decision. It joins the queue, and the head office hands it to a session as room allows.
- **Done elsewhere or replaced**: only with the commit or plan named that did it. Whether agents may
  retire these alone is asked (question 65). Doubt makes it a question.
- **Waits**: for a date, a machine, another plan. It says for what, and nobody is asked.
- **Needs the user**: becomes a question.

No plan ends because it is old (decision 14). This is when ideas get checked, which
`plans/2026-12-27-an-idea-that-nobody-takes-ends.md` left open.

### 3. Chosen: one group at a time

- **At most five, and one group open at a time.** The next comes only when the user presses for it.
  While the Inbox is long, no group is offered at all.
- **What holds work up stays outside**, as a question of its own under Stopped, first in the list.
- **Grouped by what they share**, in this order: a label, else the repo, else "One of each". The
  group is named in plain words ("Skills that others use").
- **At the end three groups are offered**, and a field to name another subject. So the user steers
  by picking, and never sorts a list.
- The one that holds up the most work is offered first, then the one nearest to what they last
  answered.

### 4. Shown: one item

- the question, at most 15 words, answered by yes or no wherever that is possible
- one or two sentences: what it is, and what has happened since it was written
- the advice with its reason, or "Unsure" with it
- under each choice, what a press sets going ("The plan is dropped")
- its labels and repo, and Page, which opens the plan itself

The test is the user's: somebody who remembers nothing can answer from this. What cannot be said
this way is not ready to be asked.

### 5. Answered: Crowley's words

| **The user's word**  | **On the page**                      | **What it does**                                                        |
| -------------------- | ------------------------------------ | ----------------------------------------------------------------------- |
| **yes, no**          | Yes, No, or the names of the options | the sentence under the button                                           |
| **defer**            | Later                                | out of sight; back when it has changed, or on a day or event they write |
| **details**          | More                                 | an agent finds out more, and it comes back                              |
| **write about them** | Words                                | a field on every item, alone or with a choice                           |
| **none of these**    | Missing, Wrong                       | on the item's own screen, one press away                                |

- **Nothing is picked beforehand.** The joint screen for similar questions picks the advised answer
  on each line. Here that would turn five decisions into one press.
- **Send takes what is answered**, and says how many. The others stay.
- **More comes back alone**, unless the user presses "with others". Several of those come back as
  one group. On top stands what is new, beside their words. If it comes back twice and still does
  not settle, the question is wrong and is put another way.
- **Later twice** is said on the item the third time, and the advice may then be No.

### 6. After the answer

- **Yes, or an option**: the plan names the decision, gets the words, and joins the ready queue.
  Each wish beyond the choice ends somewhere (`say --point … --went-to`).
- **No**: the plan is retired with the words as its reason.
- **Change on a 🆗 card**: the plan comes back, or the work is done again, with their words.
- **Later**: `--put-off`; the plan leaves every group until then.
- **More**: the sorting agent, or a session in that repo, looks it up the same day.
- **Who does the work**: a session in the plan's own repo, started by the head office. The user
  never names one.
- **How they see it got done**: the Outbox shows each answer as Sent, Read, Doing, Done. "Since you
  left" tells what was answered and carried out, and points to the 🆗 cards. An unanswered 🆗 card
  may leave for the Archive after a week, since silence keeps it; a 🚦 or ⛔ one never leaves by
  itself.

An answer is recorded as a decision, in the ledger that exists. Waiting, taking, Undo and the Outbox
then work unchanged, and nobody asks the same thing again.

### 7. How the pile shrinks over weeks

- **Fewer come in**: `new` shows the nearest open plans and offers to add to one of them.
- **Agents clear the most**, every night there is room: ready plans done, finished ones retired.
- **The user clears the rest**, a group or two a day.
- **One line says how it goes**: "683 were open, 677 are now", and what the rest waits for. No
  chart.
- **Aims, to be checked and not promised**: after one week the number no longer rises; after four
  every plan has a verdict. If it still rises after two weeks, what comes in is the problem and not
  the screen.

## Sketches

Five screens and a variant, drawn with Crowley's own style and the signs of `9b5e7cb`. An earlier
drawing, with the plans under ⛔, is on Crowley's head office desk as `s-b26b0e` since 2026-12-31.
`mock.py`, attached, draws them again:

```sh
uv run --with playwright python mock.py skills/plan-conveyor/scripts/desk.css <folder>
```

The plans in them are real and from public repos. What came of them, and the numbers, are examples.

## Asked on Crowley (head office)

- **64**: the few plans all on one page, or one at a time? Taste. Without an answer: one page.
- **65**: may agents clear away plans that were already done, and tell (as a 🆗 card)? Advised: yes.
  Without an answer they are asked about, five at a time.

## Steps

1. [x] **The page for a few plans, and one real group on it.** Built 2026-12-31, on one page (64's
       stated default). The group is decisions 17 to 21, "Five old open points of agent-skills".
       **Left:** the user's answering of it without asking in chat what an item means, which is the
       proof still owed; whoever drives takes the answers (`crowley.py wait 17 18 19 20 21`, then
       `take`). Not tried: Linux, and a browser other than Chromium. The list shows the group's row
       and also each of its five, as for similar questions; whether five rows are wanted there is
       the user's to say. A question with pictures or tables says to open it, and draws none.
   - `desk_screens.py`: questions with the same `round:` in their record get one screen, whatever
     `unlike` says of them; more than five is refused.
   - `desk_page.py`, `desk.js`: each item with its text, choices, Later, More and a field for words;
     nothing picked; one Send. The place for "alone, with others" comes with step 4.
   - `decisions.py new --round <name>`.
   - One group of five written by hand from this repo's plans. No sorting, no labels yet.
   - **Proof**: a flow in `tests/browser/test_flows.py` that answers four of five (Yes with words,
     No, Later, More with words) and sends once, in at most 7 presses besides typing. `wait` gives
     four separate answers with the words unchanged, the fifth is still in the Inbox, Undo brings
     all four back. Then the real group: the user answers it without asking in chat what an item
     means.
   - If 64 is answered "one at a time", the same records are shown one after the other.
2. [ ] **Labels, tested first**: 60 plans grouped by an agent from labels, and from title and first
       sentence alone; the user sees the same plans grouped both ways, unnamed, and says which
       groups belong together. Only if labels win: `labels:` with `new --label`, `labels`,
       `labels --rename`, the Group choice "Label", and a line in `doctor` for near twins. No label
       is valid, so old plans need no conversion.
3. [ ] **Sorting**: a `guide sort` with the four verdicts and the dated line, and a command that
       gives the next 25 plans that have none. Tried on this repo.
4. [ ] **More, alone or with others**; the groups offered at the end; the 🆗 card for a day's
       cleared and finished plans, with a Keep and a Change on each line.
5. [ ] **Fewer come in**: `new` offers the nearest open plan.
6. [ ] **Count after two and four weeks**: open plans, how many have a verdict, answers a day, how
       often the advised answer was taken unread (sent within seconds).
7. [ ] **Close-out**: the rules go into `skills/plan-conveyor/references/decisions.md` and
       `tags-and-status.md`, and this plan retires.

## Decisions taken here, cheap to undo

- [DECISION: "labels" and not "tags", because `plans.py tags` has the other meaning.]
- [DECISION: five at most and one group at a time, from "a few at a time". One number to change.]
- [DECISION: nothing is picked beforehand on this page, unlike the screen for similar questions.]
- [DECISION: a 🆗 card leaves for the Archive after a week without an answer.]
- [DECISION: an answer on a plan is a decision record, not a new kind of file.]

## What others do

- **Linear** offers four actions on what comes in: accept, decline, duplicate, snooze. Ours has More
  besides, and "duplicate" is left to the agents. ([docs](https://linear.app/docs/triage), read as a
  search summary only.)
- **Next.js** closed 1,462 issues in about three weeks with agents reading them first, while 218
  came in ([post](https://nextjs.org/blog/how-we-closed-1500-github-issues), search summary only).
- **Gradle** lets no automation close an issue silently
  ([post](https://blog.gradle.org/triaging-gradle-github-issues), search summary only). The same
  here: what is cleared is told.

## Not known

- [UNVERIFIED: that labels group better than the plans' own words. Step 2 tests it.]
- [UNVERIFIED: that the share needing the user, 8 of about 65 settled, holds outside tooling.]
- [UNVERIFIED: that five items fit the user's patience; the first real group shows it.]

## Attachments

- `mock.py` — committed, 13 KB, attached 2026-12-31
