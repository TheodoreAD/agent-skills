---
status: landed
updated: 2026-12-31
---

# Library page keeps raw bytes of a pdf from the wayback machine

`library.py page <url of a PDF>` that falls back to a Wayback Machine snapshot (the publisher
refused the direct request) kept the PDF's raw bytes, decoded as text, in both page.html and
page.txt, with no page.pdf. It printed success with "11474 lines of text". The bytes are damaged:
pypdf reads 10 lines. Seen 2026-12-31 with an eScholarship paper. A PDF from a snapshot should be
handled as a PDF (kept as bytes, text extracted), or fail.

## Migrated to

- `archive_copy` and `is_pdf` in `skills/research-library/scripts/library.py`, with its test.
