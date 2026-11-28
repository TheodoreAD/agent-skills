---
status: idea
updated: 2026-11-28
source_repo: personal/ataraxia
source_session: 68a986ad-1e2d-441a-90a7-f274f9225e03.jsonl
source_moment: 2026-11-28
source_plan:
---

# Windows subprocess decoding crashes

## Context

Two skill scripts crashed on Windows in one session, both reading a subprocess's output in the
locale's encoding (cp1252) rather than UTF-8. The same bug was fixed in ataraxia's own
`tasks/quality.py` that session (invoke's `c.run(..., encoding="utf-8")`).

## Evidence

- **plan-conveyor `scan --mode history`** crashed before pushing ataraxia: `plans.py`,
  `scan_targets` → `git(["log", "--all", "-p"], root)` → line ~1390 `done.stdout.strip()`:
  `AttributeError: 'NoneType' object has no attribute 'strip'`. The repo's history holds binary PNG
  diffs; the decode of `git log -p` output most likely failed in the reader thread, leaving stdout
  None. `scan --mode tree` worked.
- **research-library `package_health.py pypi pytest-xdist`**:
  `UnicodeDecodeError: 'charmap'
  codec can't decode byte 0x8f` in subprocess's `_readerthread`
  (cp1252.py), then `TypeError: the JSON object must be str...` at `transport.github` →
  `json.loads(result.stdout)` (line ~219). Rerun with `PYTHONUTF8=1` worked.

## Open questions

- Do other `subprocess.run(text=True)` calls in these scripts share the bug? Likely: grep both
  skills for `text=True` / `universal_newlines` without `encoding=`.

## Recommended direction

Pass `encoding="utf-8", errors="replace"` (or read bytes and decode) on every subprocess call whose
output is parsed, in both scripts; for `git log -p` over binary diffs, `errors="replace"` or
`--no-binary`/`--text` choices matter. Add a test that runs each against output containing
non-cp1252 bytes.
