# Constrained runtimes: JavaScript that runs inside a host

For code that is loaded by an application's own JavaScript shell rather than by Node or a browser:
an app's mod or plugin system, an editor extension host, an embedded engine. The defaults in
[`../SKILL.md`](../SKILL.md) hold; this file is what changes when the host, and not you, decides
what exists. The worked case is a desktop terminal app whose mods are ES modules loaded as they are,
with a small Node-like module set (file reads, `os`, `process`, `net`, a WebSocket), a global
process runner, and a UI module; types are JSDoc checked by `tsc --checkJs`, tests run under Node
against a stub of the host.

Nothing here is a claim about a particular host's engine. **Probe first** (below).

## What changes

- **There is no npm at run time, so a dependency is code you vendor and own.** The Python rule "a
  stdlib-only script has no install step" becomes: whatever the host loads is the whole program. A
  small helper is written, not imported: `p-limit` is 120 lines plus a dependency (`rationale.md`
  §4), a retry loop is thirty. A helper too big to own is a signal that the logic belongs outside
  the host, behind its process runner.
- **No build step means no TypeScript, no JSX, no bundler-resolved specifiers.** Imports are
  relative paths with the `.js` extension, or a bare specifier the host defines. Airbnb's "do not
  include JavaScript filename extensions" (§10.10) is a bundler habit and breaks here.
- **The host's own module is the I/O boundary, so only one file imports it.** An adapter module
  re-exports the few host functions the code uses (`exec`, a file read, `home`); everything else
  receives the host as a parameter. That is the same rule as injecting a clock, and it is what makes
  the next point possible.
- **One default export is allowed: the one the host requires.** A view class the host instantiates
  is the only exception to named-exports-only, and it is a thin class that calls into pure modules
  (`motion.js`-style: no host imports, so the tests run it under Node).
- **Module-level state does not survive a reload, and a reload is routine.** Anything the user
  should keep goes through the host's storage; module scope holds only what can be rebuilt.
- **Guard side effects at load.** A host may load a module to check it (a "check" or "dry run" mode)
  and run its `init` for real. Put no process-spawning, no file-writing and no listening at module
  scope, and find out whether the host offers a flag to ask "am I being checked".
- **Never `process.exit`.** It ends the host. Throw; let the host report it.
- **Timeouts are the host's too.** A process runner usually has its own `timeout` option and a
  default: pass it explicitly instead of wrapping the call in a second timer. A host call without a
  deadline can hold the UI's attention forever (`rationale.md` §4).
- **A host may end a script that runs too long, and say nothing.** Some embedders interrupt a
  stretch of script past a time budget with an exception the script cannot catch, or drop the task:
  no `catch`, no `finally`, no log, and anything waiting on the task waits for good (a `busy` flag
  stays set, a panel stays on "loading"). Measured in one such host, 2026-12-21: 300 ms went through
  and 600 ms did not, and an already settled promise did not start a new stretch where a timer or a
  host call did. So **a long job is a series of short ones**: cut the input into pieces, check the
  clock between them, and `await` a real timer or host call when a slice has used a small share of
  the budget (60 ms of a limit near 500). A parse of a few megabytes is such a job.
- **Do the counting in the host's native code.** A character loop, a `for…of` over a string, a regex
  split with the `u` flag and `codePointAt` in a loop were each most of the budget for two megabytes
  in that host, where its own `Buffer.byteLength` took 2 ms and a plain `split("\n")` nothing. Check
  `typeof globalThis.Buffer` and similar by probe, use the native function where there is one, keep
  a portable fallback for the engines the tests run on, and test both against a reference
  (`TextEncoder` in Node). **Time it in the host itself**: a WebAssembly build of the same engine,
  or Node, is the wrong ruler.
- **A host that forces a `strict` option off** (for example `strictNullChecks`, because a view
  assigns its state in `init`) is a documented exception to `SKILL.md`, recorded where the
  `tsconfig` is, not a license to loosen the rest.

## Probe before relying on a global

Write one throwaway module the host loads, have it report the answer, and record the result next to
the `tsconfig` so nobody re-derives it:

```js
// probe.js: loaded once, in the host
const names = ["fetch", "AbortController", "AbortSignal", "structuredClone", "queueMicrotask", "setTimeout", "TextEncoder", "URL", "Intl", "Temporal"];
export const present = Object.fromEntries(names.map((name) => [name, typeof globalThis[name]]));
export const signalApis = typeof AbortSignal === "undefined" ? [] : ["timeout", "any"].filter((n) => typeof AbortSignal[n] === "function");
```

What the answers decide: `AbortSignal.timeout` and `any` present means the HTTP and fan-out snippets
run as written; absent, use `setTimeout` plus a controller you abort yourself. `Temporal` present
means use it for calendar arithmetic; absent, stay on epoch milliseconds and `Intl`
(`snippets/dates.js` needs neither). `fetch` absent means network work goes through the host's
process runner (`curl`, a CLI) or its own socket module, and the retry snippet's `deps.fetch` is
that function.

## Types for a host you do not control

- **Copy the host's own declaration files into the repo** (a documented step, rerun on upgrade), and
  map the host module to them in `tsconfig` `paths`, so the check runs where the host is not
  installed. Never retype the host's API by hand.
- **Say more exactly where the host's types are loose** in a small overlay file merged by
  declaration, not by editing the copy.
- **A host that types a method in a way TypeScript misreads** (a method named `new`, written
  unquoted) gets a quoted overload in the overlay.
- Tests stub the host against the same declarations: `snippets/host-stub.js` in the testing skill.

## Tests, from outside the host

Tests run under Node, on a stub, in the fast tier:
[`javascript-testing-conventions-taudelta`](../../javascript-testing-conventions-taudelta/SKILL.md).
The two things only the running host can show are checked there, not here: **what one module tells
another through the host's own channel**, and how a view _looks_. Say so in the repo's instructions,
so a green Node run is not read as proof of either.
