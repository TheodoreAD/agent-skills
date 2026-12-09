# Consolidating a session, and migrating legacy documents

Read when the moment in the title arrives; SKILL.md keeps the rules for every turn.

## Contents

- [Consolidating a session's plans and loose documents into one](#consolidating-a-sessions-plans-and-loose-documents-into-one)
- [Migrating a legacy single plan file](#migrating-a-legacy-single-plan-file)

## Consolidating a session's plans and loose documents into one

**Use `migrate`, and do not consolidate by summarising.** A session ends with a plan file, two
scratch documents and a body of reasoning that reached neither. Asked to pull that together, an
agent summarises — and a summary is lossy in a way nothing detects, because the output reads as
finished either way. Reported by this user 2026-09-22 after hitting it twice in one day.

```shell
python3 <path> note <kind> "<one line>"                 # during the work: decision, pitfall, risk, question, …
python3 <path> migrate ledger                           # at the end: every heading, and the user's words verbatim
# …fill every empty section of the ledger it names
python3 <path> migrate start <topic> --from <file>...   # the plan, with the ledger and every source carried in
# …move the content into the sections, then delete the carried block
python3 <path> migrate check <plan>                     # what of the ledger and each source is still unaccounted for
python3 <path> migrate finish <plan>                    # the gate, the ledger attached, then which sources may go
```

**`start` carries every source into the new plan verbatim**, under a delimited block, and writes
`migrated_from:` into the frontmatter. Then you move its content into the sections _out of that
block_ and delete it. That is deliberately a different act from recalling what the sources said:
editing content that is in front of you can drop a paragraph on purpose, and recalling content you
read earlier can lose one without anyone knowing it existed.

**The conversation is a source too, and `start` refuses without it.** What the session argued out is
the one input with no other copy, so it goes into a **ledger**, one file per session, and the ledger
is carried, gated and kept like the documents are. Reported by this user 2026-09-29 on three
harnesses: consolidations that kept the files and lost both the depth and the conversation.

- **`note <kind> "<text>"` as things happen**, not only at the end. A long session's early turns may
  already be compacted by then. The kinds are `decision`, `pitfall`, `risk`, `question`, `deferred`,
  `assumption`, `failed`, `measurement` and `user`, and the first five are written as the matching
  tagged line. A decision names the option it beat and why.
- **`migrate ledger` before `start`.** It gives the ledger every heading and, on Claude Code,
  rewrites two sections from the transcript: every user message verbatim, and the files the session
  changed. Then it names each section still empty. Fill every one from the conversation, or write
  `none`. **An empty section reads as "forgot".**
- **Every line you write in the ledger is gated**: the plan carries it, or `## Deliberately dropped`
  names it. The two generated sections are evidence and are not gated; they survive whole because
  `finish` attaches the ledger beside the plan as `conversation-ledger.md` and never offers it for
  deletion.
- The ledger is keyed by Claude Code's session id. **On any other harness, pick a name and pass
  `--ledger <name>` to every `note`, `migrate ledger` and `migrate start`**, and write the user's
  words under "What the user asked for and corrected" yourself, quoted rather than paraphrased.
- `--no-ledger` on `start` is for a consolidation with genuinely no conversation behind it — a
  legacy document migrated cold. It is written on the command line so the choice is visible.

[PITFALL: **a resumed session has a new session id and a new transcript**, and `migrate ledger`
reads only the current one, so everything said before the resume is missing from the generated
section. Measured 2026-09-30 on the session that built this: 5 of the session's user messages found,
the rest in the pre-resume transcript. Until the ledger follows a resume, copy what the user said
before it into "What the user asked for and corrected" by hand.]

**Move paragraphs, do not compress them.** The gate does not check prose yet, so you are the check:
a source paragraph lands in the plan at the same depth, edited only where two sources overlap or
where the code shows a claim is no longer true. Five paragraphs becoming one sentence is the failure
this command exists to stop, even when every tagged line survives it.

**`check` gates on the things whose loss is expensive and silent**: every `[TAG: …]` line, every
line carrying a `YYYY-MM-DD` date, and every line written in the ledger. A document's prose is not
gated — rewording is the job, and a verbatim-coverage test would forbid it. It reads the sources
live from disk (or out of `HEAD` if one is already deleted), so the comparison can never go stale,
and it ignores the carried block: a check run against a file that still holds its sources verbatim
would pass by construction.

**Dropping something is a decision on the record, not an omission.** Put it under
`## Deliberately dropped` with the reason and `check` counts it as accounted for — the same shape as
`## Migrated to` in the retirement procedure, and it leaves the reasoning in the file where the next
reader finds it rather than in a flag nobody kept.

**`finish` decides which sources may be deleted, and never deletes on its own.** Put its offer to
the user and pass `--delete-sources` only once they agree:

| the source                                | offered? | why                                                  |
| ----------------------------------------- | -------- | ---------------------------------------------------- |
| untracked                                 | yes      | this is the only copy, and the gate says it survived |
| tracked, and the plan landed in this repo | yes      | the deletion and the plan share one history          |
| tracked, and the plan landed in the store | **no**   | it would split one lifecycle across two histories    |

[DECISION: the third row is why `finish` classifies rather than just deleting. A tracked file whose
replacement lives outside the repo leaves that repo's history holding a deletion that points
nowhere, while the store holds a plan the repo cannot see — the same failure the "absorb before
retiring" rule exists to prevent, arrived at from the other direction.]

A source that is itself a plan gets its `## Migrated to` section written and **committed before** it
is deleted, which is step 4 of the retirement procedure and the step most often skipped by hand:
add-and-delete in one commit means the section naming the destination is in no history at all.

## Migrating a legacy single plan file

A repo predating this convention often has one big `PLAN.md`/`DESIGN.md`/`NOTES.md` mixing unrelated
threads at different lifecycle stages. Don't retire it as a unit — split by thread first, then apply
the lifecycle above to each piece. Where the split lands on **one** consolidated plan rather than
several, `migrate` above is the mechanism; where it lands on several, run these steps and let each
thread reach `migrate start` or `new` on its own:

1. Sort its sections into threads: implemented and verified (→ `landed`), genuinely still undecided
   or stalled (→ its own new plan file, `status: idea` or `blocked on <reason>`), and simply
   inaccurate now (a design later replaced — drop it, it has no destination). One legacy file
   routinely becomes zero, one, or several plans, not one.
2. Run the `landed` threads through "Retiring a plan" immediately, in the same pass — no reason to
   copy them into `plans/` only to retire them a moment later.
3. Give each still-open thread a real plan file with correct frontmatter, reformatted into the
   standard sections — not a leftover fragment of the old file's prose.
4. Only once every thread has a home does the legacy file get its own `## Migrated to` section
   (naming every destination) and go through the normal commit-then-delete sequence.
