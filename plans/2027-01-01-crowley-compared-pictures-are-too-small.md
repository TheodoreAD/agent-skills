---
status: landed
updated: 2027-01-02
source_repo: ~/plans
source_session: 5f51a623-1d91-46b7-a6a5-44caa2621db9.jsonl
source_moment: 2027-01-01T18:42:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# Crowley compared pictures are too small

## Context

Seen 2027-01-01 on cards 23 (colour themes) and 24 (fonts). The pictures inside the choice boxes are
too small to compare without opening each one. On card 24 a section naming four more fonts stands
above the four choices, so the extras are read first.

## Recommended direction

Let pictures that are compared take the full width of the card, one under another or with a
side-by-side view that steps through them. Put "more by name" below the choices.

## Done

[DECISION: 2027-01-02, large pictures of options take the card's width, landscape ones one under
another and upright ones two abreast; `###` parts follow the choices where options are pictured.
Seen on copies of cards 23 and 24.]

## Migrated to

- `skills/plan-conveyor/references/design-rationale.md`, "Pictures that are compared, and records
  that are answered": how compared pictures are laid out and why; the layout itself is in
  `scripts/desk_page.py` and `desk.css`.
