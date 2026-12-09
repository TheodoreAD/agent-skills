# Committing and renaming plans

Read when the moment in the title arrives; SKILL.md keeps the rules for every turn.

## Contents

- [Committing a plan file](#committing-a-plan-file)
- [Renaming a plan](#renaming-a-plan)

## Committing a plan file

**Run the repo's quality gate before every `plans/*.md` commit** — create, update, or retirement.
"Just markdown" is not an exemption: formatters reflow prose, and doc-only commits that skipped the
gate are the single most common cause of red CI in repos using this convention.

A store-held plan is committed to the **store's** git repository instead, and no work repo's gate
applies to it. Commit it there anyway, in the same session that wrote it: the store's history is the
only record that plan has, and an uncommitted file in a directory nobody browses is the same as no
plan at all.

### The message has two halves, and the script owns one of them

**Don't write the subject. `commit` reads it from what git is about to record.**

```shell
python3 <path> commit <file>...                  # the subject is derived
python3 <path> commit <file>... --body "<body>"  # …with your commit body under it
python3 <path> commit <file>... -m "<whole msg>" # override both, for the case neither covers
```

**`--body` is a commit body: what the change is for, what it beat, what it cost.** Write what you
would have written after `-m`, minus the subject line, which is the part already derived.

[DECISION: called `--why` until 2026-09-22, and the rename is the fix its own documentation kept
describing. Three separate prompts had to explain that "why" meant a commit body rather than a
clause — a name arguing with its help text, and the explanation is the tell. `--body` sits beside
`--message` so the pair reads as commit anatomy, and it matches `gh pr create --body`, which is the
spelling already used for this on this machine. Not `--commit-body`: the subcommand is `commit`, so
the prefix would restate its own context.]

What belongs inside the quotes, for a plan that settled where plans go when a repo cannot hold one:

> Settles where a plan goes when the repo it is about cannot hold one. Seven of the eight roots here
> are employer or client work, so the planning happens and then evaporates with the session.
>
> Recorded as a parallel path rather than a rework: the per-repo `plans/` stays exactly as it is and
> nothing migrates. It beat a single global store, which would have put several parties' plans in
> one directory with no tier boundary, and it costs a routing config nobody had to maintain before.

Blank lines inside the one argument are real paragraph breaks, so the whole shape of a commit body
is available. One paragraph of substance is the floor, and three is plenty even where the change had
alternatives worth naming.

[PITFALL: **the floor is not a quota, and padding is worse than a short answer.** A formatting fix's
why is one clause and should stay one clause — filler reads as reasoning, which misleads a later
reader more than a bare subject would. That is also why nothing here measures the length of a
`--body` and why no length gate should ever be added: it would enforce form, and the only way to
satisfy it is the padding this warns against.]

| what the diff is                  | what it commits as                                 |
| --------------------------------- | -------------------------------------------------- |
| a new plan                        | `<repo>: <the plan's own # title>`                 |
| the store side of an absorption   | `<repo>: absorbed into <repo>, removed from store` |
| a deletion after `## Migrated to` | `<repo>: retire <topic>, migrated to <where>`      |
| a status transition               | `<repo>: <topic> is now <status>`                  |
| tags opened or closed             | `<repo>: <topic> opens 2 DECISION`                 |
| a new `##` section                | `<repo>: <topic> adds <heading>`                   |

A topic is named once however many store mirrors the commit touches, and a heading loses a leading
"Added 2026-09-26:" stamp, since the subject already says `adds` and the commit carries its date.
There is deliberately no length cap: a retirement's subject is often long, and refusing it would
break the one flow documented to need no message.

**`--body` is the body, always and only** — it goes under the derived subject and never replaces it.
So there is one thing to write and never a question of how to format it.

**`--body` is expected wherever this commit is the plan's permanent record — which is everywhere
except a plan in transit.** Measured 2026-09-22 across the 1,639 commits that have ever touched a
plan file in this family, classified by what the diff did and by what each plan's route says:

| the commit is…                                         | commits | carried a body |
| ------------------------------------------------------ | ------- | -------------- |
| a repo's own `plans/`                                  | 1,180   | **97%**        |
| an unscoped plan in the store, until it graduates      | 10      | **70%**        |
| a store-held plan for a repo routed to the store       | 0       | no evidence    |
| **a plan in transit**, awaiting `absorb` into its repo | 449     | **21%**        |

[PITFALL: **"is it in the store" is the wrong question, and it is the one this corpus asked first.**
A store holds two populations with opposite needs. A repo that cannot take a `plans/` directory at
all keeps its plans there **permanently** — there is no later repo commit, so the store's history is
the only record those plans will ever have, and their commits deserve a reason more than a repo's
do, not less. The 22% a store-versus-repo split reports is almost entirely the transit half:
unscoped plans, whose only record is also the store, sit at 70% with a median body of 1,146
characters and behave like repo-held plans. The permanently-store-held population had **no commits
at all** on the machine measured, so exempting stores would have been generalising from a population
of zero — and exempting exactly the plans whose reasoning is least recoverable.]

So the exemption is narrow and it is about permanence. A plan filed with `--for` against a repo that
keeps its own plans is staging: `absorb` will move it, and the repo-side commit is where the
reasoning belongs. Everything else stops and asks, handing you the subject it read so you write only
the half it cannot. `-m` commits without a body — and it is deliberately the more expensive thing to
type, because an opt-out cheaper than compliance is the opt-out everyone takes.

**Two independent gates decide this, and each flag has exactly one meaning.** `--body` is a body;
`-m` is the whole message, taken verbatim. Neither ever stands in for the other:

| the diff               | the commit               | what you pass              |
| ---------------------- | ------------------------ | -------------------------- |
| a subject can be read  | a plan in transit        | **nothing**                |
| a subject can be read  | its own permanent record | **`--body`** — the body    |
| no subject can be read | either                   | **`-m`** — the whole thing |

A subject can be read for every transition in the table above. It **cannot** for a mixed set, for
several plans whose statuses or edits differ, or for a content edit that opened and closed no tag
and added no section — a change that is only prose. That last case is 9% of this corpus's plan
commits, so it is a path you will meet, not a corner.

[DECISION: **`--body` does not rescue the unreadable case, though an earlier version let it.** It
became the subject there, on the reasoning that the reason is then the only thing anyone can say.
The cost was that `--body` and `-m` produced the same commit apart from the `<label>:` prefix, on
one commit in eleven — two flags converging on one behaviour, with the meaning of one of them
depending on the diff. So the command now offers the only thing it still knows, which is the label,
and hands it over in the refusal rather than applying it to your `-m`. Nothing rewrites what you
typed.]

"In transit" means the plan sits in the store mirror of a repo whose own route writes to `repo`, so
`absorb` has it ahead of it. A commit naming several plans is exempt only if **every** one of them
is in transit; otherwise the permanent one would have its reason decided by argument order.

[PITFALL: `rename --commit` and `migrate finish --delete-sources` commit through neither gate. They
build their own subject from an operation they performed themselves and carry no body, which is the
deliberate shape for "just the rename" — but it does mean a rename of a repo-held plan records no
reason. Where the rename needs one, run `rename` without `--commit` and commit it yourself.]

Measured 2026-09-22 across this machine's transcripts: of 403 `plans.py commit` calls, **369 passed
a hand-written `-m`** — because the old default was the filename stem, a date-prefixed slug that
described nothing — and **a third of those messages were the diff read back in words**: 97 said some
form of "absorbed", 17 "filed", 10 named a status the frontmatter already carried.

[PITFALL: **an absorption is an addition in one repo and a deletion in the other, and a hand-written
message routinely describes the wrong one.** Confirmed 2026-09-04: a commit carried 76 deletions and
0 insertions under a message announcing an addition, and establishing that the content had survived
took eight minutes. A derived subject reads `HEAD` in the repo the path is actually in, so it cannot
make that mistake — which is the single strongest reason to stop writing these by hand.]

**Two cases still refuse, and both name what they saw.** A set whose paths are doing _different_
things has no one honest sentence; a content edit whose diff is only prose has no fact to read, so
the refusal lists the transitions it found and asks for `--body`. Neither is a nudge to reach for
`-m` and retype the facts.

### Don't ask git what is uncommitted — ask `pending`

```shell
python3 <path> pending        # every plan git disagrees with, and the subject each would land under
```

It names the file, its state, the repo it belongs to, and what `commit` would say about it, plus any
unpushed commits. `commit` prints the same two facts on the way out, so neither side of the call
needs a `git status`. Measured 2026-09-22: **83 `git status` and 30 `git log @{u}..HEAD`** calls
naming a plan or a store sat within two Bash calls of a `plans.py commit`, every one of them
re-deriving state the script was already holding.

[PITFALL: **a plan filed with `--for` lives in a mirror this session deliberately cannot see**, so
`pending` does not list it — that is the isolation working, not a gap. `commit` still reports what
is left beside anything it just committed, which is where that plan turns up.]

## Renaming a plan

**`rename`, never `git mv`.** A plan's filename is not only its own name — three other things are
keyed on the stem, and none of them is visible from the file you are moving:

```shell
python3 <path> rename <file> <new-topic>                 # the date prefix is kept
python3 <path> rename <file> <new-topic> --update-refs   # …and repoint every file citing it
python3 <path> rename <file> <new-topic> --commit        # …and commit just the rename
```

| what moves with it          | where it lives                                  |
| --------------------------- | ----------------------------------------------- |
| committed attachments       | a directory beside the plan, named for the stem |
| local attachments           | `<store>/_attachments/<repo>/<stem>/`           |
| plans citing it by filename | this repo and the store dirs it reads           |

The second is the one that makes this a command rather than advice: git never sees the local
attachments area, so a hand-rolled rename orphans it **silently** — the plan's own `## Attachments`
rows go on naming files that are no longer where the rows say, and nothing checks.

**Citations are reported, and rewritten only with `--update-refs`.** A filename substitution is
right for a link and wrong for a sentence: a reference that quoted a section title still points at
the old wording, and some hits are prose _about_ the plan rather than a pointer to it. Same
judgement the retirement procedure asks for, and the same reason it is not automatic there either.

**Commit a rename by both paths, `plans.py commit <old path> <new path> --body '<why>'`**, which is
what `rename` prints; or pass `--commit` to `rename` itself. Naming only the new file left the
deletion `git mv` staged out of the commit, and HEAD held both files (2026-12-09). `commit` reads
the pair as one rename rather than a mixed set by comparing the removed path's blob in `HEAD` with
the added path's bytes. An edit made in the same breath as the rename does not match and stays a
mixed set, which is honest: that is two changes, and no one sentence covers both.
