---
status: in-progress
updated: 2026-12-28
source_repo: personal/herdr-tsukimori
source_session: 19c93ef0-7326-4e2a-9826-d76a594a40f1.jsonl
source_moment: 2026-12-22T21:19:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# Herdr mods facts from a large scene

## Context

A large animated scene was built as a mod on 2026-12-22 (herdr-tsukimori #72, Herdr 0.1.21). These
facts cost time and are not in the `herdr-mods-taudelta` skill or are only half there. Each was seen
in a running app.

## Facts to add

For `references/api-facts.md`:

- `cx.new(Class, props)` returns an opaque handle with `set_props(props)` and `release()`. Its
  methods cannot be called: a call on it does nothing visible. A parent talks to a child only by
  `set_props`, which runs the child's `update(props)` and draws only the child. The child gets its
  `cx` in `init`, so keep it for timers.
- A module's state is one for all copies of a mod. When a layout shows a mod twice, it is not said
  which copy hears a command: let both listen, and have one shared function drop the second hearing
  within 100 ms.
- `herdr-app do <mod>.<command>` printed nothing for a mod that does not exist, too, so silence is
  no proof that a command arrived. This is against point 5 of the skill's list, which names an
  "unknown command" answer: check it.
- `window()?.visible` is false for a minimized window, so a scene that rests while unseen looks
  frozen in a test window that was started minimized.
- A block hidden with `"hidden": true` in the layout stays loaded in the layout and is swapped with
  `layout.show` and `layout.hide`. `space.select`, `tab.select` and `pane.focus` work while the
  block with the terminals is hidden.

For `references/engine-and-limits.md`:

- Each change of a `.frames()` picture draws the whole window, and changes on the same tick share
  one drawing. Sixteen creatures with a speed each took 19% of a core; the same on multiples of one
  150 ms beat took 4%.
- A thing that moves often goes into a view of its own.

For `references/deploying-and-verifying.md`, a second window that cannot touch the user's:

- Set `HERDR_APP_HOME`, `HC_SESSION` and `XDG_STATE_HOME` to folders and a name of its own, copy the
  settings, mark the welcome as seen, and delete a stale `herdr-app.sock` before starting it again.
  It starts a core of its own: stop that too.
- A changed font under the same family name shows only after a restart.

For `javascript-testing-conventions-taudelta` or the Python one: a test that compares a PNG byte for
byte fails on another system, because zlib differs. Compare the unpacked pixels, and assert on a
bare boolean, since pytest's diff of 114 KB of bytes filled 39,000 log lines.

## Recommended direction

Check the point about `herdr-app do` first, then add each fact to the file named above. No new rule
is needed.

## Also, from the Session panel for four programs (2026-12-23)

- **Herdr reloads a mod at every changed file.** Copying a mod of fifty files into a running app
  reloads it many times, and a reload in the middle can leave it dead: the panel stayed at its first
  message, with no error in `herdr-app status`. The app's log says "a reload stranded script tasks
  that will never settle". Rewriting one file once, when all are in place, brought it back. So after
  a deploy, look at the panel and not only at `errors`.
- **A terminal's folder is the one at the last prompt.** On Windows Herdr adds a hook to
  PowerShell's prompt that sets the process's folder. After `cd there; program` on one line,
  `terminals()` and `focused()` still name the old folder while the program runs. A mod that looks
  something up by folder needs a second sign, such as the terminal's title.
- **`window()?.visible` is false for a minimized window.** A separate test window started minimized
  shows nothing of a mod that pauses then; take that line out of the test copy.

## Migrated to

- `skills/herdr-mods-taudelta/references/api-facts.md` (handles, module state, hidden blocks, minimized windows, the terminal's folder; `herdr-app do` was checked and does answer `unknown command`, so point 5 of SKILL.md stands)
- `skills/herdr-mods-taudelta/references/engine-and-limits.md`, `deploying-and-verifying.md`, `probing-the-live-app.md`
- `skills/herdr-mods-taudelta/references/structure-and-testing.md` (the PNG test fact, kept beside the mods it came from)
