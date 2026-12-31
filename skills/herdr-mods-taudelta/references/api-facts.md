# Herdr's API: the facts the manual does not state, and the traps in the ones it does

The signatures are in `~/.config/herdr-app/AGENTS.md` and the type files the app ships
(`herdr.d.ts`, `gpui-kit.d.ts`). Copy those into the repo and type-check against them; never retype
the API by hand. What follows was learned by using it, 2026-12-21, on Windows with a WSL distro;
macOS behaviour is from the manual only.

## Running programs

- **`exec(command, args, { cwd, on, timeout })`** runs the program with the user's real environment.
  **No stdin.** Output is cut at 8 MiB, **silently, with exit code 0**. The timeout defaults to 30 s
  and caps at 10 min. It **rejects** when the program cannot start, and resolves with a non-zero
  `code` when it ran and failed: handle both. `on` runs it on another machine through herdr-core.
- **`hc(args)`** runs herdr-core's CLI (`--json` for machine output). Prefer it over
  `exec("hc", …)`.
- **A PowerShell one-liner is the portable stat, list and read-from-offset on Windows**
  (`powershell.exe -NoProfile -NonInteractive -Command …`, 125 to 740 ms a call). Its traps, each of
  which broke a probe: set `[Console]::OutputEncoding` to UTF-8 without a BOM; double a single quote
  inside a single-quoted string; open a file being written with share mode `ReadWrite,Delete`; use
  `Test-Path`/`Exists` rather than catching; check an extension with `$_.Extension -ieq '.jsonl'`
  after the wildcard, since PowerShell 5.1 matches `-Filter`/`-Include` against 8.3 short names too
  (`*.jsonl` returned 83 files for 41 transcripts, the other 42 being `.meta.json`); and resume a
  read at a **line boundary**, since a byte offset can land inside a multi-byte character. On Linux
  and macOS `stat`, `tail -c +N` and `ps` do the same jobs. A process table is
  `ps -axo pid=,ppid=,lstart=`; the process module gives no pid.
- **A mod has no pid, no ppid and no start time** (`process` offers `run`, `exit`, `nextTick`,
  `platform`, `arch`). A terminal's pid comes from `hc get <terminal> --json`; `hc ls` does not
  carry it. Everything else about the process tree comes from the process table above.
- **`exec` does not block the UI**; the script thread is free while it runs, which is why a pause
  can be a cheap host call.

## Files

- **`readTextFile(path, { on })`**: UTF-8, **1 MiB at most**, `null` when absent, off the UI thread.
- **`writeTextFile(path, text, expected)`**: a compare-and-swap: it writes only if the file still
  holds `expected` (`null` creates). A stale value rejects.
- **`fs/promises`** reads anywhere under the home folder and **writes only under
  `~/.config/herdr-app`**; a `capabilities.fs.write` list in `mod.json` was not honoured when tried,
  so do not rely on it to widen that. A 20 MB `readFile` stalls the script's timer for about 0.25 s,
  which is the half-second limit's neighbour (`engine-and-limits.md`). `readdir` gives names only;
  there is no `stat`.
- **`appHome()`** is that folder, **`home()`** the user's, **`checking()`** true while
  `herdr-app check` loads the mod. A mod's own data folder is `appHome()/data/<mod>`; the app
  creates it.

## Overlays

- `openOverlay({ mod, kind, width, height, at, props })`. **`popup` opens at the pointer unless `at`
  is given**, `dialog` is centered and dims the window, `window` stays until closed. `at` is in
  window pixels.
- **A mod knows where its own elements are only from pointer events** (`event.bounds`), and the
  width of one element from `on_size_change`. `window()` has no size. So an anchored popup needs the
  pointer to have crossed its anchor first; a menu opened from the keyboard falls back to a centered
  dialog. Found 2026-12-21: `herdr-app do <mod>.overflow` put a popup far from its bar.
- **`mod.open --name X` toggles** a mod's own overlay. `overlay.close` closes the top dialog or
  popup. `herdr-app status` lists open overlays under `overlays`.
- **Deleting a mod's folder while its overlay is open leaves the overlay in `status`** and an error
  ("reloading …: does not exist") that survives restarts of the mod. Clear it by recreating a
  minimal folder with a `mod.json` and a no-op view, toggling the overlay closed, and deleting it
  again.

## Commands

- A mod's commands are `<mod>.<command>`, declared in `mod.json` `palette` for the palette and read
  in the mod with `await nextCommand()` in a loop. `herdr-app commands` lists the built-ins only.
- **They exist while the mod is mounted.** A mod that lives in one tab of a stack (the right panel's
  Files, Changes, Session…) answers "unknown command" while another tab is active. To test one,
  bring its tab up first (`herdr-app do tsukimori-toolbar.button:session` does that in this setup).
- A command handler that throws must not end the loop: wrap each call in `try`/`catch`.
- **`ok` from `herdr-app do` says that the mod is loaded, not that the command did anything**
  (2026-12-23). A mod that does not exist is answered `unknown command` with exit code 1 (checked
  2026-12-31), but PowerShell does not wait for `herdr-app`, so run it through Python's `subprocess`
  where the answer matters; from PowerShell it can look like silence.
- **A command goes only to a view on screen.** To tell something to a view that is just coming up,
  leave a shared value with the time in it, and let the view's own timer carry it out and forget it.
- **A block of width 0 counts as on screen**: it gets its mod's commands and draws nothing.
- **A module's state is one for all copies of a mod.** When a layout shows a mod twice, nothing says
  which copy hears a command: let both listen, and have one shared function drop the second hearing
  within 100 ms.

## Views, children and layout

Seen in the running app, 2026-12-22 and 23 (app 0.1.21, Windows).

- **`cx.new(Class, props)` returns an opaque handle with `set_props(props)` and `release()`.** The
  child's methods cannot be called: a call on the handle does nothing visible. A parent talks to a
  child only by `set_props`, which runs the child's `update(props)` and draws only the child. The
  child gets its `cx` in `init`, so keep it there for timers.
- **A block with `"hidden": true` in the layout stays loaded** and is swapped with `layout.show` and
  `layout.hide`. `space.select`, `tab.select` and `pane.focus` work while the block with the
  terminals is hidden.
- **`layout.show` of a panel that opens for the first time chooses its own tab a moment later**, and
  undoes a `layout.select` sent right after it. Wait about 1.5 s, or look again.
- **`scroll_to_item` scrolls no further than it must**: an item taller than the area shows its end,
  and a second request a frame later shows its start. Asked before the content has loaded, it moves
  only as far as there is content, so ask again when it is there.
- **What a panel has read and which rows are open are two things.** Clearing the first and keeping
  the second left a panel on "Reading…" for good.
- **`window()?.visible` is false for a minimized window.** A scene that rests while unseen looks
  frozen in a test window that was started minimized; take that line out of the test copy.
- **A terminal's folder is the one at the last prompt.** On Windows Herdr hooks PowerShell's prompt
  to set the process's folder, so after `cd there; program` on one line `terminals()` and
  `focused()` still name the old folder while the program runs. A mod that looks something up by
  folder needs a second sign, such as the terminal's title.

## Shared state, layouts, settings

- `setShared(key, value)` and `shared(key)` pass JSON between mods and survive a reload, and setting
  one draws its readers again. **What one mod tells another through shared state can only be checked
  in the app.**
- **`shared(key)` answers `null` for a value nobody set**, not `undefined` (the type says only
  `unknown`), so `=== undefined` is never true. A stand-in for tests answers `null` too, or it hides
  exactly this. (Running app, 2026-12-23.)
- **`localStorage` is kept for each mod and each set of props.** Two blocks of one mod with
  different `props` do not see each other's values, and nothing says so: the read is just empty.
  What two views of a mod both need goes through `shared`/`setShared`. (2026-12-23; the manual has
  it in half a line, "shared by mod and props".)
- A layout is JSON (`layouts/<name>.json`) naming mods and the views and props each gets.
  `herdr-app do layout.switch '{"name":"estro"}'` switches. `layouts()` lists them.
- Settings declared in `mod.json` arrive in the mod's `props()` or `settings()`; validate them with
  a pure function that takes the raw object and returns a complete, typed one.

## `herdr-app` for working on a mod

- **`herdr-app check <mod folder>`** loads the mod and runs `init` for real, so anything with a side
  effect in `init` (a timer, an exec, a file write) must be behind `if (checking()) return`. It
  cannot run async code. It prints "check passed" or the error with a position. **It writes
  `gpui-kit.d.ts` and `jsconfig.json` into the mod folder (and sometimes `views/`); delete them and
  never commit them.** The running app writes the same two files whenever it reloads a mod (found
  2026-12-21: deleting a mod's old helpers made the app put them straight back), so a clean
  installed folder is not a goal. Keep them out of the repo and leave the installed ones alone:
  check a deployed copy, never the source folder.
- **On Windows `herdr-app check` now and then gives no answer**, and its process can take minutes to
  go after a kill (3 of about 60 runs on 2026-12-22; the cause was not found, and the same check
  passes when started again). It normally answers in about a second. A test that runs it waits 30 s
  and starts it again, and sends its output to a file (a pipe stays open until the dead process is
  gone). It asks again for one answer only, `interrupted`, which a busy machine gives any mod
  (`engine-and-limits.md`); every other answer, good or bad, stands.
- **A busy machine can take far longer than that**: one check took 25 ms and then 30 s within
  minutes while other sessions ran tests (2026-12-25). A deadline of 20 s for starting the app or a
  check is not safe there.
- **From PowerShell, neither `$LASTEXITCODE` nor a timing of `herdr-app check` means anything.**
  `herdr-app.exe` is a windowed program, so PowerShell does not wait for it. Run it through Python's
  `subprocess`, with a timeout and the output in a file.
- **`herdr-app status`** prints JSON: the active layout, the focused space, tab and pane,
  `overlays`, and `errors`. Read `errors` after every change to a mod; a syntax error in a reloaded
  file appears there with its line and column, and the old copy keeps running.
- **`herdr-app do <command> '<json args>'`** runs any command, built-in or a mod's. On PowerShell,
  single-quote the JSON.
- **Herdr reloads a mod when its files are written.** Writing an installed file is a deploy; the new
  instance starts and the old one is dropped (its stuck tasks are reported in the app's log as "a
  reload stranded script tasks that will never settle").
- `herdr-app` writes `seen.json` (every mod name it has loaded) and creates `data/<mod>` folders. A
  probe leaves entries in both.

## Sessions, keyboard and text fields

Seen while building a full-window scene, 2026-12-25 and 26 (app 0.1.21, Windows).

- **`spaces()[i].folder`** (where the space's new terminals start) stays the same when a space is
  made anew, so it is a good key for what a mod remembers about a project; `id` is not.
- **`agents()[i].since`** is when the agent's state last changed. Looking at a finished agent leaves
  it, though its `status` goes from `done` to `idle`.
- **`pane.close` on the last session of a space brings Herdr's own "Close space?"**; on any other it
  closes at once.
- **After `pane.close`, `space.select`, `tab.select` or `pane.focus` the keyboard is with a
  terminal**, seen or not: keys meant for a scene that covers it then reach that terminal. A mod
  that wants the keyboard back focuses its handle at once and again about 80 ms later, after
  checking it is still shown.
- **`TextareaState` says `submit` for Enter and for Ctrl+Enter alike**, and adds a new line both
  times, so the two cannot be told apart. 2,000 letters through `replace()` took 4 ms.
- **`shared.json` can hold a key with an empty name**, which PowerShell's `ConvertFrom-Json` refuses
  without `-AsHashtable` (seen again 2026-12-27). Read it with Python.

## Things that look like API facts and are not

- Types in the type files say `Buffer` is a module export; it is also a global. They say nothing of
  `TextEncoder`, which is absent.
- `exec`'s `on` and `hc` work for a remote machine; the session panel does not support remote
  terminals, by design, and says so.
- The panel's data and the sidebar's lists are the user's own sessions and spaces. A probe or a
  screenshot of the live app shows them; follow the repo's instruction on whether that is allowed.

## Drawing, and what the user's terminal does to it

Each of these was found by looking at the running app while building the Tsukimori mods; none of
them shows in a test.

- **`image()` does not draw an animated WebP at all**, neither moving nor still; a PNG is drawn
  (2026-12-25).
- **`image("data/<folder>/x.png")` works** for a file under the app's own `data/`, so a picture a
  mod writes there can be shown (2026-12-25).

- **`line_height` takes pixels as a string (`"22px"`); a bare number is a multiple of the text
  size.** Pixel-art glyphs drawn with a number drew eight rows low.
- **A glow is two nested rings, the inner brighter, fading towards the edge.** One flat translucent
  disc reads as a grey ball.
- **Pixel art in an ordinary font tinted by `text_color` gets red and blue fringes on every pixel
  edge on Windows (ClearType).** A colour font (COLR) draws without them, at the price of its
  colours being baked in for the built-in themes.
- **A program that draws its own 24-bit colours ignores the theme.** Claude Code's dark theme under
  a light Herdr theme shows pale bullets and a dark diff block; nothing in a mod can recolour it.
