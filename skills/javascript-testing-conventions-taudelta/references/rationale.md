# Why these testing defaults

The evidence behind [`../SKILL.md`](../SKILL.md). Sources were cloned into the shared research
library on 2026-12-21 and read; paths are relative to `$RESEARCH_HOME/repos/<entry>/`. A claim that
was measured says what was run. What could not be verified is in the last section. The
language-neutral half of the argument (DAMP versus DRY, don't double what the suite can own) is in
`python-testing-conventions-taudelta`'s rationale and is not repeated.

## 1. The runner

**`node:test` and `node:assert/strict`.** The Node docs describe the runner, its mocks, timers,
snapshot, coverage and watch mode as built in (`github.com--nodejs--node/doc/api/test.md`), and the
Fastify project's own testing guide is written against it ("Node Test Runner, which is used in the
examples below", `fastify/docs/Guides/Testing.md`). A project with no bundler gains nothing from a
second runner and loses an install step. Strict mode is the default because `assert.md` describes
legacy mode as comparing with `==` and warns it "may have surprising results" (§"Legacy assertion
mode").

**Discovery is wider than it looks.** With no pattern, `node --test` runs `**/*.test.{cjs,mjs,js}`,
`**/*-test.*`, `**/*_test.*`, `**/test-*.*`, `**/test.*` and everything under `**/test/**`
(`test.md`, "Running tests from the command line"). A helper named `test-utils.js` or a `test/`
folder of support code is therefore executed as a test. Hence: name the tier's directory on the
command line.

**Process isolation is per file.** "When process-level test isolation is enabled, each matching test
file is executed in a separate child process", bounded by `--test-concurrency` (`test.md`, "Test
runner execution model"). Module state cannot leak between files and can leak between tests in one
file, which is why shared mutable setup in `beforeEach` is the failure and a function is the fix.

**Tests are not beside the source.** Deno std keeps `foo_test.ts` next to `foo.ts`
(`denoland--std/.github/ARCHITECTURE.md`, "`<package>/<src>_test.ts`"), which suits a package that
is published with a `files` list. When a directory is deployed as it stands (a folder an app loads
mods from), tests beside the source ship with it. The family's own existing suites already sit in a
separate `tests/` tree, driven from outside.

## 2. Setup as a function

Kent C. Dodds, "Avoid Nesting when you're Testing": nesting is not the harm; it "naturally
encourages using test hooks (such as `beforeEach`) as a mechanism for code reuse", and the reader
scrolls to find what a test arranged
(`kentcdodds.com/.../avoid-nesting-when-youre-testing/index.mdx`). The alternative he gives is a
factory function called inside each test. The Node best-practices checklist agrees from the data
side: "each test case [should] explicitly add the DB records it needs and act only on those
records", with global fixtures kept for tests that do not mutate
(`goldbergyoni--nodebestpractices/sections/testingandquality/avoid-global-test-fixture.md`).

**The tension with "no loops in tests" is resolved by where the loop is.** The same checklist says a
test "shouldn't feel like reading imperative code (loops, inheritance)… more like HTML" (`aaa.md`).
A table loop that _registers_ tests keeps each body declarative: the loop is not inside a test.
`testing.js` does it that way.

**What a test asserts on.** Kent's "Testing Implementation Details" names two failures, a **false
negative** (the test breaks when you refactor and nothing user-visible changed) and a **false
positive** (it keeps passing while the software is broken), both from asserting on how instead of
what (`testing-implementation-details.mdx`). That is why a spy asserts on a call at the boundary and
not on how often an internal function ran.

**Names.** Deno: "a test name that includes the symbol in question and the test criteria, in plain
language" (`denoland--std/.github/CONTRIBUTING.md`, "Test names"); the checklist wants three parts,
what, under what circumstances, and what result (`3-parts-in-name.md`). The default combines them.

## 3. Doubles

**The lifetime test carries over.** The checklist's rule for HTTP collaborators is to intercept at
the network level so "the deployed code" is untouched (`mock-external-services.md`, using `nock`);
for your own server, "the web server should be started by the tests in the same process" on a random
port so parallel files cannot collide (`randomize-port.md`). Both fit the lifetime question: your
own server is real, a third party's is a stand-in.

**Node's own mock API is session-scoped.** `mock.fn` and `mock.method` on the global `mock` stay
until `mock.reset()`; the same calls through `t.mock` "[restore] all mocked functionality once the
test finishes" (`test.md`, Mocking). And mock timers have a documented hole: "Destructuring
functions such as `import { setTimeout } from 'node:timers'` is currently not supported by this
API". Deno's `FakeTime` replaces `Date` and the timers wholesale (`denoland--std/testing/time.ts`),
which is the other design; both argue for passing the clock in where you can.

## 4. A host's API

Fastify's guide separates `app.js` (a `build(opts)` factory) from `server.js` and tests the factory
without a socket, using `inject` (`fastify/docs/Guides/Testing.md`). The host-stub snippet is the
same split for an app that loads your module: the code under test is a function of the host it is
given, and the thing that binds the real host is one thin file. The module-redirect preload uses
`module.registerHooks`: added v22.15.0 and v23.5.0, "Stability: 1.2 - Release candidate" in the Node
26 docs (`doc/api/module.md`).

Measured 2026-12-21 on Node 26.13: a preload that registers a `resolve` hook for the bare specifier
`host-module` made `import { exec } from "host-module"` load a stub file, and the test passed; with
the preload removed it failed.

## 5. The home directory

Measured on Windows, Node 26.13: `os.homedir()` returned `USERPROFILE`, and setting `HOME` in the
same process changed nothing; a child shell with only `USERPROFILE` set reported it. It is read on
every call, not cached. So the preload sets both, plus the XDG variables, and the snippet was run
three ways: with the preload the test sees a directory under `os.tmpdir()`; without it, the same
test fails (the control); and after the run no `fake-home-*` directory remains in the temp
directory.

## 6. Tiers, timeouts, randomisation

**A run that never ends.** Measured 2026-12-21: a test whose promise never settles, run with
`node --test`, produced no output for over two minutes and had to be stopped; with
`--test-timeout=1500` it printed `test timed out after 1500ms` and exited 1. The two failures
outside the runner were measured the same day: unsettled top-level `await` exits 13 with "Warning:
Detected unsettled top-level await", and an unhandled rejection exits 1 (default
`--unhandled-rejections=throw`, `doc/api/cli.md`).

**Work that outlives its test.** `test.md` ("Extraneous asynchronous activity"): after a test
finishes, `uncaughtException` and `unhandledRejection` events from it "are marked as failed by the
`test` module and reported as diagnostic warnings at the top level", and a subtest created late is
marked failed. A failure that shows up later and elsewhere is the sign of a missing `await`.

**Randomisation.** `--test-randomize` and `--test-random-seed=<n>` exist, marked "Stability 1.0 -
Early development", added v26.1.0 and v24.16.0; awaiting subtests in sequence keeps declaration
order (`test.md`). Hence "a probe, not part of the gate".

**`expectFailure`** (added v25.5.0, v24.14.0) flips a flagged test so it must throw; it is the
honest way to record a known bug with the failure it should keep showing, but it is new, and the
skill does not depend on it.

## 7. Types in tests

TypeScript 3.9's release notes introduce `// @ts-expect-error` with exactly this use: a unit test
that passes a wrong type to check the runtime guard, and the directive "wasn't necessary" error when
the error disappears (`TypeScript-Website/.../release-notes/TypeScript 3.9.md`). Reproduced here as
TS2578 under `tsc` 7.1.2.

**Verification of the snippets.** Run 2026-12-21: `node --check` on each file;
`node --test
--test-timeout=8000` over the eight conventions snippets and the two runnable testing
snippets (41 tests, all passing; `dates.js` also run under `TZ=America/New_York`); `biome check`
with the family's formatter settings (2 spaces, double quotes, semicolons, trailing commas,
width 120) and the recommended rule set; and `tsc --checkJs --strict` 7.1.2. The `node:` module
types were supplied by a local stub declaration file, because `@types/node` is not installed in the
checking environment, so the two checks that the stub cannot make (that `t.mock.method`'s return
type is as used, and that the `registerHooks` options type matches) are **unverified against
`@types/node`**.

## 8. Not verified

- Jest's, Vitest's and `nock`'s own sources were not read; they are cited only as the checklist
  describes them.
- Node's "Test tags" feature (`test.md`, 495) was seen in the docs and not tried.
- `--test-isolation=none` behaviour and its Windows interaction were not tried.
- Snapshot testing in `node:test` was not tried.
- `module.registerHooks` on a Node older than 26.13 was not run; the added-in versions are from the
  docs.
- Whether a particular host's own shell can run the same stub is the host's fact, not Node's.
