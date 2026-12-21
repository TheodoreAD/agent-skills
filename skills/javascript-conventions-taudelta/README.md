# javascript-conventions-taudelta

One settled answer per JavaScript design question, so sessions stop drifting.

Ask a coding agent to add a record to a JavaScript project and it writes a class with public mutable
fields. Ask it to fan out several requests and it writes `Promise.all`, with no deadline, expecting
the siblings to stop when one fails. Ask for "the date a day later" and it adds `24 * 3600 * 1000`
in one file and calls `setDate` in the next. None of these is a typo. Each one is a choice nobody
made, and the next agent copies whichever it read last.

This skill gives the agent one default for each, with the conditions under which to pick something
else. It is the JavaScript counterpart of
[python-conventions-taudelta](../python-conventions-taudelta/): the same questions, asked of what
the JavaScript community actually settled on, with a note wherever the answer differs and why.

These are one author's rulings, not a neutral survey. Where you would rule differently, fork the
skill and change the answer. The `-taudelta` suffix on the name marks it as that kind of skill.

It works with any agent that reads [Agent Skills](https://agentskills.io): Claude Code, Codex,
Cursor, Copilot, Gemini CLI and others.

## What you get

- A default per topic: data modeling, modules and encapsulation, duplication, guard clauses and
  errors, async and cancellation, HTTP retries, dates, settings and secrets, JSDoc types, layout and
  comments, refactoring, and code that runs inside an app's own JavaScript shell.
- Each topic says whether it overrides what a model would do on its own or just confirms it.
- Findings from measuring, stated where they bite. Biome's floating-promise rule does not see a call
  through a callback typed only in JSDoc; `any` written in a JSDoc type passes both `tsc` and Biome;
  `new Date("2026-03-29T01:30")` is local time and `new Date("2026-03-29")` is UTC, silently.
- Eight small files to copy, each Biome-clean, clean under `tsc --checkJs --strict`, and carrying
  its own `node:test` tests.
- A section for constrained runtimes: what changes when a host, and not you, decides which globals
  and modules exist.

## What it looks like

`Promise.all` rejects on the first failure and leaves the rest of the work running:

```js
await Promise.all(items.map((item) => upload(item))); // one fails; the others keep going
```

The skill's default is to hand every child an `AbortSignal` and abort it on the first failure, with
a deadline on every external wait, because a promise that never settles reports nothing at all.
Top-level `await` on one exits with code 13, and a `node --test` run hangs until it is given
`--test-timeout`. The fan-out snippet is that default, tested.

## Built from what was read and measured

Every rule has a source behind it, cloned and read rather than recalled: Node's own documentation,
the Node best-practices repository, the Google, Airbnb and StandardJS guides, Biome's rule pages,
typescript-eslint, the TypeScript handbook on JSDoc, Deno's standard library, and the Temporal
proposal. Where the guides disagree, the skill says which it took and why: Google and Airbnb
disagree on default exports, and Airbnb's "no file extensions" is wrong for native ES modules.
`references/rationale.md` lists what could not be verified, too.

## Install

```shell
npx skills add TheodoreAD/agent-skills --global --skill javascript-conventions-taudelta
```

It picks up on its own when the agent writes or reviews JavaScript. You can also ask directly:
"class or plain object here?", "how should this fetch time out and retry?", "how do I handle
dates?".

Tests are covered by the companion
[javascript-testing-conventions-taudelta](../javascript-testing-conventions-taudelta/) skill.

## What it touches

Nothing. It has no scripts and runs nothing. It only guides how your agent writes code.

## Read more

- [`SKILL.md`](SKILL.md): every default, its escape routes, and whether it overrides a model's
  habit.
- [`references/rationale.md`](references/rationale.md): the sources, the measurements, and what is
  unverified.
- [`references/constrained-runtimes.md`](references/constrained-runtimes.md): code a host loads.
- [`references/snippets/`](references/snippets/): one tested file per pattern.
