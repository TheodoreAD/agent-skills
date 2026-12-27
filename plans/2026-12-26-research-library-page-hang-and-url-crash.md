---
status: landed
updated: 2026-12-28
---

# Research library page hang and url crash

## Context

Seen 2026-12-26 while saving many pages with `library.py page` on Windows 11.

1. **Hang.** `page --from-list <file>` stopped making progress on one URL
   (`https://www.bu.edu/partisanreview/books/PR1949V16N6/HTML/files/assets/basic-html/page27.html`)
   and never returned; the background task had to be stopped. The same URL fetched on its own right
   after succeeded.
2. **Crash.** A page whose image address contains a space
   (`/images/previews_images/When We Were Brilliant.jpg`, on a BookBrowse interview page) ended the
   whole command with `http.client.InvalidURL`. `--no-images` avoided it.

## Recommended direction

Give every fetch a total time limit so one URL fails and the list goes on. Percent-encode image
addresses, and let a failed image be reported without ending the run. One test each.

## Landed

`within_time`, `wire_url` and the wider `except` clauses in
`skills/research-library/scripts/library.py`, tested in `tests/unit/test_library.py`. Where the hang
sat was not reproduced: the limit covers the HTTP request (headers and body) and the browser render.
`RENDER_LIMIT` has no test.

## Migrated to

- Built in: 43515d4.
- Still open: plans/2026-12-28-loose-ends-from-retired-plans.md, under research.
- Not migrated: the reasoning and rejected alternatives above, read back with `plans.py archive`.
