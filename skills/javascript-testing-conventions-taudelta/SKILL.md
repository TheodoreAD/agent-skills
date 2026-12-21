---
name: javascript-testing-conventions-taudelta
description: "Use when writing or restructuring JavaScript tests — `node:test` and `node:assert`, a test run that hangs, which tests belong in a fast default tier, sharing setup without `beforeEach`, a table of cases, whether a dependency should be faked, spied on or run for real, testing code that uses the clock, `fetch`, the filesystem or a subprocess, stubbing the API of an app whose JavaScript shell loads your code, and keeping a suite from writing into the real home directory. One default per question, aimed at the habits a model brings from Jest, Vitest, module mocks and nested `describe`."
---

# JavaScript testing defaults

Personal, agent-maintained JavaScript projects. The companion to `javascript-conventions-taudelta`,
which owns design and style; this skill owns the test suite. Nothing here is test-runner
configuration: which `node --test` flags a repo's task runner passes belongs to the repo.

**Derived from `python-testing-conventions-taudelta`.** Where that skill's answer is
language-neutral (DAMP for the scenario and DRY for the setup, don't double what the suite can own,
never run a fix-and-format command inside a test, run what the change reaches) it is not restated;
read it. This skill is what changes in JavaScript, and why. Evidence and sources:
[`references/rationale.md`](references/rationale.md).

**Each entry says whether it overrides your own instinct or just confirms one.**

## Runner and layout

- Snippet: [`references/snippets/testing.js`](references/snippets/testing.js)
- Default: **`node:test` with `node:assert/strict`**, nothing to install. Strict assertion mode,
  because the legacy `assert.equal` and `deepEqual` compare with `==` (Node's own docs call the
  legacy mode surprising). Jest or Vitest only where the project already ships a bundler or a DOM
  and says so.
- **Tests live in a `tests/` tree and are named `*.test.js`, not beside the source.** The reason is
  concrete: a directory that a host deploys as it stands (an app's mods folder, a published package
  without a `files` list) would ship them.
- **Name the tier's directory on the command line**, never rely on discovery: a bare `node --test`
  runs `**/*.test.js` but also `**/test/**`, `test-*.js` and `test.js`, so a helper called
  `test-utils.js` or a `test/` folder of support files is executed as a test.
- A test name says **the unit, what it does, and when**: `summarise ignores blank lines`. Deno's
  rule (symbol plus criteria) and the Node best-practices checklist (what, under what circumstances,
  what result) agree.
- Model default: **overrides.** It reaches for Jest's globals and `jest.mock` out of habit.

## Structure: setup is a function, not a `beforeEach`

- Default: **a plain setup function the test calls** (`const { host, calls } = createHostStub()`),
  not `beforeEach` assigning to a shared `let`. A function has a name, takes arguments, and shows up
  in the test that uses it; a hook hides the arrange step in a block the reader scrolls to. This is
  the JavaScript form of the Python skill's "fixtures first", and it exists for the same reason:
  three hand-rolled setups hide in three test bodies, while three named setup functions sit side by
  side and get merged. Put one used by two files in `tests/support/`.
- **Don't nest `describe`** more than one level. Nesting invites hooks as the reuse mechanism, which
  is the problem, not the nesting itself.
- **Arrange, act, assert, in that order, visibly.** One scenario per test.
- **A table of cases is a loop that registers tests**, one test per row with its name from the row.
  The loop is outside the test body, so each body stays declarative. If adding a case means adding a
  value, add a row; if it means a different assertion or setup, write another test.
- Clean up with **`t.after(...)`**, which runs whether the test passed or not.
- Model default: **mostly confirms, overrides in one direction.** A model parametrises a value
  matrix unprompted; left alone it puts shared setup in `beforeEach`.

## Don't double what the suite can own

- Default: the python skill's lifetime test, unchanged: **no fake for a dependency the suite can
  start and stop.** A temporary directory is real (`mkdtemp` under `os.tmpdir()`, removed in
  `t.after`), your own CLI is a real subprocess, and your own HTTP client talks to a real
  `http.createServer` listening on port 0 (a random port, so parallel files cannot collide). A
  third-party HTTP API is the other side of the line; a hand-written stand-in is correct there.
- **A fake is a few lines you write, that records what it was asked** and answers only what you
  scripted, failing loudly on anything else (`host-stub.js`). It breaks when the real contract
  changes, which is its use.
- **A spy is for a method of something you don't own**, through `t.mock.method` or `t.mock.fn`,
  which Node restores when the test ends. The global `mock` leaks until `mock.reset()`. Don't assert
  on how many times an internal function was called: assert on what it did (an outcome, a recorded
  call at the boundary).
- Model default: **overrides.** It mocks the filesystem the moment a test would touch it.

## The clock, `fetch`, the process runner: pass them in

- Default: **inject the clock, the filesystem reader, the process runner and `fetch` as parameters
  with the real ones as defaults** (`testing.js`, `http-retry.js` in the conventions skill). The
  reason is Node's own documented limit: `mock.timers` cannot reach a destructured import
  (`import { setTimeout } from "node:timers"`), and module mocking is heavier than a parameter.
  `t.mock.timers.enable({ apis: ["Date"] })` is for code you cannot change.
- **A test that depends on a timezone has the wrong shape.** Pass epoch milliseconds in, format with
  an explicit `timeZone`, and the answer is the same on every machine (`dates.js`). Don't set `TZ`.
- **Assert on known answers at real transitions**, worked out by hand, not a property that restates
  the implementation.
- **A job cut into slices is tested on a clock that moves by what the work costs, not on the wall
  clock.** The fake `now` advances a fixed amount each time a piece is handled and the fake `pause`
  records the time it was called; then assert the pieces are the input in order, that the longest
  stretch between two pauses stays within the budget plus one piece's cost, and that work which
  costs nothing never pauses. A test that asserts real milliseconds passes on one machine and fails
  on the next, and says nothing about the host's engine (`constrained-runtimes.md` in the
  conventions skill, and `herdr-mods-taudelta`, which has the worked case).
- Model default: **overrides.** It reaches for fake timers first, then for
  `jest.spyOn(Date, "now")`.

## A host's API: stub it from its own declarations

- Snippets: [`host-stub.js`](references/snippets/host-stub.js),
  [`host-redirect.js`](references/snippets/host-redirect.js)
- Default, for code an app's JavaScript shell loads: **only one adapter file imports the host
  module; everything else is handed the host.** The test builds a **recording stub typed against the
  host's own `.d.ts`**, so the day the host changes a signature the type check fails in the stub
  instead of the suite passing against a lie. Never retype the host's API by hand.
- For code that must import the host module directly, **redirect the specifier** with a preload
  using `module.registerHooks` (`node --import ./host-redirect.js --test tests/`). It runs
  in-thread, so the test and the code under test share the stub's instance. The alternative, a
  `node_modules/<host>/` directory of stubs that a harness writes, works everywhere and is the right
  choice when a scenario runner already creates one.
- A scenario harness that renders a view as text and clicks things by id is **a characterisation
  oracle**, not a unit test: keep it, and keep its scenarios as the second oracle for refactors.
- **State what only the running host can show** (what one module tells another through the host's
  own channel, how a view looks) in the repo's instructions, so a green Node run is not read as
  proof of it.
- Model default: **overrides.** It stubs the module with a hand-typed object that drifts.

## Keep the suite out of the real home directory

- Snippet: [`references/snippets/fake-home.js`](references/snippets/fake-home.js)
- Default: **a preload** (`node --import ./fake-home.js --test …`) that points the home directory at
  a fresh temporary one before any test loads, and removes it on exit. **A fake home is two
  variables plus the XDG ones**: `os.homedir()` reads `HOME` on POSIX and `USERPROFILE` on Windows,
  on each call, so a fixture setting one writes into the real profile on the other OS (measured on
  Windows: with `HOME` set and `USERPROFILE` not, `os.homedir()` ignored `HOME`). Child processes
  inherit it.
- Better still, the code takes the home directory as a parameter and the preload is the safety net.
- Path traps a suite that has never run on Windows finds on its first run: `path.join` renders `\`,
  so compare with `path.posix` or normalise; pass `"utf8"` to every `readFile` and `writeFile`; a
  path written into a TOML or JSON fixture is escaped.
- Model default: **overrides.** `mkdtemp` isolates a working tree, not the user.

## Fast tier, slow tier, and a run that hangs

- Default: **the fast default tier is pure modules and fakes, no subprocess, no network, no real
  timer longer than a few milliseconds**, run as `node --test tests/unit`. Anything that spawns a
  process, opens a port or waits on a real timer is `tests/integration`, run on its own command.
- **Every run carries `--test-timeout`** (milliseconds). A test whose promise never settles blocks
  the runner indefinitely without it (measured: over two minutes, then `test timed out after 1500ms`
  once the flag was given). A single slow test takes a per-test `timeout` option.
- **Await everything.** A rejection or an exception from work that outlives its test is attributed
  to the finished test and printed as a diagnostic at the top level: a failure that appears in the
  wrong place, later. Clear or `unref` a timer a test starts.
- **Run the suite randomised now and then** (`--test-randomize`; `--test-random-seed=<n>` replays an
  order) to find a test that depends on another. Node marks it "Stability 1.0 - Early development",
  so it is a probe, not part of the gate. Awaiting subtests one by one in a loop opts out of it.
- **Never commit `.only`.** Run the tests the change reaches, and the whole suite once before a push
  (the python skill's `selecting-and-limiting-test-runs.md` has the reasoning; its pytest specifics
  don't transfer).
- Model default: **overrides.** It writes a test run with no timeout and finds out when CI hangs.

## Tests of types

`tsc --checkJs` type-checks the test files too, so a stub that drifts from the host's declarations
fails the gate. A wrong type passed on purpose is `// @ts-expect-error <reason>`, which fails the
day it stops being an error. **A green `node --test` is no evidence about either**: Node strips
nothing and checks nothing, so say in the file that an assertion is the type checker's.

## Full rationale

[`references/rationale.md`](references/rationale.md): the sources, what was measured and on which
version, and what is unverified.

## Starter snippets

`references/snippets/` has runnable files: `testing.js` and `host-stub.js` run with `node --test`;
`fake-home.js` and `host-redirect.js` are preloads for `--import`. Each is Biome-clean and clean
under `tsc --checkJs --strict`.

## Editing this skill

This file is _copied_ into `~/.agents/skills/javascript-testing-conventions-taudelta` at install
time, never symlinked, so **editing the deployed copy is local drift** and reaches no other machine.
Edit the source in the repo this was installed from, push, and re-run
`skills add <that source> --global --skill javascript-testing-conventions-taudelta`. If you
installed it from someone else's repo, open an issue or a pull request there instead.
