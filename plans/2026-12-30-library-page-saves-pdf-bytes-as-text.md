---
status: landed
updated: 2026-12-30
---

# `library.py page` saved a PDF as its raw bytes under page.txt

## Found

2026-12-30, saving a paper's PDF with `page --from-list`. The entry's `page.txt` begins with
`%PDF-1.7` and holds the binary objects (NUL bytes), not the extracted text, and the run reported it
as saved. Other PDFs saved the same day extracted fine.

## Why it matters

The entry counts as held and as read text, but a search of it finds nothing, so a reader concludes
the paper does not say what was looked for.

## Next step

Reproduce on that entry, then make a failed text extraction fail or be marked, as an unreadable page
is.

## Migrated to

- `archive_copy` and `is_pdf` in `skills/research-library/scripts/library.py`: the archive route was
  the way raw bytes reached `page.txt`. An entry saved that way earlier stays damaged until it is
  fetched again.
