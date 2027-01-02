---
status: landed
updated: 2027-01-02
source_repo: a private repo of the user's
source_session: 0d201c3f-76f7-4e86-a9e0-577107b2c1b8.jsonl
source_moment: 2027-01-02T13:28:00Z
source_plan:
---

# Crowley's reading view shows no name for the parts of a shown thing

The user, 2027-01-02, on a reading of ten sound clips: "i'm fine with this, but in this reading
format there are no titles for each of the presented options/outcomes, so it's very hard to remember
which was which".

Two causes, both in `skills/plan-conveyor/scripts/`:

1. `take <shown thing>` wrote the card's title as the name of every picture, though
   `sights/<id>.json` holds the names in `parts`.
2. The reading view gave the name only as `alt` and `aria-label`: nothing a person sees.

## What was done

- `take` names each picture by its part, an old version with ", before" (`desk.py`,
  `_picture_name`).
- The reading view shows number, name and Accept or Rework over each picture and clip, and reads the
  verdict from the words kept in the file (`desk_page.py`, `_piece_units`). In a published repo
  without a plans store the words are not kept, so no verdict shows there. A record with the title
  as every name shows numbers alone.
- Question cards: several pictures without captions are named by what they say they show.
- Found by the session that met it, 2027-01-02: `say r-<piece> --state done` on words nobody had
  taken ended nothing, and `wait` handed them over again. `say --state done` is now refused until
  `take` has had them.
- Looked at in Chromium on a made-up desk, dark theme, with sounds and pictures.

Records of other repos that have the fault are not mended from here: the repo that filed this mended
its own, and in any other the view now numbers them.

- [x] `take` writes the parts' names; tests
- [x] The reading view shows name and verdict by each part
- [x] `say --state done` refuses words that nobody took
- [x] Gate (3925 passed), pushed as 0fcd2c2, installed with `apm update -g`; the reading it was seen
      on draws every name and verdict with the installed code
- [x] The session that met it looked at its reading again on 2027-01-02: ten clips, each with
      number, name and verdict. No sound was played in that look.
- Not looked at: a film in the reading view.
- Left as it was: pictures inside the text of a note or a long page show their name only to a screen
  reader, as Markdown does. Name them only if someone asks.

## Migrated to

- How it works: `skills/plan-conveyor/scripts/desk.py` (`_picture_name`, `_faults_in_saying`) and
  `desk_page.py` (`_piece_units`), with their tests.
- Usage: `skills/plan-conveyor/references/decisions.md`.
- Why, and what it costs: the bodies and trailers of the two `Crowley:` commits of 2027-01-02, among
  them that a film in the reading view was never looked at.
- Not migrated: the inline pictures of a text, which nobody asked to have named.
