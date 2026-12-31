---
status: landed
updated: 2026-12-31
---

# Closing answer does not take an item inside a listed worktree folder

`closing.py list` shows a worktree folder one level deeper (`worktree/.cache/walls`, then `sheets/`
indented under it), but `closing.py answer` refused every name tried for the inner item
(`walls/sheets/*`, `worktree/.cache/walls/sheets`, `.cache/walls/sheets/`) with "nothing is called
...". The workaround was to move the item to the scratch folder and answer for it there. The
`answer` help does not say how an item is named. Seen 2026-12-31.

## Migrated to

- `holding` and the module help in `skills/session-harvest/scripts/closing.py`. Not built: answering
  for a part of an entry, since removal acts on whole entries.
