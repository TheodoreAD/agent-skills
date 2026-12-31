---
name: javascript-conventions-taudelta
description: "Use when writing, reviewing or refactoring JavaScript — plain ES modules typed with JSDoc and checked by `tsc --checkJs`, a Node CLI, or code run by an app's own JavaScript shell with no Node and no bundler — and you want one settled answer rather than an evaluation: object, class, factory or frozen record; named versus default exports, barrel files, circular imports and module-level state; throwing versus returning a Result, error subclasses and `cause`; `Promise.all`, cancelling with AbortSignal, timeouts and retries for fetch; dates and timezones; settings and secrets; JSDoc types without `any`, `@ts-expect-error`; where a helper belongs and when duplication beats an abstraction; restructuring a JavaScript module safely. For tests see the JavaScript testing skill."
---

# JavaScript design and style defaults

Personal, agent-maintained JavaScript projects: ES modules, JSDoc types, no TypeScript source, no
build step where the host allows none. Applies when writing or reviewing code against one of the
topics below without an explicit "evaluate alternatives" request: pick the default, don't
re-litigate from scratch each session. Deviating is fine when a case matches a named escalation
path; the point is to stop a fresh session picking something different for no reason.

**Derived from `python-conventions-taudelta`, not copied from it.** Each topic keeps that skill's
question and asks what the JavaScript community settled on; where the answer differs, the topic says
so and why. Several answers are the same (AHA over DRY, parse at the boundary, a shallow error
hierarchy, guard clauses for the caller's contract), and said once here. The evidence, with the file
each rule was read in, is [`references/rationale.md`](references/rationale.md); a rule marked there
as unverified is a default, not a finding.

**This is design guidance, not tool config.** Which Biome rules and which `tsconfig` a repo uses
belong to that repo. [`rationale.md` §9](references/rationale.md) maps each default here to the rule
that enforces it, because several are **not** caught by default and two cannot be caught at all.

**Each topic says whether it overrides your own default instinct or just confirms one.** Skim the
confirmations; weight the overrides.

## Data modeling

- Snippet: [`references/snippets/data-modeling.js`](references/snippets/data-modeling.js)
- Default: a **plain object with a JSDoc `@typedef`**, built by a **factory that validates** it, for
  anything crossing a boundary (parsed JSON, a host's answer, settings). `Readonly<…>` in the type;
  that is what `tsc` enforces. A **discriminated union** (`kind` literal, `switch`, an
  `assertNever(x: never)` default) for variants. A **class** only for state that must stay private
  (`#field`), an invariant held across calls, or an `instanceof` identity (errors).
- `Object.freeze` is **shallow and runtime-only**: it freezes the container, never its contents. Use
  it on a constant table other modules share, not as the immutability mechanism.
- A mapping whose keys arrive as data is a **`Map`**; keys you typed are field names and stay an
  object. A `#private` field is invisible to `JSON.stringify` and `structuredClone`: give a class
  that must serialise a `toJSON`.
- Absence: **`undefined` for "not provided" in your own code**, `null` only where JSON or a host API
  defines it, converted at the edge, and `x == null` for the test, the one loose comparison to keep.
- Escalate to: `zod` or `valibot` for a boundary with many shapes, in a project that has an install
  step; never inside a host that has none.
- Model default: **overrides.** Left alone a model writes a class with public mutable fields for
  every record, or believes `Object.freeze` is deep.

## Modules, encapsulation, DRY

- **Named exports only.** No default export, except the one a host demands. A module exports what
  another module imports, nothing else; no `@private` tags on the rest.
- **No `export let`.** Module state is a `const` holding an object, with an accessor if it must
  change. **No import cycles** (`export … from` makes one too).
- **No barrel files** inside an application. A published package has one entry file, and
  `package.json` `exports` is its only real boundary.
- **Dependencies by parameter at the shell, by import for pure helpers.** The clock, the filesystem,
  the process runner and `fetch` come in as parameters with the real ones as defaults. A module
  never reads `process.env` or the host's module deep inside.
- **Lean toward duplication** (AHA: Avoid Hasty Abstractions; duplicate once, wince at twice,
  extract at three, and extract a shape you can name). A shared helper lives beside its users and is
  named for what it does: `time.js`, never `utils.js`.
- Encapsulation order of preference: unexported module scope, then a closure or factory, then a
  `#private` class field. An `_underscore` is a comment, not a boundary.
- Model default: **overrides, actively.** A model asked to "clean up" extracts a `utils.js`, adds a
  barrel, and writes `export default`.

## Guard clauses and errors

- Snippets: [`guard-clauses.js`](references/snippets/guard-clauses.js),
  [`exceptions.js`](references/snippets/exceptions.js)
- A guard clause is for one happy path and one rare early-out: validate the caller's contract with
  `TypeError` (wrong type) or `RangeError` (right type, wrong value). Two equally likely branches
  are a plain `if`/`else`.
- **Throw `Error`s, only `Error`s**; never a string, never a bare object. **Always forward
  `cause`:** a custom error takes `options` and passes it second to `super()`, and sets `this.name`.
  `catch (error)` binds `unknown`; narrow with `instanceof` before reading it.
- **One root error per package, deeper leaves only once a caller must tell them apart.** A boundary
  catches what a dependency threw, wraps it in the package's class with `cause`, and lets programmer
  errors (a `TypeError` from your own bug) propagate.
- **Throw, don't return a Result.** The tools here cannot make a dropped `Result` an error. The one
  outcome-shaped return is a parser that must report several issues at once, and the snippet throws
  one error listing them all instead. A lookup whose absence is the answer returns `undefined`; one
  whose absence is a bug throws.
- An empty `catch` carries a comment saying why. `return await` inside an `async` function, so the
  caller stays in the stack trace. Inside implementation code `assert` is not a guard: throw a typed
  error.
- Model default: **mostly confirms.** The gaps are a rethrow that drops the original
  (`throw new Error(e.message)`), a `catch` that only logs, and `.catch(() => {})`.

## Async, cancellation, HTTP

- Snippets: [`async-fanout.js`](references/snippets/async-fanout.js),
  [`http-retry.js`](references/snippets/http-retry.js)
- `async`/`await`; no `.then` chains. `Promise.all` **rejects on the first failure and leaves its
  siblings running**, like Python's `gather`. The fix is a shared `AbortSignal`: every child takes a
  signal and the first failure aborts it. `Promise.allSettled` where partial results are wanted; it
  cancels nothing, by design.
- **Every wait on something outside the process has a deadline.** `AbortSignal.timeout(ms)` per
  attempt, joined to the caller's signal with `AbortSignal.any([…])`; a host's process runner gets
  its own `timeout` option. A promise that never settles reports nothing: top-level `await` exits
  with code 13, and a test run hangs until it is given `--test-timeout`.
- **A floating promise is the failure the gate mostly cannot see.** `tsc` does not flag it; Biome's
  `noFloatingPromises` catches calls to declared `async` functions but not calls through a callback
  or host object typed only in JSDoc. So: `await` it, or `void p.catch(report)` on purpose.
  `array.forEach(async …)` does not wait.
- A deliberately sequential `await` in a loop (rate limiting, a polite client) says so in a comment.
- **A concurrency cap is a few lines**: inline `mapLimit` in the snippet; `p-limit` where npm is
  available. **Retry only transient answers** (429, 502, 503, 504, network failure), never a 404 or
  403; full-jitter exponential backoff; honour `Retry-After`; retry _inside_ any throttle, not
  around it; a caller's abort is not a failure to retry.
- Model default: **partial.** It writes the syntax correctly and omits the deadline, the signal and
  the `Retry-After`; it also expects `Promise.all` to cancel.

## Dates, times and timezones

- Snippet: [`references/snippets/dates.js`](references/snippets/dates.js)
- Default: **an instant is epoch milliseconds** (or a `Temporal.Instant` where the runtime has
  `Temporal`, which is Stage 4 and in Node 26, Chrome 144, Firefox 139, Safari 27.3). **Parse text
  only when it names its offset**: `new Date("2026-03-29")` is UTC midnight and
  `new Date("2026-03-29T01:30")` is **local** time, both silently. `Date` never throws on garbage;
  it returns `Invalid Date`, so check `Number.isNaN(d.getTime())`.
- **Elapsed time is arithmetic on instants.** `setDate(getDate() + 1)` is a wall-clock day: across a
  spring-forward it elapsed 23 hours (measured). A calendar day is `Temporal` or an explicit rule,
  never `Date`'s local setters.
- Convert to a wall clock **only to display**, with `Intl.DateTimeFormat({ timeZone })`. The zone is
  a parameter, so no result depends on the machine, and a suite needs no `TZ` juggling.
- Tests: known answers at real transitions, worked out by hand and asserted literally.
- Don't: a date library for new code on a runtime that has `Temporal`; `Date.now()` called inside
  logic (pass the clock in).
- Model default: **overrides.** It parses offset-less strings and adds `24 * 3600 * 1000` or
  `setDate(+1)` without noticing that they differ.

## Settings and secrets

- Snippet: [`references/snippets/settings.js`](references/snippets/settings.js)
- Default: `loadSettings(env)`, **a pure function** from an environment object to one validated,
  frozen settings object, **called once at the entry point** with `process.env` and passed down.
  Collect every problem and throw one `ConfigurationError`. A secret is wrapped (`Secret`) so a
  stray log shows `[secret]`; that masks accidents, not a determined reader.
- Built in on current Node: `process.loadEnvFile`, `--env-file`, `util.parseEnv`, `util.parseArgs`.
  `dotenv` and `commander` are not needed for a small tool.
- **A deliberate difference from the Python skill:** no module-level singleton built at import. In
  ES modules, import-time work makes a module untestable without editing `process.env`, and a host
  may load a module without running it for real.
- Model default: **overrides.** It reads `process.env.X` wherever it needs X and adds `dotenv`.

## Types in JSDoc

- Snippet: [`references/snippets/jsdoc-types.js`](references/snippets/jsdoc-types.js)
- Default: **`checkJs` project-wide with `strict: true`**, including `noImplicitAny` and
  `strictNullChecks`. A file with every parameter annotated joins a stricter list and never leaves
  it. A host that forces one option off is a recorded exception, not a precedent.
- `@typedef` and `@callback` name a shape once; `@import { T } from "./x.js"` pulls a type with no
  runtime import; `@template T` says "same type out as in" (without it the result is `any`);
  `@satisfies` checks without widening. Write `{unknown}`, then narrow.
- **In a `.js` file `let x = null` and `const xs = []` are `any`, silently, even under `strict`.**
  Annotate them (`/** @type {string | null} */`, `/** @type {string[]} */`).
- **`any` in JSDoc is invisible to `tsc` and to Biome.** `{any}`, `{*}`, `{Function}` and `{Object}`
  pass the gate. Search for them yourself:

  ```shell
  rg -n --pcre2 '@(param|type|returns?|typedef|property)\s*\{[^}]*\b(any|Object|Function|object)\b[^}]*\}|\{\*\}' .
  ```

- **`@ts-expect-error <reason>`, never `@ts-ignore`**: it fails when the error goes away. Say it in
  a test that passes a wrong type on purpose. Don't use TypeScript syntax (`interface`, `x as T`,
  `!`) in a `.js` file; it is a syntax error there.
- Model default: **partial.** It annotates parameters and leaves `null` and `[]` initialisers, catch
  variables and `{Object}` unexamined.

## Naming, layout, comments

- kebab-case files. `.js` extension and the `node:` prefix in every import. ES modules, not
  CommonJS. One concern per module, named for what it does.
- A JSDoc comment says what the signature cannot: **units** (ms or s), **what it throws**
  (`@throws`), **the invariant it relies on**, and the verb: "Returns…", "Parses…". Do not restate a
  type in prose. A comment that says why beats one that says what.
- Tests live in a `tests/` tree, not beside the source (see the testing skill for why).
- Model default: **mostly confirms.**

## Refactoring a JavaScript module

The procedure is `python-refactor-audit`'s: baseline, checkpoint, one property per commit, verify,
checkpoint; entry-point tests frozen; the edited test must fail when the production change is
reverted; stop when the structure is not impeding the work. Its text calls itself language-neutral.
The JavaScript parts: count the shape first with the error total from `tsc --noEmit`, a Biome
diagnostic total per rule, and `rg -c` for the shape being removed (a string-keyed lookup, an
`export let`, a JSDoc `any`); the second oracle for a change the suite cannot see is a captured run
of the shell's scenarios before and after; "revert and the test must fail" is
`git checkout <base> -- <file>`, the test, then restore.

## Constrained runtimes: code a host loads

For a mod, plugin or extension loaded by an app's own JavaScript shell, with no Node and no bundler.
Full detail: [`references/constrained-runtimes.md`](references/constrained-runtimes.md).

- **Probe the globals before relying on one** (`fetch`, `AbortSignal.any`, `Temporal`,
  `structuredClone`); record the answer beside the `tsconfig`. What a host provides is a fact about
  the host, not about JavaScript.
- **No npm at run time: a dependency is code you write or vendor.** Write the thirty-line helper.
- **One file imports the host module**; everything else is handed it. That is what lets the tests
  run under Node on a stub.
- **One default export, the one the host requires**, a thin class over pure modules that import
  nothing from the host.
- Never `process.exit`. No side effects at load. Module state does not survive a reload.
- Model default: **overrides.** It reaches for Node APIs and npm packages the host does not have.

## Full rationale

[`references/rationale.md`](references/rationale.md): every source, what it said, what was measured
and on which version, and what could not be verified. Section numbers are stable references.

## Starter snippets

`references/snippets/` has one real, Biome-clean, `tsc --checkJs --strict`-clean file per pattern,
each with its own `node:test` tests, so `node --test <file>` runs it. Copy one, don't adapt a
tutorial.

## Editing this skill

This file is _copied_ into `~/.agents/skills/javascript-conventions-taudelta` at install time, never
symlinked, so **editing the deployed copy is local drift** and reaches no other machine. Edit the
source in the repo this was installed from, push, and update the installed copy with whatever
installed it (the `skills` CLI:
`skills add <that source> --global --skill javascript-conventions-taudelta`; another installer: its
own update command). If you installed it from someone else's repo, open an issue or a pull request
there instead.
