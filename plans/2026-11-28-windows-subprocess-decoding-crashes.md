---
status: landed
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
script. Two more filings for the same bug, made while the fix was being written, were merged in
later the same day: `2026-11-29-plan-conveyor-history-scan-crashes-on-windows.md` and
`2026-11-29-package-health-windows-encoding.md`.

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
- **`scan --mode history`**, in ataraxia again (session `e81476a9-…`, 2026-11-29, Python 3.14, "just
  before pushing the star map merge to ataraxia's main"): the same `AttributeError` at line 1390.
  The history held 22 outgoing commits on top of a long history, including binary PNGs and a
  regenerated compiled ink JSON. `scan --mode tree` worked, so **the push went out checked by
  `--mode tree` only**. On a machine with no private terms, that misses a secret added and removed
  again on the way. That filing asked why `stdout` is None with `returncode == 0`. The answer is the
  reader thread: when its decode raises, the thread dies, `stdout` stays None, and the exit code is
  git's own 0.

[PITFALL: **a crashed scan must never read as a clean one.** In nexus a `;` chain committed
unscanned because the scan's failure was a traceback rather than a refusal. In ataraxia the
fallback, `--mode tree`, was the wrong gate for a push. Whatever the fix, a `None` stdout must be an
error that names git's stderr, never an empty diff.]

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
- **Judging audio packages** (pyfxr, soundfile, pyminiaudio) in ataraxia (session `615730b7-…`,
  2026-11-29, a research subagent): "`package_health.py` crashes on Windows with a cp1252
  `UnicodeDecodeError` reading `gh` output; it runs fine under `python -X utf8`." Not reproduced by
  hand in that session.

That report left the call site open; the pytest-xdist report above names it as `transport.github`.
Reproduce the pymunk case with
`python3 ~/.agents/skills/research-library/scripts/package_health.py
pypi pymunk` in PowerShell 7
without `PYTHONUTF8`.

## Open questions

Which other calls share the bug was answered by a gate rather than a grep, 2026-11-29: 14 text-mode
subprocess calls and 2 `write_text` calls without an encoding, across 8 of the 16 shipped scripts.
All of them were fixed, not only the four call sites seen to crash.

Push and sync were unverified when filed. Both now have tests with non-cp1252 content, below.

## Design

The user asked for a more serious fix than patching call sites (2026-11-29: "the utf8 problem on
windows needs some more serious fix, even with powershell 7 around it seems to hit us"). The bug has
two halves, and PowerShell 7 can fix neither, because Python takes both from the Windows ANSI code
page rather than from the shell:

- **Input.** `locale.getpreferredencoding()` is cp1252, and it is the default for a text-mode
  subprocess and for `open()` without an encoding.
- **Output.** A pipe's stdout and stderr are cp1252 too, unless the harness exports
  `PYTHONIOENCODING` (Claude Code here sets `utf-8:surrogateescape`, which is why this session's own
  output looked fine). Probed 2026-11-29 with that variable removed: `print('→')` raised
  `UnicodeEncodeError`, and `package_health.py` printed every `—` as `�`, since PowerShell 7 reads
  the pipe as UTF-8.

### 1. Every text decode and encode names UTF-8

Every text-mode subprocess call passes `encoding="utf-8", errors="replace"`, and every file open
names `encoding=`. `tests/unit/test_script_encoding.py` refuses the shape in all
`skills/*/scripts/*.py`, so the next script cannot reintroduce it.

[DECISION: explicit per call, enforced by an AST gate, rather than Python's UTF-8 mode
(`PYTHONUTF8=1`, or re-executing under `-X utf8`). UTF-8 mode changes the default encoding but keeps
`errors="strict"`, so a diff of a file that is not valid UTF-8 still raises; the tests stage `0xe9`
alone to prove it. Re-executing would also double every script's start-up, and on Windows `os.execv`
returns to the shell before the child finishes. The gate gives the same coverage, with no cost at
run time.]

### 2. A scan that could not read git refuses

`plans.py`'s new `git_for_scan` raises instead of returning `""` when git fails or times out. It is
used by `scan` in all three modes and by the push scan, which prints `REFUSED` and publishes
nothing. The scan's timeout rises from 15s to `PUSH_TIMEOUT` (120s), because a `--mode history` scan
of a large repo timing out would otherwise go from "silently clean" to "refused" too often.

### 3. Every script prints UTF-8

Each script's `if __name__ == "__main__":` guard reconfigures `sys.stdout` and `sys.stderr` to
`encoding="utf-8", errors="replace"`, the same placement as the existing SIGPIPE disposition.
`herdr-remote.py`'s stdout-only version inside `main()` gave way to the shared block. The gate
requires both streams in every guard, and a behavioural test runs `pitch.py` with
`PYTHONIOENCODING=cp1252` and a `→` in its input. That works on any OS, so CI checks it too.

A machine-wide `PYTHONUTF8=1` would back this up for Python outside this repo, such as other repos'
own `tasks/`; ataraxia fixed its `tasks/quality.py` by hand on 2026-11-28. That belongs in
win-configs, and was filed there on 2026-11-29 as `2026-11-29-python-utf8-mode-machine-wide.md`, not
done from here.

## Files touched

- `skills/plan-conveyor/scripts/plans.py`: `git()`, `_run_push`, `run_git`, `git_for_scan`,
  `scan_targets`, `_push_one`, and the main guard.
- `skills/research-library/scripts/package_health.py` and `library.py`,
  `skills/session-harvest/scripts/harvest.py`, `skills/session-bash-audit/scripts/audit.py`,
  `skills/skill-fitness/scripts/fitness.py`, `skills/release-herald/scripts/herald.py` and
  `skills/repo-pitch/scripts/pitch.py`: subprocess and file encodings.
- The main guard of all 16 shipped scripts.
- `tests/unit/test_script_encoding.py` (new), plus cases in `tests/unit/test_plan_store.py` and
  `tests/unit/test_plan_sync.py`.

## Verification

Run on Windows 11, Python 3.11, with `PYTHONUTF8` unset, so the locale was cp1252:

- `test_a_staged_diff_no_code_page_can_decode_is_still_scanned` passes. With the two encoding lines
  removed from `git()` it fails with the original `UnicodeDecodeError ... byte 0x90`.
- `test_a_scan_that_cannot_read_git_refuses_rather_than_reporting_clean` and
  `test_a_push_whose_scan_cannot_read_git_publishes_nothing` pass.
- `test_push_reads_an_outgoing_range_no_code_page_can_decode` and
  `test_a_plan_no_code_page_can_decode_syncs_and_merges` pass.
- `test_a_script_prints_a_character_its_console_cannot_encode` passes. The `HEAD` copy of `pitch.py`
  crashes on the same input with `UnicodeEncodeError: ... '→'`.
- Original repros, run for real with both `PYTHONUTF8` and `PYTHONIOENCODING` removed:
  - `package_health.py pypi pytest-xdist` completed.
  - `plans.py scan --mode history` over this repo and over the plans store completed with 0 hits.
- `uv run inv quality.precommit` passes.

The original repros, rerun 2026-11-29 in the repos where they happened, after
`npx skills update -g`, against the installed copy, with both `PYTHONUTF8` and `PYTHONIOENCODING`
unset:

- **ataraxia:** `plans.py scan --mode history` covered 465 commits, PNG history included, with 0
  hits and exit 0.
- **nexus:** `plans.py scan --mode history`, whose history includes `5f58ae9` and its diacritics
  fixture, gave 0 hits and exit 0. The staged form cannot be rerun there without staging into nexus,
  so the history scan, which reads the same bytes, stands in for it.
- **`package_health.py`:** `pypi pymunk` and `pypi soundfile` (the 11-27 and 11-29 reports)
  completed. The em dash in the output now arrives as `—` rather than `�`.
- **The `commit` crash:** a probe called `head_blob` on a temporary repo whose `HEAD` holds `┌──┐`.
  The installed copy returned the blob, and the pre-fix copy (`7d3f552`) reproduced the original
  crash exactly: `UnicodeDecodeError ... byte 0x90`, then
  `'NoneType' object has no attribute 'strip'`.

## Migrated to

- **The rule and why UTF-8 mode is not enough**: the module docstring of
  `tests/unit/test_script_encoding.py`, which is the gate that enforces it. The rejected
  alternatives (`PYTHONUTF8=1`, re-executing under `-X utf8`) are also in the `Rejected:` trailer of
  commit `b1b169e`.
- **The PITFALL that a crashed scan must never read as clean**: the docstring of `git_for_scan` in
  `skills/plan-conveyor/scripts/plans.py`.
- **Why `git()` names its encoding**: the docstring of `git()` in the same file.
- **The output half and why the main guard reconfigures both streams**: the comment in every shipped
  script's `__main__` guard, and the body of commit `da99530`.
- **Per-call-site evidence** (the bytes, sessions and repos): the docstrings of the regression tests
  in `tests/unit/test_plan_store.py`, `tests/unit/test_plan_sync.py` and
  `tests/unit/test_script_encoding.py`, and the bodies of commits `b1b169e`, `da99530` and
  `5c8467c`.
- **The machine-wide backstop**: filed for win-configs as
  `2026-11-29-python-utf8-mode-machine-wide.md`.

Deliberately not migrated: the transcript ids and the merged-away filenames. They are provenance for
this file only, and `plans.py archive --file 2026-11-28-windows-subprocess-decoding-crashes.md`
reads them back.
