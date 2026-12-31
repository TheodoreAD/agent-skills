---
status: in-progress
created: 2026-12-31
---

# Crowley reads notes

## Purpose

What is read on Crowley is a note itself, a Markdown file with a `## In short` section, and no
longer a second copy written for the page. Built 2026-12-31. How it behaves is in
`skills/plan-conveyor/references/decisions.md`, "On the page"; the code is
`skills/plan-conveyor/scripts/desk_notes.py` and its callers.

## Where it stands

Pushed up to `e96d93b` with CI green on Linux and Windows, installed, and Crowley restarted on this
machine (2026-12-31). Both `notes.*` keys are set here, the notes of the listed places count as
read, and no note has been written to. A first `config set` of the keys wrote them flat; `e96d93b`
fixed that.

A `crowley.py wait` that was started before the install runs the old code until its session starts
it again, and what it redraws may leave the notes out until the next redraw by the new code.

## Decisions taken while building

- `read:` is one flat text, `read: <day> <mark of the short view>`, so that a tool which types
  frontmatter fields reads it as text. Undo: `_mark_note` in `desk_listen.py` and the parse in
  `desk_notes.py`.
- More places than a project's `docs/` come from the config keys `notes.places_file` and
  `notes.root_file`, so this repo names no other tool.
- A listed folder under no projects root gets a desk of its own with notes only; it needs no plan
  route.
- `crowley.py reading` refuses and says to write a note.
- Words sent on a note are not written into it.
- The page offers no "link" choice on a note: its links are read from its text.

## Not done

- A numbered piece is hidden only by a note with that alias in the same place. A study moved to
  another place leaves its old piece listed until the file is deleted.
- Links from a note in one place to a note in another are not followed.
- Words asked on a note reach whoever waits on that project; nobody is opened for them when no
  session is there.

## Found while building, not fixed

- `plans.py config set <table>.<key>` for a table that is not in `CONFIG_TABLES` writes a flat
  quoted key that nothing reads, and says it was added; `crowley.voice` is one. It should write the
  table or refuse.
- `plans.py absorb --only <file>` given several times takes only the last, without a word.
