---
status: idea
updated: 2027-01-01
---

# Crowley undo after a reload

## Context

Undo takes back the last press until a session has read it, but it is gone after a reload, and
Crowley's page reloads itself after an update. Said when the flows of the forms were written
(2027-01-01): it needs the last press kept in the browser.

## Open questions

- [NEEDS CLARIFICATION: does the person miss it? Nothing says so yet.]

## Recommended direction

Keep the last press (its ids and what it sent) in the browser, and show the line on top again after
a reload while any of it is unread.
