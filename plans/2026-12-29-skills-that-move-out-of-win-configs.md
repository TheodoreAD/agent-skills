---
status: in-progress
updated: 2026-12-29
source_repo: ~/plans
source_session: 5f51a623-1d91-46b7-a6a5-44caa2621db9.jsonl
source_moment: 2026-12-29T09:20:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# Skills that move out of win configs

## Context

The setup repo's session, 2026-12-29, under the user's direction that win-configs keeps only configs
(the user: "i agree with your proposal", about moving what does something out of it). win-configs is
private.

- Take `skills/drive-salvage` and its test from win-configs into `skills/backup` or a place of its
  own, by the setup repo's plan about win-configs keeping only configs.
- `scripts/stage-hunks.py` and `scripts/claude-session-extract.py` in win-configs: take them or say
  they can be deleted.
- Tell the head office when something landed, so win-configs removes its copy only after it is
  installed and tried.

## Progress, 2026-12-29

- **`stage-hunks.py`: on `main`**, in `parallel-agents-taudelta/scripts/` (f235683), with
  `tests/unit/test_stage_hunks.py`. Run from the repository path in tests; not yet through an
  installed copy.
- **`claude-session-extract.py`: not taken, and can be deleted.** `session-harvest`'s
  `harvest.py turns` gives a session's requests and answers. Its `dialog` and `commands` modes have
  no replacement; they were used to write one setup log.
- **`drive-salvage`: moved to a private repository, and not published here.** The user said yes to
  that on 2026-12-29, and to deleting the local branch that held the port, so it is gone on purpose.
  Nothing of it is left to do in this repository.
