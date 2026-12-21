# Full rationale: JavaScript design and style defaults

The evidence behind [`../SKILL.md`](../SKILL.md). Every source below was cloned into the shared
research library on 2026-12-21 and read as code and text, not summarised from memory or from a
search result; paths are relative to `$RESEARCH_HOME/repos/<entry>/` and the entry names are the
library's. Where a claim was measured rather than read, it says what was run and on which version. A
claim that could not be verified is marked **unverified** and collected in §12.

This is the JavaScript counterpart of `python-conventions-taudelta`'s rationale, and it keeps that
file's questions: for each, what the JavaScript community settled on, and where and why it differs
from Python's answer. Tool configuration (which Biome rules, which `tsconfig`) belongs to whatever a
repo uses to enforce its standards; §9 only names the rules that encode a default here.

## Sources

| Entry                                              | Read                                                                              | Why                                              |
| -------------------------------------------------- | --------------------------------------------------------------------------------- | ------------------------------------------------ |
| `github.com--nodejs--node` @ `195e9661`            | `doc/api/{test,assert,errors,cli,globals,packages,module,util,process}.md`        | what the runtime itself documents and recommends |
| `github.com--goldbergyoni--nodebestpractices`      | `sections/{errorhandling,testingandquality,projectstructre}/*.md`                 | the community's long-running Node checklist      |
| `github.com--google--styleguide`                   | `jsguide.md` (§3.4, 5.8, 5.10, 5.11, 7.8)                                         | a large-codebase style guide, named exports      |
| `github.com--airbnb--javascript`                   | `README.md`, `packages/eslint-config-airbnb-base/`                                | the most-copied guide; what it got wrong         |
| `github.com--standard--standard`                   | `README.md`, `package.json`                                                       | the zero-configuration guide                     |
| `github.com--sindresorhus--eslint-plugin-unicorn`  | `docs/rules/*.md`                                                                 | what the community encodes as lint               |
| `github.com--biomejs--website`                     | `src/content/docs/en/{introduction,internals,linter/rules}/`                      | the lint and format tool this family uses        |
| `github.com--typescript-eslint--typescript-eslint` | `packages/eslint-plugin/docs/rules/*.mdx`                                         | the typed lint rules Biome only partly has       |
| `github.com--microsoft--TypeScript-Website`        | `packages/documentation/copy/en/{javascript,release-notes}/`                      | JSDoc and `checkJs` as documented                |
| `github.com--denoland--std`                        | `.github/{CONTRIBUTING,ARCHITECTURE}.md`, `async/retry.ts`                        | a standard library's module and API shape        |
| `github.com--supermacro--neverthrow`               | `README.md`                                                                       | the Result-type argument                         |
| `github.com--sindresorhus--p-limit`                | `index.js`, `package.json`                                                        | what a "small" async dependency costs            |
| `github.com--tc39--proposal-temporal`              | `README.md`                                                                       | `Temporal`'s status                              |
| `github.com--kentcdodds--kentcdodds.com`           | `services/site/content/blog/{aha-programming,testing-implementation-details}.mdx` | AHA, and testing what a thing does               |
| `github.com--gaearon--overreacted.io`              | `public/goodbye-clean-code/index.md`                                              | the cost of removing duplication                 |
| `github.com--fastify--fastify`                     | `docs/Guides/Testing.md`                                                          | factory plus server entry point, tested by node  |

Also cloned and consulted only for existence, version and recency: `colinhacks--zod` (4.6.7),
`fabian-hiller--valibot` (1.6.0), `sindresorhus--type-fest`, `sindresorhus--p-retry`,
`testing-library--testing-library-docs`.

## 1. Data modeling

**Default: a plain object with a JSDoc type, built by a validating factory, for anything crossing a
boundary; a discriminated union for variants; a class only for state that must stay private.**

- **There is no `dataclass`, and that decides the question.** Python's six options all produce a
  class. JavaScript's natural record is the object literal, and `tsc --checkJs` types it from a
  `@typedef`. A class earns its place only for what a literal cannot do: private state, an invariant
  held across method calls, an `instanceof` identity (every error). The Google guide's class rules
  are about classes that exist; none argues for making one per record
  (`google--styleguide/jsguide.md` §5.4).
- **`Object.freeze` is shallow and runtime-only; `Readonly` is what `tsc` enforces.** Measured
  2026-12-21 on Node 26.13: `Object.freeze({ list: [1], inner: { a: 1 } })` still accepts
  `list.push(2)` and `inner.a = 2` (test in `snippets/data-modeling.js`), the same one-level limit
  as Python's `frozen=True`. So the type carries the guarantee (`Readonly<…>`, `readonly T[]`), and
  `Object.freeze` is for a constant table other modules share, where an accident would corrupt them.
- **`#private` is truly private and invisible to serialisation.** Measured: a class with `#n` gives
  `JSON.stringify(p) === "{}"`, `Object.keys(p)` is empty, and `structuredClone` returns an object
  whose getter is gone (a local probe, not shipped). So a `#field` is right for a cache or a client
  and wrong for anything that must round-trip; give such a class a `toJSON`. An underscore prefix is
  convention only, and Airbnb's `no-underscore-dangle` (README §23.4) is the opposite instinct.
- **A mapping keyed by data is a `Map`.** An object keyed by `"__proto__"` changes its own prototype
  instead of storing the key (measured, `snippets/data-modeling.js`). Keys the author types are
  field names and stay an object: the same test as the Python skill's "dict versus record".
- **Parse, don't validate, by hand where there is no dependency.** The factory in `data-modeling.js`
  is the analogue of a frozen dataclass's `__post_init__`. Where an npm install is available, `zod`
  (4.6.7, last commit 2026-12-19) and `valibot` (1.6.0, 2026-12-20) are both live and are the
  escalation for a boundary with many shapes; neither can be assumed inside a runtime without npm
  (§11).
- **Discriminated unions are the JavaScript spelling of Python's tagged variants.** A `kind` literal
  plus a `switch` ending in an `assertNever(x: never)` makes tsc fail when a variant is added and
  one branch is missed. The TypeScript handbook documents `@typedef` unions and `never` narrowing
  for JS files (`TypeScript-Website/.../javascript/JSDoc Reference.md`, `@typedef` and `@type`
  sections).
- **`null` versus `undefined`.** Unicorn's `no-null` argues for one absence value
  (`unicorn/docs/rules/no-null.md`); Google's guide allows both and blesses exactly one loose
  comparison, `== null` (§5.10.1); Airbnb and Biome's `noDoubleEquals` (`ignoreNull: true` by
  default) agree. The ruling here is the moderate one: `undefined` for "not provided" in your own
  code, `null` only where JSON or a host API defines it, converted at the edge, and `== null` for
  the test. Not a hard ban, because the data a boundary hands you will contain both.

## 2. Encapsulation, modularity, DRY

- **Named exports, no default export.** Google §3.4.2.1 forbids default exports, "which can lead to
  inconsistencies in naming across modules". Airbnb §10.6 says the opposite ("prefer default export
  over named export" for a single export) and is the one to discount: it also says "do not include
  JavaScript filename extensions" (§10.10), which was right behind a bundler and is wrong for native
  ES modules, where the extension is part of the specifier (Node `doc/api/esm.md`, "Mandatory file
  extensions"). Biome's `noDefaultExport` exists but is not in the recommended set (rule page: "This
  rule isn't recommended"). The one default export a repo may have is one a host demands (§11).
- **A module exports only what another module uses**, with no `@private` tag on the rest (Google
  §3.4.2: "Symbols are only exported if they are meant to be used outside the module").
- **No mutable exports.** Google §3.4.2.2 and Airbnb §10.5 agree: do not mutate an exported binding;
  export an accessor instead. This is the JavaScript form of the Python skill's module-singleton
  caveat, and it is why module-level state is a `const` holding an object, never an `export let`.
- **No cycles.** Google §3.4.3: "Do not create cycles between ES modules, even though the ECMAScript
  specification allows this", and warns that `export … from` makes one too. Biome's `noImportCycles`
  is available (project domain, not recommended).
- **Barrel files only as a package's one entry point.** Deno std's rule is the clearest statement
  found: each package has a `mod.ts` that "export[s] all public symbols"; every other file is named
  for the API it implements, and files export "APIs that are highly likely to be used together"
  (`denoland--std/.github/ARCHITECTURE.md`, "File Structure" and "Minimal Exports"). A barrel inside
  an application only adds an import-cycle risk; Biome's `noBarrelFile` is performance-domain,
  opt-in.
- **`package.json` `exports` is the one real encapsulation boundary a published package has.** Node
  documents it: with `exports` defined, "all subpaths of the package are encapsulated", and it is
  "not a strong encapsulation" because an absolute path still loads (`node/doc/api/packages.md`).
  Underscore-prefixed files are not a boundary.
- **Dependencies by parameter at the shell, by import for pure helpers.** Fastify's own testing
  guide splits `app.js` (a `build(opts)` factory) from `server.js` (the thing that listens), and
  tests the factory with `inject` instead of a socket (`fastify/docs/Guides/Testing.md`, "Separating
  concerns makes testing easy"). Node's mock-timer API documents its limit: "Destructuring functions
  such as `import { setTimeout } from 'node:timers'` is currently not supported"
  (`node/doc/api/test.md`, Timers), and module mocking is heavier than a parameter. So the clock,
  the filesystem, the process runner and `fetch` are passed in, with the real ones as defaults.
- **DRY: the JavaScript community reached the Python skill's answer independently, with more
  voices.** Kent C. Dodds' "AHA Programming" (Avoid Hasty Abstractions) cites Sandi Metz ("prefer
  duplication over the wrong abstraction") and adds "Optimize for change first"
  (`kentcdodds.com/.../aha-programming.mdx`). Dan Abramov's "Goodbye, Clean Code" is the worked
  failure: he removed all duplication from a drawing module, "the code is half the total size", and
  "later we needed many special cases… whereas with the original 'messy' version such changes stayed
  easy as cake" (`overreacted.io/public/goodbye-clean-code/index.md`). The rule stays: duplicate
  once, wince at twice, extract at three, and extract a shape you can name.
- **A shared helper lives next to its users and is named for what it does.** `time.js`, not
  `utils.js`: Deno names a file for "the main API that it implements" (ARCHITECTURE.md). A
  `utils.js` or `helpers.js` at the root is where abstractions go to be wrong.

## 3. Guard clauses, errors, and what a boundary catches

- **Guard clauses mean the same thing they do in Python** (Fowler's asymmetry test, taken from the
  Python rationale §3, not re-derived). JavaScript adds two details: `TypeError` for a wrong type
  and `RangeError` for a right type with a wrong value are the built-in classes callers already
  catch, and `== null` is the one loose comparison to keep.
- **Throw `Error`s, only `Error`s.** Google §5.8.2 ("never throw string literals or other objects.
  Always use `new`"; "Promise rejection values" too), nodebestpractices ("Use only the built-in
  Error object"), Biome `useThrowOnlyError` (style, not recommended) and typescript-eslint's
  `only-throw-error` and `prefer-promise-reject-errors` all say it. Measured 2026-12-21:
  `tsc --checkJs --strict` does **not** flag `throw "a string"`; Biome flagged it only with
  `useThrowOnlyError` enabled (a local probe, not shipped). So it is a lint-rule or review item, not
  a type error.
- **Always forward `cause`.** `new Error(msg, { cause })` is standard; Node documents
  `options.cause` (`node/doc/api/errors.md`). Unicorn's `custom-error-definition` requires a
  subclass constructor to accept `options` and pass it second to `super()`, and set `this.name`;
  Biome has `useErrorCause` (style, not recommended); Deno's `RetryError` sets `cause` to the last
  failure (`denoland--std/async/retry.ts`). Measured: a class field `name = "X"` creates an own
  enumerable `name` that appears in `Object.keys` and `JSON.stringify` of the error; the community
  pattern, assigning `this.name` in the constructor, does too, so neither is hidden and neither
  matters unless an error is serialised, where a `toJSON` is the answer.
- **A shallow hierarchy.** nodebestpractices: "extend the built-in Error object only once with an
  AppError for all the application level errors… No need to extend the Error object multiple times
  (one for each error case, such as DbError, HttpError)" (`useonlythebuiltinerror.md`). That is the
  Python skill's "one root, deeper leaves only once a caller discriminates", from a Node source.
  JavaScript has single inheritance, so the Python trick of a leaf inheriting a stdlib class too is
  unavailable; a `name` check (`TimeoutError` from `AbortSignal.timeout`) or a `code` field plays
  it.
- **Operational versus programmer errors, and what a boundary catches.** nodebestpractices
  (`operationalvsprogrammererror.md`): an operational error (the service was down) is handled and
  reported; a programmer error (reading a property of `undefined`) means the state is suspect and
  the right move is to fail loudly. The boundary catches the first kind, wraps it in the package's
  own class with `cause`, and lets the second propagate. A `catch (error)` binds `unknown`
  (typescript-eslint `use-unknown-in-catch-callback-variable` for promise callbacks): narrow with
  `instanceof` before reading anything.
- **Throw by default; a Result type is not the default here.** Three independent reasons. Google
  §5.8.2: "Prefer throwing exceptions over ad-hoc error-handling approaches (such as… returning an
  object with an error property)". `neverthrow`'s own README recommends installing a separate ESLint
  plugin so that results are not silently dropped ("a porting of Rust's `must-use`",
  `neverthrow/README.md`, "Recommended: Use `eslint-plugin-neverthrow`"), and the family's gate
  (Biome plus `tsc`) has no equivalent: a dropped `Result` compiles and lints clean. And the Python
  skill's rationale already records the Result camp as a dissent worth knowing, not adopting. The
  one return-an-outcome shape kept is the parser that must report several issues at once (the
  Pydantic exception in the Python skill), and `settings.js` throws one error listing them all
  instead.
- **Empty `catch` needs a comment** (Google §5.8.2.1), and the try/`fail()`/empty-catch test idiom
  is called out as a bug there: the `fail` throws inside the `try`, is caught, and the test passes.
  Use `assert.throws`/`assert.rejects`.
- **`return await` inside an async function** keeps the caller in the stack trace. nodebestpractices
  (`returningpromises.md`) says to always `await` before returning a promise; typescript-eslint's
  `return-await` rule documents the same stack-trace benefit. The cost is one microtask tick.
  Unicorn's `no-useless-promise-resolve-reject` is the inverse: do not wrap a value in
  `Promise.resolve` or `Promise.reject` inside an async function, just `return` and `throw`.
- **`assert` is not stripped.** Unlike Python's `-O`, Node's `node:assert` always runs, so the
  Python rule "assert is only for can't-happen" loosens to "assert is for invariants and tests".
  Deno still forbids it in implementation code ("Do not use assertions from `@std/assert` to assert
  values in implementation code. Instead, check values inline", `CONTRIBUTING.md`), because an
  `AssertionError` tells a caller nothing about their mistake. Adopt Deno's rule: guard with a typed
  error.

## 4. Async, cancellation, HTTP

- **`async`/`await`, not `.then` chains.** nodebestpractices ("Use Async-Await or promises for async
  error handling"), Biome `useAwaitInsteadOfThen` (nursery). Airbnb's ban on `await` in loops
  (`no-await-in-loop`, `packages/eslint-config-airbnb-base/rules/errors.js`) and on `for…of` (README
  §11.1) are the parts to discount: the first is right when the awaits are independent and wrong
  when the order is the point (rate limiting, polite clients); Biome keeps `noAwaitInLoops` opt-in
  (performance domain) and _also_ prefers `for…of` to `forEach` (`noForEach`, complexity, opt-in),
  the reverse of Airbnb. A deliberate sequential loop gets a one-line comment saying why.
- **`Promise.all` is `gather`, not `TaskGroup`.** It rejects on the first failure and leaves
  siblings running. The JavaScript fix is cancellation by signal, not a different primitive: every
  child takes an `AbortSignal`, and the first failure aborts it (`snippets/async-fanout.js`,
  tested). Where partial results are wanted, `Promise.allSettled` is the stdlib form and cancels
  nothing, by design.
- **`AbortSignal` is the cancellation contract.** `AbortSignal.timeout(ms)`, `AbortSignal.any([…])`
  and `signal.throwIfAborted()` are documented Node globals (`node/doc/api/globals.md`). Measured
  2026-12-21: the reason after a timeout is a `DOMException` named `TimeoutError`, after a manual
  abort it is `AbortError`, and `AbortSignal.any` carries the first reason. Deno's `retry()` takes
  the same `signal` and checks it "before each attempt and during the delay between attempts"
  (`denoland--std/async/retry.ts`).
- **A concurrency cap is twenty lines or a dependency.** `p-limit` 7.3.3 is 120 lines of `index.js`
  plus one dependency (`yocto-queue`) and needs Node ≥ 20. In an application with npm, take it; in a
  runtime without, the inline `mapLimit` in the snippet is the same job, and is what this skill
  ships.
- **A never-resolving promise has no failure signal, so every external wait has a deadline.**
  Measured 2026-12-21 on Node 26.13: a top-level `await new Promise(() => {})` exits with code 13
  and "Warning: Detected unsettled top-level await"; an unhandled rejection exits 1, the documented
  default `--unhandled-rejections=throw` (`node/doc/api/cli.md`); and `node --test` with one test
  whose promise never settles **hung past two minutes** until run with `--test-timeout=1500`, then
  reported `test timed out after 1500ms`. So a test run always carries `--test-timeout` and an
  external call always carries a deadline.
- **A floating promise is the failure the toolchain mostly cannot see.** Measured 2026-12-21 with
  the family's own Biome 2.6.11 and `tsc` 7.1.2: `tsc --checkJs --strict` reports nothing for a bare
  `load();` call. Biome's `nursery/noFloatingPromises` flagged calls to an `async` function, a
  function returning `Promise.resolve()`, and a class method, even across files, in `.js` files with
  no TypeScript; it did **not** flag a call through a parameter typed only by JSDoc
  (`@param {() => Promise<void>} cb; cb();`) or through a host object typed in JSDoc. A call into a
  host's API typed by a `.d.ts` Biome cannot resolve was not tested (§12). So: `await` it, or write
  `void p.catch(report)`, and treat "no lint hit" as weak evidence.
- **HTTP: `fetch` with an injected implementation, a deadline per attempt, jittered retry on a
  narrow set, `Retry-After` honoured.** The Python skill's rules carry over unchanged (AWS's jitter
  argument and the 429/502/503/504 set are language-neutral); what is JavaScript-specific is that
  `fetch` has no timeout by default and the idiom is `AbortSignal.timeout(ms)`, combined with the
  caller's signal through `AbortSignal.any`. `p-retry` 9.0.0 and Deno's `retry()` are the library
  forms; the snippet is the hand-rolled one for runtimes without them.

## 5. Dates, times and timezones

- **An instant is epoch milliseconds (or a `Temporal.Instant`), accepted from text only with an
  offset.** Measured 2026-12-21 on Node 26.13 with `TZ=Europe/Bucharest`: `new Date("2026-03-29")`
  parses as UTC midnight; `new Date("2026-03-29T01:30")` parses as **local** time
  (`2026-03-28T23:30:00.000Z`); `new Date("nope")` does not throw, it gives an `Invalid Date` whose
  `getTime()` is `NaN`. The same value with `+02:00` is unambiguous. `Temporal.Instant.from` on the
  offset-less string throws `RangeError`: the standard library agrees with the rule.
- **`setDate(+1)` is a wall-clock day; `+ 86 400 000` is 24 hours.** Measured across the 2026-03-29
  spring-forward: `setDate(getDate() + 1)` elapsed **23** hours and `+ 24 h` elapsed 24;
  `Temporal.ZonedDateTime#add({ days: 1 })` also gave 23, correctly, because it adds a calendar day.
  So the Python skill's failure (a "24 hour" window spanning 23) is one `setDate` away in
  JavaScript.
- **Tests are independent of the machine's zone** when the code takes epoch milliseconds and formats
  with `Intl.DateTimeFormat({ timeZone })`. `snippets/dates.js` passes under `TZ=Europe/Bucharest`,
  `TZ=America/New_York` and the default, with known answers worked out by hand at the spring-forward
  and the repeated autumn hour. No `TZ` juggling in a suite.
- **`Temporal` is Stage 4 and shipping.** The proposal README lists Firefox 139 (2025-05-27), Chrome
  144 (2026-01-13), Node 26 (2026-05-05) and Safari 27.3 (2026-12-14); GraalJS planned. Probed:
  `typeof Temporal` is `"object"` on Node 26.13. Google §5.11.4 forbids "proposals at any stage",
  which no longer applies to a Stage 4 feature in the runtime's own docs. Default to `Temporal` when
  the runtime has it; whether a given host's JavaScript engine does is **unverified** and the first
  thing to probe (§11). `date-fns` and `luxon` are not defaults for new code on a runtime that has
  `Temporal`.

## 6. Settings and secrets

- **Read the environment once, at the entry point, into a frozen validated object, and pass it
  down.** This deliberately differs from the Python skill's eager module singleton. There the motive
  was fail-fast at import; in ES modules, work at import time makes a module untestable without
  editing `process.env` first, and a host that loads the module for inspection (§11) runs it.
  `loadSettings(env)` is pure, so a test passes an object; `main()` calls it once, with
  `process.env`, and a missing variable fails there. nodebestpractices' config guide asks for the
  same shape: "environment aware, secure and hierarchical", files plus environment overrides
  (`projectstructre/configguide.md`).
- **Collect every problem, throw once.** `settings.js` reports all invalid variables in one error.
- **Built in, in the Node versions this family targets:** `process.loadEnvFile(path)` and
  `util.parseEnv(content)` (`node/doc/api/{process,util}.md`: `loadEnvFile` stopped being
  experimental in v24.10.0 and v22.21.0, and `parseEnv` and `parseArgs` carry no stability marker),
  `--env-file`, and `util.parseArgs` for a CLI with no dependency. `dotenv` and `commander` are not
  needed for a small CLI.
- **`process.env` is read in one place.** Biome's `noProcessEnv` encodes it (style, not
  recommended).
- **A `Secret` wrapper masks accidents only**, like the Python `SecretStr`: `String()`, template
  literals and `JSON.stringify` show `[secret]`, `.reveal()` returns the value.
- **Where config lives** is the repo family's XDG rule, stated in the user's own instructions file,
  and not repeated here.

## 7. Type hygiene in JSDoc

Everything here is JavaScript checked by `tsc --checkJs` with `strict`. The family decided against
TypeScript source (no build step, a host that loads files as they are); nodebestpractices' "Use
TypeScript sparingly and thoughtfully" argues the same from the other side, that TypeScript offers
type safety and OOP constructs as "mutually-exclusive offerings" and teams use the second by
accident (`projectstructre/typescript-considerations.md`).

- **Turn it on for the project**, not file by file: `checkJs` is "the equivalent of including
  `// @ts-check` at the top of all JavaScript files"
  (`TypeScript-Website/.../tsconfig-reference/
  copy/en/options/checkJs.md`). `strict: true`,
  including `noImplicitAny` and `strictNullChecks`; a host that forces one off (an app that assigns
  state in `init`) is a documented exception, not a default.
- **The JS-only checking differences are the traps.** From the handbook's "Type Checking JavaScript
  Files": a variable initialised with `null`, `undefined` or `[]` is `any`/`any[]` "even if strict
  null checks is turned on", and unspecified type parameters default to `any`. Measured 2026-12-21
  with `tsc` 7.1.2 `--strict`: `let nothing = null; nothing = 5; nothing.toFixed()` and
  `const xs = []; xs.push(1)` pass silently. Annotate them (`/** @type {string | null} */`). The
  handbook also says object literals are "open-ended" in `.js`; `tsc` 7.1.2 under `strict` instead
  reported `Property 'b' does not exist on type '{ a: number; }'` for `o.b = 2`, so trust the
  compiler, not that page.
- **`any` in a JSDoc type is invisible to both tools.** Measured: `@param {any}`, `{Function}` and
  `{*}` raise nothing from `tsc --strict` or Biome (whose `noExplicitAny` is recommended but reads
  TypeScript annotations, not JSDoc). `{Object}` and `{object}` are `any` unless `noImplicitAny` is
  on (handbook, "Legacy type synonyms"); under `strict` `tsc` 7.1.2 did flag a property read on
  `{Object}`. The gate for `any` is a pattern search, which the SKILL gives, and a rule: write
  `unknown` and narrow.
- **`@ts-expect-error` with a reason, never `@ts-ignore`.** TypeScript 3.9's release notes introduce
  it for exactly the test that passes a wrong type on purpose, and it fails the day the error goes
  away ("Unused '@ts-expect-error' directive", reproduced here as TS2578). Biome's `noTsIgnore` is
  recommended.
- **`@import` instead of inline `import("…")` types** (handbook, "`@import`": "These tags don't
  actually import files at runtime"). **`@satisfies`** checks a value without widening it.
  **`@template`** is how a JSDoc function says "same type out as in"; without it the result is
  `any`. **`@typedef`/`@callback`** name a shape or a function type once.
- **Strictness is a ratchet, not a switch.** A file with every parameter annotated joins the strict
  list and never leaves it; the lenient pass catches the rest. That is the same discipline as the
  Python skill's "type even throwaway snippets".
- **Unsupported JSDoc to avoid:** `{!T}` non-nullable has no meaning, `{?T}` only means something
  under `strictNullChecks`, `{{ a: string, b: number= }}` does not make `b` optional; write
  `{{ a: string, b?: number }}` (handbook, "Unsupported patterns").

## 8. Naming, layout, and documentation comments

- **kebab-case file names** (the family rule, and unicorn's `filename-case` default), `.js`
  extensions and `node:` specifiers in every import (Biome's `useNodejsImportProtocol` is
  recommended; unicorn `prefer-node-protocol`). ESM, not CommonJS (unicorn `prefer-module`; Node's
  own `util.inherits` is documented Legacy).
- **One concern per module; a package's public surface is one entry file.** Deno: "Each source file
  comes with a corresponding test file" beside it, and the test name "includes the symbol in
  question and the test criteria" (`CONTRIBUTING.md`, "Test names"). This skill keeps the second and
  moves the first (testing skill): a directory a host deploys as it stands must not contain tests.
- **A JSDoc comment says what the signature cannot.** Google §7.8: parameter and return _types_
  documented, descriptions only when not obvious, method descriptions "a verb phrase… in the third
  person". Deno's order for a public symbol: description, one `@template` per type parameter, one
  `@param` each, `@returns`, then an `@example`. Add what neither says and tsc cannot check:
  **units** (`ms` or `s`), **what it throws** (`@throws`), and **the invariant** it relies on. Do
  not restate a type in prose. A comment that explains _why_ is Biome's own stated principle
  ("Document the code… especially… logic that needs an explanation", `internals/philosophy.mdx`) and
  the Python skill's.
- **The closed-over `// why` comment beats a doc page.** Everything else the user's global
  instructions say about comments carries over.

## 9. Rules that encode these defaults, if a repo enables them

Not tool configuration, which is the repo's: this is the map from a default above to the rule that
enforces it, with the measured status in Biome 2.6.11 (`biome-website/.../linter/rules/*`).

| Default                   | Biome                           | Status                 |
| ------------------------- | ------------------------------- | ---------------------- |
| throw only `Error`s       | `style/useThrowOnlyError`       | opt-in                 |
| forward `cause`           | `style/useErrorCause`           | opt-in                 |
| named exports             | `style/noDefaultExport`         | opt-in                 |
| no cycles                 | `suspicious/noImportCycles`     | opt-in, project domain |
| no barrels                | `performance/noBarrelFile`      | opt-in                 |
| no floating promises      | `nursery/noFloatingPromises`    | opt-in; partial (§4)   |
| `node:` specifiers        | `style/useNodejsImportProtocol` | recommended            |
| no `@ts-ignore`           | `suspicious/noTsIgnore`         | recommended            |
| no explicit `any` (TS)    | `suspicious/noExplicitAny`      | recommended; not JSDoc |
| env read in one place     | `style/noProcessEnv`            | opt-in                 |
| no parameter reassignment | `style/noParameterAssign`       | opt-in                 |
| `for…of` over `forEach`   | `complexity/noForEach`          | opt-in                 |

`typescript-eslint` has the typed rules (`no-floating-promises`, `no-misused-promises`,
`only-throw-error`, `return-await`) with type information; a repo on Biome does not run it, which is
the reason §4 and §7 end in "review" for the cases Biome misses.

## 10. Refactoring safely

The procedure is [`python-refactor-audit`](../../python-refactor-audit/SKILL.md), whose own text
says the loop, the oracle rules and the stopping rule "are language-neutral". It stays one skill
rather than getting a JavaScript twin, because the JavaScript-specific part is short and is one
section of the conventions skill: (1) the counts to take before the first line moves are a
`tsc --noEmit` error total, a Biome diagnostic total per rule, and `rg -c` for the shape being
removed (a string-keyed `options["x"]`, an exported mutable binding, a bare `any` in JSDoc); (2) the
second oracle for a change the suite cannot see is a captured run of the shell's scenarios before
and after, like a harness that renders a view as text; (3) the check "revert the production change
and the edited test must still fail" is `git checkout <base> -- <src files>` then the test, then
restore. Measured on nothing: this section applies the Python skill's rule and was not piloted on a
JavaScript refactor (§12).

## 11. Constrained runtimes

The detail is in [`constrained-runtimes.md`](constrained-runtimes.md). The evidence the section
rests on is the Node `module` and `test` docs (a stub for a host module can be injected two ways, a
`node_modules/<name>/` directory or `module.registerHooks`, verified), Deno's habit of putting no
assertions in implementation code, and the measured `p-limit` size above.

## 12. Not verified

- Which of `fetch`, `AbortSignal`, `AbortSignal.any`, `Temporal`, `structuredClone`,
  `queueMicrotask`, `Intl.DateTimeFormat` with `timeZone` exist in a given host's JavaScript engine.
  The skill ships a probe procedure instead of an answer.
- Whether Biome's `noFloatingPromises` resolves a call into a module typed only by a `.d.ts` mapped
  through `tsconfig` `paths`; it did not resolve JSDoc-only parameter types.
- Bun's standard-library design was not read (not cloned). Deno's std is the module-shape source.
- Matteo Collina's own writing was not read; Fastify's guide is cited as the project's, not as his.
- `eslint-plugin-neverthrow`'s behaviour was not run; only the README's claim is cited.
- Gary Bernhardt's "functional core, imperative shell" is cited through the Python rationale §4
  (cosmicpython, Google's Testing on the Toilet), not re-read.
- `sindresorhus/meta` discussion 7 (the argument behind unicorn's `no-null`) was not fetched.
- The JavaScript refactor procedure of §10 was not piloted.
