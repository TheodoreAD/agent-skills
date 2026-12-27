---
status: landed
updated: 2026-12-28
---

# Research library asset colon on windows

Seen on Windows, 2026-12-26: research-library's `library.py asset` fails for a Wikimedia Commons
`File:` page URL. The colon goes into the folder name under `assets/` and Windows refuses it
(`NotADirectoryError`). Wanted: the entry name is made safe for Windows, as `page` entries are.
Probe: run `asset` with any Commons `File:` page URL on Windows. Two failed attempts may have left
nothing behind.

## Landed

`windows_safe` in `skills/research-library/scripts/library.py`, for the entry's name and each
file's, tested in `tests/unit/test_library.py` with a stand-in fetcher, not against Commons. Only
the characters Windows refuses are replaced, so other entries keep their names. An entry made on
Linux with such a character in its name is not found by `--resume` under the new one.

## Migrated to

- Built in: 83065df.
- Still open: plans/2026-12-28-loose-ends-from-retired-plans.md, under research.
- Not migrated: the reasoning and rejected alternatives above, read back with `plans.py archive`.
