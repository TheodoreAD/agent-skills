---
status: idea
updated: 2026-12-31
source_repo: ~/plans
source_session: 5f51a623-1d91-46b7-a6a5-44caa2621db9.jsonl
source_moment: 2026-12-31T03:52:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# Crowley show refuses gif and webp

## Context

`crowley.py show --file x.gif` stops with "is no PNG, so nobody can tell whether its ground is dark", though a question's extras take `.gif` and `.webp`. A moving PNG (Pillow `save("x.png", save_all=True, ...)`) is taken and shown. Seen 2026-12-31 from the game's sessions. Nothing waits.

## Recommended direction

`show` reads the first frame of a `.gif` or `.webp` for the dark check; failing that, its message names the moving PNG as the way.
