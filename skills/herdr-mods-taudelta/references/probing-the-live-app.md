# Asking the running app, and leaving nothing behind

Anything a design depends on about the engine or the API is a probe, run in the app that will run
the mod. Do it before building on a guess: five facts in this skill (the time limit, the global
`Buffer`, the missing `TextEncoder`, the unimportable sibling folder, the unanchored popup) were
each found by being wrong first.

**Whose session this is.** The app shows the user's own spaces, tabs and sessions. A repo's
instructions say whether looking at it, taking pictures and loading mods into it are allowed; ask if
they do not. Never switch the user's tabs to get a picture, and never put anything seen there into a
file or a commit unless the user has said it is theirs to publish.

## A throwaway probe mod

A mod with no UI that does one thing once and writes the answer to a file. The manifest:

```json
{
  "place": "none",
  "title": "zz-probe",
  "overlay": {
    "kind": "window",
    "frame": "none",
    "width": 2,
    "height": 2,
    "at": { "x": 0, "y": 0 }
  }
}
```

and `main.js`, with the work behind `checking()` and the answer written under the app's own folder
(a mod may write nowhere else):

```js
import { View } from "gpui-kit";
import { appHome, checking } from "herdr";
import { mkdir, writeFile } from "fs/promises";

const out = {};
export default class Probe extends View {
  init(_props, cx) {
    if (checking()) return;
    cx.spawn(async () => {
      const dir = `${appHome().replaceAll("\\", "/")}/data/zz-probe`;
      await mkdir(dir, { recursive: true });
      const save = () => writeFile(`${dir}/out.json`, JSON.stringify(out, null, 1));
      out.globals = { Buffer: typeof globalThis.Buffer, TextEncoder: typeof globalThis.TextEncoder };
      await save(); // write after every step: a stretch the engine ends leaves what ran
      // …the thing being asked, timed with Date.now(), saved after each step…
      out.done = true;
      await save();
    });
  }
  render() {
    return "";
  }
}
```

Steps:

1. Create `~/.config/herdr-app/mods/zz-probe/` with the two files. Name it `zz-…` so cleanup is one
   pattern.
2. `herdr-app check <folder>` must say "check passed".
3. `herdr-app do mod.open --name zz-probe` opens its overlay (it toggles, so run it once).
4. Wait, then read `~/.config/herdr-app/data/zz-probe/out.json`.
5. Clean up, all four:
   - toggle the overlay closed (`herdr-app do mod.open --name zz-probe` again, or
     `herdr-app do overlay.close`);
   - delete the mod folder, **after** the overlay is closed (deleting first leaves an open overlay
     and an error in `herdr-app status` that needs a no-op mod to clear: `api-facts.md`);
   - delete `data/zz-probe`;
   - remove the `zz-` names from `~/.config/herdr-app/seen.json` (a JSON array of mod names; the app
     re-adds the name each time the mod loads, so do this last and look again a few seconds later).
6. `herdr-app status` must show no overlays and no errors, and nothing named `zz-` may remain under
   the config folder.

**To probe a stretch of script**, burn a known number of milliseconds in a loop between two logged
lines and raise it until the second line stops appearing. **To time a real module**, copy its
`core/` and `shared/` folders into the probe mod (a mod may import only its own folder) and time the
real functions on synthetic input built inside the probe. Both were done to find the numbers in
`engine-and-limits.md`.

## Tracing a mod that is already installed

When a deployed mod misbehaves and the code looks right, trace what it does in the app rather than
reasoning further. Edit the **installed** copy (`~/.config/herdr-app/mods/<name>/…`), never the
repo's, and put it back afterwards (a deploy overwrites it; keep a copy of the original first, so
the deploy sees an untouched file).

- A small helper that appends a line to an array and rewrites `data/<mod>/trace.txt` with the last
  80 lines, called before and after each host call and each stage.
- The last line says where it stopped. If it stops after a host call returned, the next stretch is
  the one that was too long or never ran.
- Herdr reloads the mod when the file is written. A syntax error appears in `herdr-app status`
  `errors` with a position and the old copy keeps running, so read `errors` after each edit.
- **Edit with the editor tool, not a PowerShell string.** In a double-quoted PowerShell string a
  backtick is an escape character and a template literal's `` `${x}` `` is silently damaged. Two
  trace edits shipped with a syntax error that way.
- **To find where a slow poll goes, time every program it launches.** Wrap the Host's `run` in the
  installed `host.js`: record start time, the duration, the exit code and a slice of the arguments
  (`args.join(" ").slice(60, 200)` shows the file name, not the shell preamble), keep the last 80
  lines in an array and rewrite one trace file. Read it after one cycle: a hundred lines of the same
  170 ms launch is the answer. Found 2026-12-21: 41 PowerShell reads per poll of files that were not
  transcripts. Restore the backed-up copy afterwards, because a deploy stops to ask before
  overwriting a file you changed.
- Measure CPU too: per-thread CPU of `herdr-app` over five seconds. Near zero with a task that
  should be working means the task is gone (`engine-and-limits.md`).

## Driving and looking

- `herdr-app do <mod>.<command>` triggers a mod's command; bring the mod's tab up first.
- `herdr-app status` after every step: layout, focus, overlays, errors.
- A screenshot of a region of the window, cropped and scaled, is cheap to read: the repo's task for
  it, or the OS's capture, with the region given as fractions of the window. Quote a comma-separated
  region argument in PowerShell (`'--region=0.6,0,1,0.45'`), or the shell splits it.
- Close what you open: a dialog left open is a test that did not clean up.

## Looking without a window on the person's screen

A second Herdr with a home of its own shows nothing of the person's, and on Windows it can run on a
desktop nobody sees, so their focus and screen stay theirs (done 2026-12-25, app 0.1.21).

- **A home of its own**: point `HERDR_APP_HOME`, `USERPROFILE`, `HOME`, `APPDATA` and `LOCALAPPDATA`
  into an empty folder, set `HC_SESSION` to a name of its own, and set `HERDR_TELEMETRY=0` and
  `HERDR_APP_NO_UPDATE=1`. The `demo` task of
  [herdr-tsukimori](https://github.com/TheodoreAD/herdr-tsukimori) does this.
- **A second window that cannot touch the person's** also needs `XDG_STATE_HOME` in a folder of its
  own. Copy the settings in, mark the welcome as seen, and delete a stale `herdr-app.sock` before
  starting it again. It starts a core of its own: stop that too.
- A changed font under the same family name shows only after a restart.
- **Look with an empty home before every release of a mod.** It found two faults within a day that
  every test had passed: `mkdir` refused outside the app's folder (`files-and-processes.md`) and a
  `layout.select` undone by the panel's first opening (`api-facts.md`).
- **An unseen desktop**: `CreateDesktopW`, then `CreateProcessW` with `lpDesktop` set to
  `WinSta0\<name>` (Python's `ctypes` is enough; `subprocess` cannot name a desktop).
- `herdr-app shot`, `do` and `status` work there with `HERDR_APP_HOME` set, drawing is real, and
  keys can be posted to the window from a thread that has called `SetThreadDesktop`.
- **The clipboard is shared between desktops**: don't test a paste there, it takes the person's.
- End the process you started, by its id, and give it a time limit: nobody sees a window left open.

## When a probe cannot answer

A probe shows what the engine does on this machine's Herdr version. The manual and the type files
say what the app intends. When they disagree, the probe wins for the code, and the disagreement is a
line in `api-facts.md` or `engine-and-limits.md`, with the date.
