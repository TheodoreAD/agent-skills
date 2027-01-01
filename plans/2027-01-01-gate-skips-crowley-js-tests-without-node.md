---
status: idea
updated: 2027-01-01
---

# Gate skips crowley js tests without node

## Context

Seen 2027-01-01 on the Windows machine: `inv quality.precommit` skips every test of
`tests/unit/test_desk_logic.py` ("needs node"), since no `node` is on the path there. The gate is
green without one of them having run, the checks of Crowley's two statecharts among them. This runs
them: `uv run --with nodejs-wheel pytest tests/unit/test_desk_logic.py`.

## Open questions

- [NEEDS CLARIFICATION: Node as a development dependency of this repo (`nodejs-wheel`), or installed
  on the machine by win-configs?]

## Recommended direction

Add `nodejs-wheel` to the development dependencies, so that the gate runs the same tests everywhere.
