# The shape of a mod, and how to test it

The conventions for any JavaScript are in `javascript-conventions-taudelta` and for any test in
`javascript-testing-conventions-taudelta`. This is how they land on a Herdr mod.

## Folder

```text
mods/<name>/
  mod.json            manifest, settings schema, palette entries
  main.js             wires the view; the one default export Herdr needs
  host.js             the only file that imports "herdr", "fs/promises", "process"
  core/               pure: no host, no clock, no I/O
  flows/              work that needs the world, written against a Host
    host-type.js      the Host contract: typedefs and nothing else
  views/              gpui-kit drawing, one class per view
  shared/             copies of modules two mods need (never edited here)
  icons/              svg the mod draws
```

A mod that has no I/O has no `flows/` or `host.js` and keeps its pure part in `core/`. Keep modules
to one concern each, and name a file for what it decides (`pr-status.js`, `arrangement.js`), not for
what it is (`utils.js`).

## The Host contract

One typed object of plain functions, built once in `host.js` and handed to everything else:
`run(command, args, options)`, `readText(path)`, `now()`, `pause()`, `listDir`, `exists`,
`readCache`/`writeCache`, `platform`, `home`. Rules that earned their place:

- **Add what the next flow needs to the contract, not an import to the flow.** A flow that imports
  `herdr` cannot be tested on Node.
- **Failures are typed errors with a `cause`** (`HostError`, `DataError`), thrown, never returned as
  a status. A method of a service that a view calls catches them once and returns `{ error }`: the
  one thing a view can do with a failure is say what it was.
- **Time is injected** (`now`, `pause`), so a test controls it. A flow never calls `Date.now()`
  itself.
- **The contract carries the engine's limits.** `readText` is for files under 1 MiB; reading a big
  file is `readFrom(path, offset, count)` over `exec`, in pieces. `pause` exists because of the
  half-second limit (`engine-and-limits.md`).

## Cutting long work

`shared/slices.js` exports `eachPiece(clock, text, onPiece, options)`: it hands `text` to `onPiece`
in pieces of about 64 Ki characters, each cut after a line break, and awaits `clock.pause()`
whenever a slice has used 60 ms. Use it for every parse of text you did not write. Test it on a
**fake clock** that advances only when a piece is handled: assert that the pieces are the text in
order, that each ends at a break, that the longest stretch between pauses stays within the budget
plus one piece's cost, and that work which costs no time never pauses. Do not assert wall-clock
speed in a test.

## Views

A view is a class with `init(props, cx)` and `render(cx)`. Keep it thin: `render` reads a model and
returns elements; an event handler calls one flow function. Test it on **stand-in `gpui-kit`,
`gpui-base` and `herdr` modules** (a harness that records the element tree and lets a test fire
`on_click`, `on_mouse_move` and friends with chosen events). That proves the wiring, the order, the
ids and the handlers. It cannot show how anything looks or feels; say so in the repo's instructions,
so a green run is not read as proof of either.

**A `busy` flag that returns silently loses what a person asked for.** A mod that saves on a timer
returned at once from Restore while a save ran, with no notice, so the press did nothing. Remember
what was asked and run it when the work under way ends. Only the timer's own call may be dropped,
and a second press of the same command during it is that command.

## Porting a Python helper

1. Write the helper's output for hundreds of **invented** inputs to golden files
   (`{"module", "cases": [{"name", "fn", "args", "expect"}]}`), covering every branch, in a
   generator that is committed with the files.
2. Port module by module into `core/`, matching the goldens byte for byte. A golden that encodes a
   Python bug is kept for parity and recorded in the commit, not smoothed over.
3. Python-only standard library has a JavaScript counterpart worth deciding on early: `tokenize` (a
   hand lexer), `difflib.SequenceMatcher` (a faithful port of the longest-matching-block algorithm),
   `hashlib` (any stable short hash), `importlib` (imports), and naive local time (refuse a
   timestamp without an offset rather than guess).
4. Delete the Python in the commit that switches the consumer, with its tests and generators. The
   golden JSON stays as the regression suite.

**A test that compares a PNG byte for byte fails on another system**, because zlib differs. Compare
the unpacked pixels, and assert on a bare boolean: a test runner's diff of 114 KB of bytes filled
39,000 log lines (2026-12-22).

## Running the pure core on QuickJS

Node proves the logic on V8. The mods run on QuickJS, so run the golden cases of every pure module
under QuickJS too (the `quickjs-emscripten` packages, in both the bellard and QuickJS-ng builds),
with a loader that hands the engine the file as it is on disk and resolves relative imports. Keep a
**canary**: a test that loads a deliberate V8-only construct (`Intl`) and asserts it fails, so a
green run is known to mean the engine really ran. The wasm builds are slower than Herdr's, so use
them for correctness and never for timing.

## Type checking

- Types are JSDoc, checked by `tsc --checkJs` against **copies of the app's own type files**.
  Annotate every parameter; no `any`; `@ts-expect-error`, never `@ts-ignore`.
- A **core** pass with `strictNullChecks` and `noImplicitAny` and `types: []` covers every `core/`,
  `flows/` and `shared/`; the app's own views assign state in `init` and keep `strictNullChecks`
  off, as a documented exception. A file in a strict list never leaves it.
- A **tests** pass loads Node's types and none of Herdr's (they clash: both declare `process`,
  `Buffer` and `fs/promises`); tests reach the host only through the Host contract.
- A file that needs a module the app copies in at deploy (a spirit drawn by every mod) has a hand
  written `.d.ts` beside the import, so the check resolves it.

## What the tests cannot show

How anything looks; the feel of a drag; what one mod tells another through shared state; how long
anything takes in Herdr's engine; whether a global exists. Those are looked at in the running app
(`probing-the-live-app.md`, `deploying-and-verifying.md`), and a defect found there gets a test that
fails without the fix.
