---
status: idea
updated: 2026-11-27
source_repo: personal/ataraxia
source_session: 2d85f676-c495-440b-a529-f42dceee14fb.jsonl
source_moment: 2026-11-27, the "Prior art for the flight engine" research subagent
source_plan: plans/2026-11-27-magpie-flight.md
---

# package_health.py crashes on Windows reading gh output

## Context

`skills/research-library/scripts/package_health.py` crashed on Windows while reading `gh` output,
with a `UnicodeDecodeError` from the cp1252 codec. Running it with `PYTHONUTF8=1` set works. A
subprocess call that decodes text without naming an encoding uses the locale's codec, which is
cp1252 on Windows.

## Evidence

- Reported by a research subagent in ataraxia's session `2d85f676-…` on 2026-11-27, while it judged
  pymunk for the Magpie flight plan. Its words: "`package_health.py` crashes on Windows with a
  cp1252 `UnicodeDecodeError` while reading `gh` output; works with `PYTHONUTF8=1`."
- [UNVERIFIED: the exact call site and command. The subagent didn't quote them. Reproduce with
  `python3 ~/.agents/skills/research-library/scripts/package_health.py pypi pymunk` in PowerShell 7
  without `PYTHONUTF8`.]

## Recommended direction

- Pass `encoding="utf-8"` (and probably `errors="replace"`) to every `subprocess.run` /
  `check_output` with `text=True` in the script, rather than relying on the locale. `gh` writes
  UTF-8.
- Add a test that runs the decode path with non-ASCII output, for example a repo description with an
  emoji.
