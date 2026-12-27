---
status: in-progress
updated: 2026-12-28
---

# Keep what a later study of the sessions needs

## Context

The user, 2026-12-26: "make sure the ledger maintains the lineage and who started who, it will make
an interesting study later on, we very much want to keep all the data to simulate other newer
versions of software on it as we evolve our stack."

`sessions.py` now keeps `started_by` and every driver (`drivers`) on each record, copies each first
message to `briefs/` in its state folder, and no `tidy`, `close` or age limit deletes a record (only
a start that failed leaves none).

A study needs more than the records:

- **Transcripts.** Claude Code deletes them after its cleanup period (365 days on the user's
  machine; 1,499 files, 10 GB on 2026-12-26).
- **Briefs** written before this, which lay in scratch folders that go.
- **Verdicts** (on the record), **tokens and cost** of each session: the status files are a cache
  under `~/.cache` and can go; the figures are on no record.
- Lineage of records older than 2026-12-26 is inferred and marked so. A copy of the ledger as it was
  is in `~/.local/share/parallel-agents-taudelta/ledger-2026-12-26-before-the-lineage-fix/`.

## Open questions

[NEEDS CLARIFICATION: where the archive lives and whether the transcripts are copied, compressed, or
only the cleanup period raised.]

## Recommended direction

Smallest first: write tokens and cost onto a record when it is closed; then a command that copies
the records, briefs, status files and the transcripts they name into one dated folder under
`~/.local/share/parallel-agents-taudelta/`. Client roots are left out.
