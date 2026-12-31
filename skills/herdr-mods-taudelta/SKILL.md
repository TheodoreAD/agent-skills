---
name: herdr-mods-taudelta
description: "Use when writing, changing, testing, debugging or deploying a mod for the Herdr desktop terminal app (herdr.dev): a mod.json plus JavaScript views run by Herdr's own engine, the layouts that place them, `herdr-app check` and `herdr-app do`, a panel stuck on 'Reading…' or a task that never finishes with no error, a popup or menu that opens in the wrong place, `exec` output that comes back cut off, a module that cannot be imported, a command Herdr calls unknown, tests for a mod, or porting a helper a mod calls from Python to JavaScript. Also what Herdr's engine has and lacks, which API facts to trust, and how to probe the running app without leaving anything behind."
compatibility: Herdr desktop app with its `herdr-app` CLI on the machine, and Node for the tests it describes. The probe recipe writes a throwaway mod into the app's config folder and deletes it again.
---

# Building mods for Herdr

A Herdr mod is a folder with a `mod.json` and plain JavaScript (ES modules, no build step) that
Herdr's own engine loads and draws with its `gpui-kit` UI module. The language rules are
[`javascript-conventions-taudelta`](../javascript-conventions-taudelta/SKILL.md) and the test rules
[`javascript-testing-conventions-taudelta`](../javascript-testing-conventions-taudelta/SKILL.md);
this skill is what changes because the host is Herdr: what its engine does to a script, what its API
promises, and how to find out the rest by asking the running app. Read the app's own manual too,
`~/.config/herdr-app/AGENTS.md`: it is the authority on every API signature and is rewritten each
release; this skill records what the manual does not say and what was measured.

## What this skill reads, runs and writes

- **Reads**: the app's manual and type files, a repo's own mods and tests.
- **Runs**: `herdr-app check`, `herdr-app do`, `herdr-app status`, `herdr-app commands`, and
  `node --test` for the tests it describes.
- **Writes**: nothing by itself. Its probe recipe (`references/probing-the-live-app.md`) creates one
  throwaway mod folder and one data folder under the app's config directory, adds one name to the
  app's `seen.json`, and removes all three when it is done.
- **Network**: none.

## The failures that say nothing

Each of these shipped once, passed every test, and showed up only in the running app. Check a design
against them before writing it. The evidence is dated in the references.

1. **A stretch of script that runs for about half a second is ended, silently.** There is no
   exception, no log line and no `catch`: the task never finishes, and whatever waits on it (a
   `busy` flag, a spinner, "Reading…") waits for good. Measured 2026-12-21: 300 ms went through, 600
   ms did not. Any parse of a few megabytes of text is such a stretch. Cut long work into pieces of
   a few tens of milliseconds and pause between them with a **timer or a host call**. An already
   settled promise does not start a new slice. **A `render` gets a tenth of that, about 50 ms**, and
   is ended with the error `interrupted`: work out what it draws once per input, not once per use.
   `references/engine-and-limits.md` has the recipe, the numbers and the symptoms.
2. **Counting characters one at a time is slower than it looks.** A `for…of` over a few million
   characters, a regex split with the `u` flag, `codePointAt` in a loop: each was most of the limit
   for two megabytes. Ask the engine: it has a Rust `Buffer` (`Buffer.byteLength` took 2 ms for two
   megabytes) and fast plain `split("\n")`. Do not trust a timing taken in Node or in WebAssembly
   QuickJS; time it in Herdr.
3. **A mod cannot import outside its own folder**, not a sibling mod's file and not a shared one
   (`resolves outside the application directory`). Code two mods need is copied into each, from one
   source, and a test fails when a copy drifts.
4. **`exec` has no stdin, truncates output at 8 MiB and still exits 0**, and `readTextFile` stops at
   1 MiB. Read big files in pieces from a byte offset, cut at a line break.
5. **A mod's commands exist only while its view is mounted.** `herdr-app do <mod>.<command>` answers
   "unknown command" for a mod whose panel is not on screen (a tab of the right panel that is not
   the active one). It does not mean the mod failed to load.
6. **A popup opens at the pointer unless it is given a place**, and a mod learns where its own
   elements are only from pointer events (the size alone from `on_size_change`). A menu opened from
   the keyboard first has no anchor: use a centered dialog.
7. **Deploying does not remove what a mod no longer has**, and a seeded layout is never overwritten.
   Old files stay in the installed folder, and a layout that already exists keeps naming the old
   mods.
8. **Every program a mod launches costs real time, and Windows PowerShell costs 130 to 200 ms a
   launch.** A poll that starts one per file looks fine on a small session and takes seconds on a
   big one. Count and time the launches per poll before calling a panel done (the host-timing trace
   in `references/probing-the-live-app.md`), and filter a listing in the program's own output: on
   PowerShell 5.1 `-Filter *.jsonl` and `-Include *.jsonl` also return `.meta.json` (short-name
   matching), which once made a panel run 41 extra launches per poll, about 7 s. **Write no shell
   code at all, and reuse Herdr's own file reader (`hc file read`) before anything you would have to
   install**: `references/files-and-processes.md`.
9. **A view's text for "nothing yet" must not be the text for "nothing selected".** A message set at
   construction and replaced only by an answer is shown stale between a switch and the first answer;
   set it at the switch.
10. **Opening a row must not search the file it came from.** The panel took seconds to open a
    command or a diff because each click read the whole transcript from line 1 to find one call. The
    first parse should record where each thing is (line and byte), and opening reads from there and
    stops at the result: 150 to 215 ms on a 36 MB transcript, measured by running the shipped code
    over a real one (`references/files-and-processes.md`, rule 12). The same file holds the other
    two things a real-program test found that unit tests could not: `hc` reports errors on stderr
    (rule 10), and the shell a mod starts is Windows PowerShell 5.1, not the `pwsh` a developer
    types in (rule 11).

11. **An end mark in a file is not for good, and may never come.** A finished Claude Code subagent
    loses its mark when it is sent another message, and a stopped one never gets one. A panel that
    read a finished one "never again" left it out (`references/claude-code-transcripts.md`).
12. **`localStorage` is kept for each mod and each set of props.** A second view of a mod with other
    props reads nothing, without an error: use `shared`/`setShared`. And `shared(key)` answers
    `null`, not `undefined`, for a value nobody set (`references/api-facts.md`).

## How a mod is built

One folder per mod, and the same five parts every time, because a part that touches nothing of
Herdr's can be tested on Node and a part that does cannot:

- `core/`: pure functions and data. Imports nothing from Herdr. Most of the logic.
- `flows/`: the work that needs the outside world, written against one **Host contract** (a typed
  object of plain functions: `run`, `readText`, `now`, `pause`…), so a test hands it a fake.
- `host.js`: the **only** file that imports `herdr`, `fs/promises` and `process`. It builds the
  Host.
- `views/` and `main.js`: thin classes over `gpui-kit` that draw a model and turn events into flow
  calls. One default export, the class Herdr instantiates.
- `mod.json`: the manifest, with a settings schema; settings arrive through a pure `loadSettings`.

`references/structure-and-testing.md` has the contract style, the fakes, the stub harness for views,
the QuickJS runner and the type-check wiring.

## The loop

1. **Ask the running app before designing around a guess.** Anything about the engine or an API that
   a design depends on is a ten-minute probe, not an assumption
   (`references/probing-the-live-app.md`). Five facts in this skill were found by being wrong first.
2. **Characterise before porting.** When replacing a helper, write its output for a large set of
   invented inputs to golden files first, and make the new code match them.
3. **Test on Node against fakes, and run the pure core on QuickJS too.** That proves the logic and
   catches V8-only constructs. It proves nothing about speed, looks, or what one mod tells another.
4. **Gate, deploy, look.** Deploy to the running app, check `herdr-app status` for errors, then
   look: screenshots and `herdr-app do` commands (`references/deploying-and-verifying.md`).
5. **Fix forward.** A defect found in the app gets a test that fails without the fix, then the fix,
   then another look. Record what was learned here, in the skill, not in a doc nobody reads.

## References

- [`references/engine-and-limits.md`](references/engine-and-limits.md): the engine, the time limit
  and how it was measured, what is cheap and what is not, the symptoms, the slicing recipe.
- [`references/api-facts.md`](references/api-facts.md): `exec`, files, overlays, commands, shared
  state, layouts, `herdr-app check` and `status`, and the traps in each.
- [`references/structure-and-testing.md`](references/structure-and-testing.md): the layout of a mod,
  the Host contract, fakes, goldens, the QuickJS runner, type checking.
- [`references/files-and-processes.md`](references/files-and-processes.md): what the runtime lacks
  (no stat, no ranged read, no process list), what Herdr gives instead (`hc file read` with a line
  cursor, native `fs`, the agent's own status), what each launch costs on Windows, and the rules for
  keeping launches to the fewest, with no shell code.
- [`references/claude-code-transcripts.md`](references/claude-code-transcripts.md): where Claude
  Code keeps its sessions, what the records mean, and the traps found reading them from a mod.
- [`references/probing-the-live-app.md`](references/probing-the-live-app.md): throwaway probe mods,
  tracing an installed mod, cleaning up, driving the app from the command line.
- [`references/deploying-and-verifying.md`](references/deploying-and-verifying.md): seeded versus
  managed files, what a deploy leaves behind, the order to look in.
- [`references/publishing-and-ecosystem.md`](references/publishing-and-ecosystem.md): how Herdr
  finds a mods repo (a public repo with the `herdr-mod` topic), what a shareable folder holds
  (`RECIPE.md`, `preview.png`), what the installing agent will check and tell the person, what Herdr
  never does (update, sandbox), and how the repo around it is run (pull requests, squash, pinned
  security workflow).
- [`references/herdr-tsukimori.md`](references/herdr-tsukimori.md): the layout and tasks of the
  public repo that holds the mods this skill grew from, and how a release of it reaches a machine.
  Skip it anywhere else.
