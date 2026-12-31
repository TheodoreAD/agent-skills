---
status: idea
updated: 2026-12-31
---

# session-bash-audit does not read PowerShell calls

## Context

`skills/session-bash-audit/scripts/audit.py` takes only tool calls named `Bash`. Where the Bash tool
is denied and every command goes through PowerShell, every row of the audit reads zero, and a
session that chained or truncated reads as clean. `harvest.py` had the same blindness and reads both
(`SHELL_TOOLS`). Found by reading the code on 2026-12-31, not by running the audit.

## Open questions

- [NEEDS CLARIFICATION: which rows mean anything for PowerShell; many are about Bash syntax.]
