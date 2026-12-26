---
status: landed
updated: 2026-12-26
source_repo: personal/herdr-tsukimori
source_session: 19c93ef0-7326-4e2a-9826-d76a594a40f1.jsonl
source_moment: 2026-12-22T23:28:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# Pr scribe seal hangs on a long none

## Context

`pr_scribe.py seal` never ends on a valid description, with no output, when the breaking section has
a long `None.` sentence and then `Dismissed candidates:`. Found 2026-12-23: a sentence of about 40
words kept one core busy for over 100 seconds until the run was stopped.

The cause is `NOTHING_BREAKS`, used by `_one_line`:

```python
r"...None\.((?:[ \n](?!\n|- |Dismissed)[^\n]+)*)"
```

`[^\n]+` also matches spaces, so every space can start a new round of the group. When the full match
fails, which dismissed candidates make it do, each word doubles the time. Measured: 16 words 0.013
s, 20 words 0.21 s, 22 words 0.88 s.

Until it is fixed: keep that sentence under about ten words and put the reasons in the dismissals.

## Open questions

None.

## Recommended direction

Let a space start only the first line, and a line break every later one:

```python
r"...None\.((?: [^\n]+)?(?:\n(?!\n|- |Dismissed)[^\n]+)*)"
```

- Tried outside the repo: 500 words fail at once, and the old and the new pattern gave the same
  groups on five endings (nothing, a second line, a bullet, `Dismissed` on the next line, a blank
  line and more).
- One difference to check: the old pattern also refused a bullet or the word "Dismissed" after a
  space in the first line.
- Add a test that seals a `None.` of 60 words with a dismissed candidate.
- Look for the same shape in the script's other patterns.

## Migrated to

The comment at `NOTHING_BREAKS` in `pr_scribe.py` and
`test_a_long_reason_after_none_is_read_at_once` (commit 398d8d6). `GO_RE` was looked at for the same
shape and does not have it.
