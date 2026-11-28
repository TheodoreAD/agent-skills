---
status: idea
updated: 2026-11-29
source_repo: personal/ataraxia
source_session: 68a986ad-1e2d-441a-90a7-f274f9225e03.jsonl
source_moment: 2026-11-28
source_plan:
---

# Windows subprocess decoding crashes

## Context

Skill scripts read a subprocess's output in text mode without naming an encoding, so on Windows
(PowerShell 7, Python 3.11 and 3.14, no `PYTHONUTF8`) Python decodes it with the locale's codec,
cp1252. Any byte cp1252 leaves undefined (`0x81`, `0x8d`, `0x8f`, `0x90`, `0x9d`) raises
`UnicodeDecodeError` inside `subprocess`'s `_readerthread`, the thread dies, `stdout` comes back
`None`, and the caller then fails on that `None` rather than on the real cause. `git` and `gh` both
write UTF-8. Two scripts are affected so far, and five sessions in three repos hit it between
2026-11-27 and 2026-11-29. The same bug was fixed in ataraxia's own `tasks/quality.py` on 2026-11-28
(invoke's `c.run(..., encoding="utf-8")`).

`$env:PYTHONUTF8 = '1'` before the call is the confirmed workaround in every report below.

Merged 2026-11-29, during their absorption into this repo, from four plans filed separately for the
same bug: this file, `2026-11-28-plans-py-git-output-decoding-on-windows.md`,
`2026-11-28-scan-staged-crashes-on-non-cp1252-diff.md` and
`2026-11-27-package-health-windows-encoding.md`. Each report's evidence is kept below under its own
script.

## Evidence

### plan-conveyor `plans.py`: the shared `git()` helper

Every report goes through `git()` (around line 1390), which returns `done.stdout.strip()` and raises
`AttributeError: 'NoneType' object has no attribute 'strip'` once the reader thread has died. Four
entry points have been seen to reach it:

- **`scan --mode history`**, before pushing ataraxia (session `68a986ad-…`, 2026-11-28):
  `scan_targets` → `git(["log", "--all", "-p"], root)`. That repo's history holds binary PNG diffs,
  and the decode of the `git log -p` output most likely failed there. `scan --mode tree` worked.
- **`commit <plan>`**, in ataraxia (session `f32afb1a-…`, 2026-11-28, Python 3.14): the plan's
  `HEAD` version held box-drawing characters (a text mockup of a UI layout), and reading it back
  failed with byte `0x90` via `head_blob` from `classify_change` in `cmd_commit`. The plan's first
  commit, a new file with no `HEAD` blob, succeeded; the edit commit was the one that read the old
  blob back and crashed. Repro: commit a plan containing `┌──┐` once, edit it, then run
  `plans.py commit <plan> --body ...` without `PYTHONUTF8=1`. The transcript moment is the
  `plans.py commit` call immediately after the user's answers on the explore side-panel layout.
- **`scan --mode staged`**, in nexus (session `9faef8b3-…`, 2026-11-28 afternoon, Python 3.14): the
  staged diff held Romanian diacritics (`Ținte`, `ăî`, `„ghilimele”`) in the test fixture
  `tests/test_intake_ledger.py`, and the decode failed on byte `0x9d` in `scan_targets` (around line
  3679). The scan reported nothing and exited non-zero. The caller had chained the scan and the
  commit with `;` rather than `&&`, so nexus commit `5f58ae9` went in unscanned. It was caught
  afterwards: with `PYTHONUTF8=1`, `--mode tree` and `--mode history` both ran clean.
- **`scan --mode staged`**, in agent-skills itself (2026-11-29, Python 3.11): staging these very
  plans failed on byte `0x90`, the same `git(["diff", "--cached"])` path. The rerun with
  `PYTHONUTF8=1` was clean.

[PITFALL: **a crashed scan must never read as a clean one.** In nexus a `;` chain committed
unscanned because the scan's failure was a traceback rather than a refusal. Whatever the fix, a
`None` stdout must be an error that names git's stderr, never an empty diff.]

### research-library `package_health.py`: `gh` output

- **`package_health.py pypi pytest-xdist`** (session `68a986ad-…`, 2026-11-28):
  `UnicodeDecodeError: 'charmap' codec can't decode byte 0x8f` in `_readerthread` (cp1252.py), then
  `TypeError: the JSON object must be str...` at `transport.github` → `json.loads(result.stdout)`
  (around line 219). The rerun with `PYTHONUTF8=1` worked.
- **Judging pymunk** for ataraxia's Magpie flight plan (session `2d85f676-…`, 2026-11-27, in the
  "Prior art for the flight engine" research subagent). The subagent's words: "`package_health.py`
  crashes on Windows with a cp1252 `UnicodeDecodeError` while reading `gh` output; works with
  `PYTHONUTF8=1`." That filing's `source_plan` is ataraxia's `plans/2026-11-27-magpie-flight.md`,
  which owns the decision the tool was serving, not this fix.

That report left the call site open; the pytest-xdist report above names it as `transport.github`.
Reproduce the pymunk case with
`python3 ~/.agents/skills/research-library/scripts/package_health.py
pypi pymunk` in PowerShell 7
without `PYTHONUTF8`.

## Open questions

[NEEDS CLARIFICATION: which other `subprocess.run(text=True)` / `check_output` /
`universal_newlines` calls without `encoding=` share the bug, in these two scripts and across every
other skill's `scripts/`. A grep answers it. The fix should cover all of them, not only the four
call sites seen to crash.]

[UNVERIFIED: whether `push`'s outgoing-commit scan and `sync`'s merge read hit the same decode. They
go through the same `git()` helper, so very likely, but neither has been seen to crash.]

## Recommended direction

- Pass `encoding="utf-8", errors="replace"` on every subprocess call whose output is parsed, or read
  bytes and decode explicitly, in both scripts and in any other skill script the grep finds. For
  `git log -p` over binary diffs, `errors="replace"` matters, and so does choosing between
  `--no-binary` and `--text`.
- In `plans.py`'s `git()`, treat a `None` stdout as a failure that shows git's stderr, never as an
  empty result. This holds above all for `scan`, per the pitfall above.
- Add tests that pin it under a cp1252 locale, or with `PYTHONUTF8=0` forced: a staged diff with
  non-ASCII text, a plan whose `HEAD` blob is non-ASCII, and `gh` output containing non-ASCII (a
  repo description with an emoji, say).
