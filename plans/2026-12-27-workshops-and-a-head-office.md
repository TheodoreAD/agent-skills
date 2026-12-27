---
status: in-progress
updated: 2026-12-27
---

# Workshops with somebody at the counter, and a head office

## The user, 2026-12-27, whole

> regarding the orchestration, would it make sense to try to keep work at a single session per repo
> at first and not use a worktree? with gitflow probably not, but then we could have one permanent
> session that takes care of things on the main/develop branch etc for each repo, and this session
> could also to work when a repo doesn't need a lot of parallel work. i'm not entirely comfortable
> with the worktrees model, it creates some blockages, today it had to do some back and forth and in
> the end i had to approve something because of a technicality. i'm not saying the worktree model is
> bad, maybe we aren't optimizing the way we use it well. in the end i do want a persistent session
> in each repo, because i want to see all the repos in herdr and be able to ask them things in
> there. we could think of each repo as a small workshop where there's always someone at the
> counter, and the orchestrator session as the head office that sends work to the workshops and gets
> deliveries back. the customers (i or someone else using our stack) could either send their larger
> orders to the head office, or they could walk into any workshop and get something there quickly.

It departs from an earlier decision record (2026-12-25), which had compared "one lasting session per
repo" and not chosen it: "conversations grow without end, and one model does everything". **The
change is meant** (below).

## The user's yes, 2026-12-27, whole

> yes, try with your suggestions for a few days, see how it pans out. also, make the main session
> for each repo more visible with emoji, if it makes sense. we already have the creatures, so not a
> creature or something to compete with that. we also need to make sure that we still use the best
> model for the job, to keep costs low. we might need some other rule, perhaps use sonnet medium by
> default for the main session of each repo, because the merges will always have more complexity
> than you'd like haiku to do, and escalate to opus medium or xhigh when something really needs it.
> i don't know how clearing will work. ideally, after clearing, we could change the model right
> before sending anything, but it might be brittle. think about it and see how the tooling could be
> as deterministic as possible with judgement on what needs to be split into some categories that
> would map to models complexities as we defined them (we should have four tiers). push back if any
> of this doesn't make sense or goes against the grain with what we've decided before.

## What was looked at, 2026-12-27

- **The technicality**: the release of repo-tasks 0.17.0 ran in a worktree, and `release-start` cuts
  from the main folder's `develop`. That folder was 28 commits behind, nobody owned it, and so the
  user had to be asked to let it be pulled.
- **Main folders nobody owns fall behind**: agent-skills 148 commits, power-user-linux-setup 15,
  repo-tasks 8, win-configs 4. Work goes out from worktrees, and nothing brings it home.
- **Most repos are quiet**: of 13, five had more than 100 commits in 30 days (one repo with many
  writers, power-user-linux-setup, agent-skills, repo-tasks, herdr-tsukimori); the other eight had
  60 or fewer.
- The user twice typed into another session's tab what was meant for the driver: tabs do not say who
  is who.

## Proposal

1. **The seat is permanent, the conversation is not.** One session a repo, named after it, in the
   main folder, no worktree. It keeps its notes in the repo's plans and starts a fresh conversation
   after a finished batch, so it does not grow without end.
2. **The counter owns the main folder**: pulls it, merges, releases, answers questions, does small
   jobs there itself, one at a time.
3. **A worktree only for a second writer at the same time.** The counter starts it, takes its work
   in, and brings the main folder up to date after each merge.
4. **One owner for what is shared, no messenger between** (the user, 2026-12-27: "go with your
   proposal for the orchestration"; it replaces "orders go through the counter, never past it",
   which they doubted: "i don't know if i'm pushing a human communication structure onto machines
   out of familiarity"). The counter alone merges and releases. Who orders a job talks to the
   session that does it. The worker hands its branch to the counter and its report to the orderer.
   `list
   --folder` shows who works in a repo. A small job goes to the counter.
5. **Only where there is work**: a seat is opened on the first visit or order. An idle one costs no
   tokens; a message after more than an hour reads its conversation again at full price.
6. **Tabs say what they are**: the repo's name for a counter, "Head office" for the driver.

## To settle

- Whether a counter counts under the limit of four expensive agents while it works (proposed: yes)
  and while it rests (no).
- `sessions.py` closes what is done: a counter must be exempt from `tidy` and `finish`, by a kind of
  its own (`start --counter`).
- An own yes for what cannot be undone: a session rightly refused a yes passed on by another. At the
  counter the user is there to give it.
- A repo with many writers at once stays as it is, with a driver of its own.

## Trial before any rule changes

Repo-tasks, one week: the session there goes, a counter named `repo-tasks` takes its place in the
main folder on Sonnet. Counted: how often the user had to approve something that was no decision,
how far the main folder falls behind, the time from order to delivery, the cost. Then the skill is
changed, or not.

## Models and guards: two questions, not one

The user, 2026-12-27, on a first version whose first question was "can it not be undone? Opus on
xhigh": "if releases trigger that, and i still have to manually approve them, then the rule might
force opus xhigh everywhere. reason about the whole ux first." They are right: **how hard a job is
picks the model. Whether it can be undone picks the guard.** A release is easy and final: written
steps, a gate, CI. A stronger model makes nothing about it safer.

**The kind of work picks the model**, by the first question answered yes; the tool turns it into
model and effort:

1. **look-up**: does it change nothing, and is the answer easy to check? Haiku on medium
2. **judge**: must it settle what nobody has decided: a design, a merge where two changes contradict
   each other, a review against decisions? Opus on medium
3. **build**: everything else, releases and ordinary merges among it. Sonnet on medium

**Opus on xhigh is never a first pick.** `start --again <session>` takes the next tier up from the
one that fell short, which the tool has on record: Haiku, Sonnet, Opus medium, Opus xhigh. Twice
short: ask the user, as before. So the fourth tier is reached by evidence and not by a feeling. This
replaces the skill's "work with a high chance of failure, work that cannot be undone".

**What cannot be undone picks the guard**, on any model:

1. **There is a tested command for it** (a release, a deploy): its checks are green, then one yes of
   the user's, then it runs, then it is looked at from outside. No second reader.
2. **There is none** (a history rewrite, a deletion by a list, moving data by hand): tried on a
   copy, a way back kept, the plan read by a fresh session of the kind _judge_, then the yes.

**One yes, once, where the work is.** The one at the counter asks, when everything else is done and
tested, with all that belongs to it in the same question (the folder that has to be pulled, the tag,
the pages). The head office does not ask the same before, since a yes passed on is not taken,
rightly: on 2026-12-27 the user said yes to the head office and had to say it again in the tab.

### A release, walked through

| **Step**                            | **Who**                             | **What the user sees**                                 |
| ----------------------------------- | ----------------------------------- | ------------------------------------------------------ |
| **Order**                           | user or head office, to the counter | nothing                                                |
| **Prepare, gate, CI, install test** | the counter, Sonnet on medium       | nothing                                                |
| **The question**                    | the counter, one, complete          | the bell's tab asks; the head office says so in a line |
| **Yes**                             | user                                | one answer                                             |
| **Publish, look from outside**      | the counter                         | one line with the link                                 |

- `--model` stays for what the user names (`--user-choice`). The verdict at `close` is kept for each
  kind, and the questions are corrected from it.
- **A counter is Sonnet on medium, and stays so.** It gives a hard job out as `judge` and merges
  what comes back. A model that takes over a conversation reads all of it again at full price
  ("choose at the start, never in the middle", decided before).

## Clearing: a new conversation in the same seat

Not `/clear` and then `/model`: two things typed into a running program, and nothing proves that
they took. Instead `sessions.py fresh <counter>`:

1. refuses unless the notes are saved (plan with its next step committed, the main folder clean,
   nothing of its own running, no question of the user's unanswered)
2. ends the old conversation, which stays on disk and can be reopened
3. starts a new one in the same tab, with the same name and title, the model and effort given on
   `claude`'s command line and read back from the first record of its transcript

When: after a finished batch, before an order from the head office on another subject, at 75% of its
context. Never while the user is talking to it.

## How it is seen

A bell for the counter, a building for the head office, in front of the tab's name: things of a
shop, not creatures, which stay with each session. Tried in the real window first: an emoji that
shows as a box is worse than none.

## The head office sits in the plans store

Decided by the user, 2026-12-27: "would it make more sense to set up shop in the plans repo, since
that already contains all the work we need to do that is outside other projects?" One on the
machine, at the root of `$PLANS_HOME`; its file tools reach the plans and nothing else; it sends
orders and does no workshop's work; every busy repo then has a counter.

## The data of every job

The user, 2026-12-27: "as usual, make sure we keep all the data somehow and that we keep analysing
it to auto improve".

- **Kept by the commands themselves**, never by an agent remembering: one line a job, append only,
  in the skill's state folder. Repo, kind, model and effort, who ordered it; when ordered, started,
  first report, merged, closed; how often sent back; the user's approvals, and which were a
  technicality; waiting time and for whom (user, merge, place, another session); cost; verdict;
  counter or worktree; relays between orderer and doer. First look what the records, transcripts and
  verdicts hold already and add only what is missing. The line must be enough after Claude Code has
  deleted the transcript.
- **What the machine cannot know** (was that approval a technicality?) is one short question at
  `close`, with a default.
- **A "before"**: older jobs filled in from records and transcripts, marked as such.
- **`sessions.py review --since <date>`**: one page, in seconds: the slowest waits and for whom,
  kinds whose model fell short or was too much, technicalities asked, main folders behind, counters
  against worktrees; at most three proposals with their numbers, or that they are too few.
- **Run by** the head office at the first job of a week, and by session-harvest's monthly look. No
  timer, no hook. A proposal that changes a rule is one question to the user on Crowley; what
  follows from an agreed rule (a kind moves one tier) is made, noted with its numbers, and undone if
  the next review shows it was worse.
- Nothing leaves the machine; a client root's records stay apart.

## Found when the head office was opened, not built

- `handover` into a folder Claude Code does not trust is refused, rightly; the refusal could say how
  the user answers that question (a bare `claude` opened there for them).
- No one step hands sessions to a new counter: `handover --take`, then `seat`, then the counter's
  words sent by hand.

## Left open, 2026-12-27

- Nothing of this is in use yet: the installer refuses `parallel-agents-taudelta` over an old
  analysis (known, not gone round).
- Not tried live: the head office as the store's counter, `review` run by it, a worker handing a
  branch to a counter.
- `scan` now finds six hits of private repository names in tracked files of this repo, so a push
  that adds such a line is stopped. For the user: redact, or except the name in `[private] ignore`.

## Progress, 2026-12-27

- [x] The head office as the store's counter, `list --folder`, the one-merger wording.
- [x] The job data (section below): `jobs.py`, one line per close, `review`, `close --technical`.
- [x] Its full gate, merge into main (19be53c), CI green on Linux and Windows.
- [x] Scan knows the owner's private repository names (d7cb7d1), its own job from the head office.
- [x] `start --kind`, `--again`; `usage` by kind (commit "the kind of work picks model and effort").
      `--model`/`--effort` without `--user-choice` still work, so that a running driver goes on.
- [x] `start --counter`, `seat`, exempt from `tidy`, `finish`, `wait`; shown by `room` and `list`.
- [x] The signs: a U+1F6CE bell before a counter's title, U+1F3E2 for the head office
      (`sessions.py head-office`). Shot of the window looked at; all candidates drew in colour at
      one width.
- [x] `fresh <counter>`, committed with tests.
- [x] A real run on Haiku in this repo's main folder: `start --counter`, `room`, `list`, `fresh`
      (model and effort read back, same tab), `close`. A scratch repo nested under a trusted folder
      got Claude Code's trust question, which `need_trust` does not foresee.
- [x] SKILL.md and rationale.md.
- [x] Gate, scan, merge into main (f888175), CI green.
- [ ] The trial week, then `sessions.py review`: whether counters and kinds stay.

**Found, and it changes step 3 of "Clearing":** a Herdr tab goes when its terminal ends, title and
place with it. So `fresh` starts the new terminal beside the old one in the same tab, reads model
and effort back from the new transcript's first assistant record, and only then ends the old one. A
failure half-way leaves the old conversation sitting.

The repo-tasks counter opened on 2026-12-27 is an ordinary session in the records: `seat <name>`
makes it the counter once this is installed.
