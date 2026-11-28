---
status: idea
updated: 2026-11-28
source_repo: personal/nexus
source_session: 9faef8b3-ebf2-443f-a078-6a1c486fb3ea.jsonl
source_moment: 2026-11-28 # afternoon; commit 5f58ae9 in nexus
source_plan: # blank: reports a fact
---

# `plans.py scan --mode staged` crashes on a diff that isn't cp1252

## Context

On Windows (PowerShell 7, Python 3.14, no `PYTHONUTF8`),
`python3 ~/.agents/skills/plan-conveyor/scripts/plans.py scan --mode staged` crashed in nexus when
the staged diff contained Romanian diacritics (`Ținte`, `ăî`, `„ghilimele”` in a test fixture):

- `subprocess`'s reader thread raised `UnicodeDecodeError: 'charmap' codec can't decode byte 0x9d`,
  because `git()` (around line 1390) runs git in text mode with the locale encoding, cp1252.
- `done.stdout` was then `None`, and `done.stdout.strip()` raised
  `AttributeError: 'NoneType' object has no attribute 'strip'` from `scan_targets` (around line
  3679).

The scan reports nothing and exits non-zero. A caller that chains the scan and the commit with `;`
rather than `&&` commits unscanned, which is what happened. It was caught afterwards:
`PYTHONUTF8=1 plans.py scan --mode history` was clean.

## Evidence

- nexus commit `5f58ae9`, its test fixture `tests/test_intake_ledger.py` (diacritics in strings).
- With `PYTHONUTF8=1`, `--mode tree` and `--mode history` both ran and were clean.

## Open questions

[UNVERIFIED: whether other `git()` call sites (commit, push scan) hit the same decode without
`PYTHONUTF8`.]

## Recommended direction

Run git with `encoding="utf-8", errors="replace"` in `git()`, and treat a `None` stdout as an error
with a message, never as an empty diff. Add a test with a non-ASCII staged diff under a cp1252
locale (or `PYTHONUTF8=0` forced).
