---
status: idea
updated: 2026-11-28
source_repo: personal/ataraxia
source_session: f32afb1a-06c9-488f-a21c-c02b197c57b6.jsonl
source_moment: 2026-11-28
source_plan:
---

# plan-conveyor's plans.py crashes reading non-ASCII git output on Windows

## Context

`plans.py commit <plan>` crashed on Windows (Python 3.14, PowerShell 7, no `PYTHONUTF8`) when the
plan's `HEAD` version contained box-drawing characters (a text mockup of a UI layout). The `git()`
helper runs `subprocess` in text mode with the locale encoding, cp1252, so the reader thread raised
`UnicodeDecodeError: 'charmap' codec can't decode byte 0x90`, `done.stdout` came back `None`, and
`git()` then failed with `AttributeError: 'NoneType' object has no attribute
'strip'` (plans.py line
1390, via `head_blob` from `classify_change` in `cmd_commit`).

The first commit of the same plan (a new file, no `HEAD` blob) succeeded; the edit commit was the
one that read the old blob back through git and crashed.

## Evidence

- Repro: commit a plan containing `┌──┐` once, edit it, run `plans.py commit <plan> --body ...` in a
  PowerShell session without `PYTHONUTF8=1`.
- Workaround confirmed: `$env:PYTHONUTF8 = '1'` before the call; the same command then committed
  normally.
- Transcript: the session above, the `plans.py commit` call immediately after the user's answers on
  the explore side-panel layout.

## Recommended direction

Pass `encoding="utf-8", errors="replace"` (or read bytes and decode explicitly) in every
`subprocess.run` the script makes, and treat a `None` stdout as a failure with git's stderr shown
rather than an `AttributeError`. A test with a non-ASCII plan under a cp1252 locale would pin it.
