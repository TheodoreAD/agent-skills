---
status: landed
updated: 2026-12-27
source_repo: personal/herdr-tsukimori
source_session: 193bffed-7377-44cc-af10-7980cc71a15a.jsonl
source_moment: 2026-12-25T23:05:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# What building the clearing taught about herdr

## Context

For the skill `herdr-mods-taudelta`. Building the clearing in herdr-tsukimori (#124 to #134,
2026-12-25 and 26, Herdr 0.1.21 on Windows) turned up facts that its references do not have. Each
was seen in a running Herdr unless it says otherwise.

**The engine and the API** (`references/api-facts.md`, `references/engine-and-limits.md`)

- An animated WebP given to `image()` is not drawn at all, neither moving nor still. A PNG is.
- What moving things cost, share of one core for the whole window: letters of a font swapped with
  `.frames` on one common beat are cheap (32 lights up to 2%, 60 about 2.6%); `.loop` on `left`
  costs most, since the window is drawn again all the time. Make light pass between things that
  stand still.
- `pane.close` on the last session of a space brings Herdr's own "Close space?"; on any other it
  closes at once.
- After `pane.close`, `space.select`, `tab.select` or `pane.focus` the keyboard is with a terminal,
  seen or not. A mod that wants it back asks again about 80 ms later.
- `TextareaState` tells `submit` for Enter and for Ctrl+Enter alike, and adds a new line both times.
  2,000 letters through `replace()` took 4 ms.
- `image("data/<folder>/x.png")` works for files under the app's own `data/`.
- `spaces()` gives `folder`, which stays when a space is made anew: a good key for what is
  remembered about a project.
- `agents()` gives `since`, when the state last changed. Looking at a finished agent leaves it.
- `shared.json` can hold a key with an empty name, so PowerShell's `ConvertFrom-Json` refuses it
  without `-AsHashTable`. Read it with Python.

**Looking at a mod without a window on the person's screen** (`references/probing-the-live-app.md`)

- A second Herdr with a home of its own can run on a Windows desktop that nobody sees
  (`CreateDesktopW`, `CreateProcessW` with `lpDesktop`). `herdr-app shot`, `do` and `status` work,
  drawing is real, focus and screen stay the person's, and keys can be posted to it from a thread on
  that desktop. The script is `look-in-herdr.py`, attached to the plan
  `2026-12-25-a-clearing-to-work-from.md` of herdr-tsukimori.
- The clipboard is shared between desktops: do not test a paste there.
- `herdr-app check` on a folder of a repository leaves `gpui-kit.d.ts` and `jsconfig.json` in it.
- The same check took 25 ms and then 30 s within minutes while other sessions ran tests. Look at
  that before trusting a deadline of 20 s for a start.

**The way of working**

[PITFALL: a command line in PowerShell ends with the exit code of its last command, so
`gate; git status` reports success for a failed gate. Keep the gate's code in a variable and `exit`
with it. It happened once here, and a pull request said "passed" for some minutes.]

## Open questions

None.

## Recommended direction

Put each into the reference named above it, with its date, after a look at whether Herdr has changed
since.

## Migrated to

- `skills/herdr-mods-taudelta/references/api-facts.md`, `engine-and-limits.md`,
  `probing-the-live-app.md` and `deploying-and-verifying.md`: every lesson under its subject.
- Not migrated: that `herdr-app check` leaves `gpui-kit.d.ts` and `jsconfig.json` behind, which
  `api-facts.md` already said.
