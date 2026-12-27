---
status: idea
updated: 2026-12-28
---

# Loose ends from retired plans

## Context

What was still open in plans that were retired on 2026-12-28, one list per area. Each line names its
plan, which `plans.py archive --show <file>` reads back. A line is given to somebody or struck; this
plan goes when none is left.

## Testing

### From 2026-09-05-quiet-gate-changes-what-the-instruments-see.md, retired

- Take a fourth audit baseline: all three predate the pattern anchoring of 2536d38.

### From 2026-09-07-research-md-table-prints-the-rates-it-corrects.md, retired

- Where sample 8's row in the masked-gate table came from (the transcript has probably expired).

### From 2026-11-08-bash-audit-heredoc-row-counts-sanctioned-rewrites.md, retired

- [UNVERIFIED: the rows' counts over a real Bash corpus. The Windows machine's sessions use
  PowerShell, so its transcripts hold almost no Bash calls. Run `audit.py --days 30` on the Linux
  machine and read the three rows' samples.]

### From 2026-11-25-harvest-ci-check-misses-pull-request-runs.md, retired

- [UNVERIFIED: the original repro, the sweep of a session in that gitflow repo, on the Linux
  machine, after `skills update -g` there. That repo is not cloned on the Windows machine where this
  was built.]

## Research

### From 2026-12-12-research-library-wiki-mirror-export-and-dossier.md, retired

- Not tried: hard links, Fandom/Miraheze/wiki.gg live, a live `dossier.py gather`.
- The game repo's tasks/games.py can shrink to a wrapper over dossier.py.

### From 2026-12-25-research-library-closed-pages-and-slow-drives.md, retired

- A configured root that hangs still blocks; `screenshots` has no --despite-robots; UESP, wiki.gg
  and non-English Wikipedia are not in DOCUMENTED_APIS; no behaviour scenario for closed pages.

### From 2026-12-26-research-library-page-hang-and-url-crash.md, retired

- The page hang was never reproduced and RENDER_LIMIT has no test.

### From 2026-12-27-research-library-asset-colon-on-windows.md, retired

- Not tried against Commons itself, nor `--resume` of a Linux-made entry with such names.

## Orchestration

### From 2026-12-23-many-cheap-agents-and-a-shared-limit.md, retired

- [UNVERIFIED: `room` with real agents on Linux and macOS. CI runs its tests on Linux and Windows,
  but the count was compared with real agents on Windows only.]
- Haiku roles on more than two documents, and whether 8 is the right machine limit.

### From 2026-12-26-a-driver-hands-over-and-one-ledger.md, retired

- [UNVERIFIED: that a session renamed or started as "Main" beside another "Main" is reached by its
  address, and that background commands of the old one do not end with its tab.]
- [UNVERIFIED: that a session's `total_cost_usd` includes its subagents' cost.]
- [UNVERIFIED: the address `driver` prints works on Linux.]
- [DEFERRED: a process that stays while the wait on it changes hands (the decision page's listener)
  has no place in the handover.]
- [DEFERRED: Herdr's exit notices still go to the old driver.]
- [DEFERRED: the user wrote three times into the old tab; a sign there, "handed over to X, write
  there", would help.]
- [DEFERRED: a time written from memory was wrong five times in an evening; print the clock where a
  time gets written down.]
- [DEFERRED: `job` lists the old driver's unfinished background commands by id alone; give the
  command or its description.]
- [DEFERRED: `room` and `start` count a session as an expensive agent at work while it only holds a
  background command (a CI watch blocked a start for minutes; `claude agents --json` said busy,
  ListAgents said shell). If the two cannot be told apart from the JSON, say so in the refusal.]
- [DEFERRED: `close` ends a tab and Herdr then tells the starter "exited (exit 1)", which reads like
  a failure.]
- [UNVERIFIED: `total_cost_usd` includes what a session's subagents cost.]
- [UNVERIFIED: the address `driver` prints works on Linux.]
- [DEFERRED: a test that reads `harvest.py`'s `TASK_RE` (and `plans.py`'s `TRANSCRIPT_TASK_RE`)
  against the opening words `sessions.py` writes, and fails when they part. After pull request 2 is
  merged into this branch.]
- Herdr exit notices still go to the old driver; `close` reads like a failure; `room` still counts
  some waiting sessions as expensive.

### From 2026-12-26-the-driver-settles-its-sessions.md, retired

- Live tries still owed: `wait` over a real merge, question and typed words; `close` on a gigabyte
  worktree; `adopt` and `job` after a compaction; all of it on Linux.

### From 2026-12-26-the-orchestration-skill-is-blocked-by-its-audit.md, retired

- [UNVERIFIED: whether `skills add` without `--yes` stops an agent on a high or medium rating.]
- [UNVERIFIED: that this moves Socket's rating, and that Herdr's machine link works through it.]
- [UNVERIFIED: that any of these lowers a rating. The scanner names behaviour, not sentences.]
- herdr-remote's `hc-via-b64` still uses `eval`; read the skills.sh rating of the reworded text.

## Plans

### From 2026-12-26-scan-does-not-know-private-repo-names.md, retired

- `scan` does not know the names of skills that exist only in a private repo.
