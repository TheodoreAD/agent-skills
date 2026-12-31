# Deploying a mod and looking at it

## What a deploy does and does not do

- **Own mod files are copied over** the installed ones. A changed file takes effect as it is
  written: Herdr reloads the mod, and a mod that was running is replaced by a fresh instance.
- **Files a mod no longer has stay installed.** A deploy only adds and updates. After a port that
  deleted helpers, the old files sit in the installed folder, harmless, until someone deletes them
  (`session_data.py` and friends stayed behind after the Python was removed). Delete them by hand
  after checking the mod's own manifest no longer names them.
- **A mod the layout no longer names stays installed**, and so does its `data/` folder and its entry
  in `seen.json`. Remove all three when retiring one.
- **A layout is seeded, not owned**: a person rearranges it in the app, so a deploy never overwrites
  an existing one. A machine that already has `layouts/<name>.json` keeps naming the old mods. To
  take the repo's, keep a copy outside the config folder, delete the file, deploy, switch to the
  layout (`herdr-app do layout.switch '{"name":"estro"}'`). Restoring the copy puts the old
  arrangement back while the old mods are still installed.
- **A deploy is not atomic across files.** A mod whose files change together can show an error for a
  moment between the first and the last write; look at `herdr-app status` again after ten seconds
  before believing it.
- **Herdr reloads a mod at every changed file.** Copying a mod of fifty files into a running app
  reloads it many times, and a reload in the middle can leave it dead: the panel stays at its first
  message, `herdr-app status` has no error, and the app's log says "a reload stranded script tasks
  that will never settle". Rewriting one file once, when all are in place, brought it back. So after
  a deploy, look at the panel and not only at `errors`. (2026-12-23.)

## The gate before it

**In PowerShell a command line ends with the exit code of its last command**, so `gate; git status`
reports success for a failed gate. Keep the gate's code and end with it
(`<gate>; $code = $LASTEXITCODE; git status; exit $code`). It happened once, and a pull request said
"passed" for some minutes (2026-12-26).

## The order to look in

1. **`herdr-app status`**: the layout is the one you meant, `errors` is empty, `overlays` is empty.
2. **A picture of the whole window**, then of the part you changed. Read what is drawn: the lists,
   the bar, the panel. A panel that says "Reading…" after twenty seconds is not loading: that is the
   engine's time limit until shown otherwise (`engine-and-limits.md`).
3. **Each mod's own command** (`herdr-app do <mod>.<command>`), with its tab brought up first. Close
   any overlay it opens.
4. **Data written**: the mod's `data/<mod>` folder has the files it should, at believable sizes (the
   panel's cache for a 20 MB transcript was 1.1 MB), and they update.
5. **Idle cost**: per-thread CPU of `herdr-app` over ten seconds with nothing happening. A poll that
   parses on every tick shows here.
6. **What a person must do**: drag, hover, resize, keys. Write these as a numbered list of what to
   look at and what each should do, for the user, because nothing above can drive them.

## When something is wrong

- Reproduce it with a number: which step, what was seen.
- **Fix forward, and with a test.** Write the case that fails without the fix (a fake clock for a
  stalled parse, a view test for a menu in the wrong place), then the fix, then deploy and look
  again. A defect fixed without a test comes back.
- If the cause is something the engine or API does that this skill does not say, probe it
  (`probing-the-live-app.md`) and add the finding, with the date and the measurement, to the skill.
- Do not revert a deploy to look better: the old state is in git, and the user asked for the new
  one.

## Retiring what a port replaced

When a rewritten mod replaces an upstream or older one, in the same piece of work: remove it from
the install list, delete its patches and tests and docs that name it, and say in the docs what
replaces it. Then on the machine: delete the installed folder, its data folder and its `seen.json`
entry. Leave the git history as the record; it is the reason the old code does not need to stay.
