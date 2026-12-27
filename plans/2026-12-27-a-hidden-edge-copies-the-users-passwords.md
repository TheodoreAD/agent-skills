---
status: landed
updated: 2026-12-28
---

# A hidden Edge without its own folder copies the user's browser data into temp

## Context

Found 2026-12-27 while sorting old temporary folders. Of 161 `%TEMP%\HeadlessEdge*` profiles, 7 (6.4
GB) held browsing history from a month before the profile was made, marked by Edge as synced
(`visit_source.source = 0`); one also held bookmarks and 99 saved logins. They are what Edge makes
when an agent starts it with `--headless` and no `--user-data-dir`.

`session-harvest` declares these profiles as "Nothing to keep", and `closing.py` removes a browser
profile without asking. Deleting them is right; the harm is that they appear at all, and lie for
weeks with a password store in them.

## Recommended direction

Say in the instructions agents read that a hidden browser is always given
`--user-data-dir=<a folder in the
scratchpad>`, and preferably a browser that is signed into nothing
(Playwright's Chromium). In `closing.py`, say in the list when such a profile holds saved logins or
synced visits.

## Landed

`users_data` in `skills/session-harvest/scripts/closing.py`: `list`, `apply` and `old` say when a
profile holds saved logins or synced visits, counted and never read; tested in
`tests/unit/test_closing.py`. The research library's own browser is not the source: Playwright gives
each start a profile of its own.

The instruction every session reads belongs to power-user-linux-setup, which owns the home
instructions file; a plan was filed for it (`a-hidden-browser-gets-its-own-profile-folder`).

## Migrated to

- Built in: f88ceee and tests/unit/test_closing.py.
- Still open: nothing.
- Not migrated: the reasoning and rejected alternatives above, read back with `plans.py archive`.
