# Herdr's engine, and the limit that ends a script without a word

## What runs a mod

Herdr's mods run in QuickJS (rquickjs over a JIT build of it, with the Node-like module set of
LLRT), not in Node and not in a browser. From the app's own source and manual, 2026-12-21:

- **Present**: ES modules, `Buffer` (a global, written in Rust; probed), `atob`/`btoa`, `crypto`,
  `fetch`, `URL`, `performance` (from the app's manual; not each probed), `Date`, `JSON`,
  `Map`/`Set`, async functions. Probe any other global before using it.
- **Absent**: `Intl`, `TextEncoder`, `TextDecoder`, `setTimeout` (use the context's `cx.sleep(ms)`
  and `cx.timer.after`/`every`), Node's own APIs. The modules a mod may import are named without the
  `node:` prefix (`fs/promises`, `process`, `os`, `herdr`, `gpui-kit`, `gpui-base`).
- **Regex**: no lookbehind and no named groups, by choice here (the QuickJS builds the tests use
  differ); a regex with the `u` flag is slow (below).
- **A mod's task is `cx.spawn(async (cx) => …)`** and a timer is `cx.timer.every(ms, fn)`. Neither
  reports an exception that ends it: see below.

The tests run the pure core under two WebAssembly builds of QuickJS (bellard's and QuickJS-ng)
because which one Herdr tracks cannot be read from outside. A construct both accept is safe. Their
**speed is not Herdr's**: the wasm builds were two to ten times slower on the timings below.

## The limit

**A stretch of script that runs for roughly half a second without calling the host is ended, and
nothing says so.** Found 2026-12-21, when the session panel sat on "Reading the session…" forever.

Method, repeatable in ten minutes with a throwaway mod (`probing-the-live-app.md`): a task that logs
"before N" to a file, busy-waits N ms in a loop, logs "after N", for N = 100, 300, 600, 1000, … .

| stretch | result                                                          |
| ------- | --------------------------------------------------------------- |
| 100 ms  | finished                                                        |
| 300 ms  | finished                                                        |
| 600 ms  | "before 600" logged, never "after": the task was gone, no error |

So the limit is between 300 and 600 ms. Treat 300 ms as the ceiling and aim for a tenth of it.

What starts a new stretch, found with six 250 ms loops (1.5 s in all) and a different `await`
between them:

| the `await` between the loops       | result                                              |
| ----------------------------------- | --------------------------------------------------- |
| `Promise.resolve()` (a microtask)   | stalled: the stretch is the whole run of microtasks |
| a `cx.timer.after(0, …)` promise    | finished                                            |
| a host call (`writeFile`, `exists`) | finished                                            |

The ended task is not rejected, so `try`/`catch`/`finally` around it never runs. A flag set before
the work (`busy = true`) is never cleared. Every symptom below follows from that.

**So a promise that several callers share needs a way to be given up.** Sharing one load, so that
two callers never change the same state at once, is right until the engine ends that load: then
every later caller waits for good. Hand the callers `Promise.race([load, givenUp])`, where the
watchdog that notices the silence rejects `givenUp`. Drop with it whatever the load was changing in
place, because it stopped half way: the next one starts from the last state that was written out.
(Found by review 2026-12-22, in the session panel's `loadSession`.)

### A render has a tenth of it

**A `render` is ended after about 50 ms.** Measured 2026-12-22 on Windows (app 0.1.21), with
`herdr-app check` on copies of a mod whose render busy-waits: 35 ms in total passed three times out
of three, 54 ms and more was cut off every time. Unlike a task it says so: the error is
`interrupted`, with a stack, and `check` exits 1.

- **The limit is wall clock, not work done.** A busy machine cuts off a mod that is fast enough, so
  a test that runs `check` asks again on `interrupted`. A mod that is slow by itself is cut off
  every time, and that is the verdict.
- **Compute what a render draws once per input, not once per use.** A picture that three parts of
  one render each asked for was painted three times, 13 to 16 ms in all; kept with its width and
  painted again only when that changes, the render takes 5 ms.
- **To time a render**, let it throw an `Error` whose message holds the `Date.now()` differences, in
  a copy of the mod: `check` prints the message. Node is no guide: one painting took 0.1 ms there
  and 3 to 4 ms in Herdr.

### Symptoms, and how to tell it from a slow job

- A "reading…" or spinner state that never ends, while the rest of the app is responsive.
- No entry in `herdr-app status` `errors`, and none in any `catch` you add.
- **Idle CPU.** `herdr-app`'s per-thread CPU over five seconds shows nothing near one core, since
  the task is gone, not working. A slow job would be using a core.
- A trace file written before and after each host call stops at one line, and the next expected line
  never comes. The last line names the stretch that was too long.
- Works on small inputs, hangs on big ones (a 4 MiB read that is split and parsed in one stretch).

### Cutting a long job

Do the work in **pieces of about 64 Ki characters, cut after a line break**, check the clock after
each, and when 60 ms have passed `await` a pause that is a timer or a host call. One helper does
this for every long text (`eachPiece(clock, text, onPiece)`, with `clock = { now, pause }`) and is
tested on a fake clock; see `structure-and-testing.md`. A pause is cheap (an `exists` call on the
mod's own data folder, or `cx.sleep(0)`).

**Slicing the read alone is not enough.** A flow that collects every line and parses them at the end
is still one long stretch, only later. Fold each piece into the result as it comes. A panel that
read a 163 MB subagent transcript this way stayed on "Reading…". It now folds each piece at once and
starts from the place the first parse noted (`files-and-processes.md`, rule 12).

What to count as a long job: parsing or splitting a read of more than a few hundred kilobytes,
serialising a large state with `JSON.stringify` (3 ms for 290 KB; time it for yours), walking every
turn of a long session on each poll, and any loop over a collection that grows with the input.

## What is cheap and what is not, measured in Herdr's own engine

A synthetic 2 MB transcript (about 700 lines, some non-ASCII), 2026-12-21. Prefer the first column.

| a job on about 2 MB of text                     | Herdr's engine | in wasm QuickJS |
| ----------------------------------------------- | -------------- | --------------- |
| `Buffer.byteLength(text, "utf8")`               | 2 ms           | not present     |
| `text.split("\n")`                              | under 1 ms     | 2 to 4 ms       |
| `text.includes("\r")`                           | under 1 ms     | under 1 ms      |
| regex tests and `replace` passes (five of them) | 49 ms          | 170 ms          |
| `for (const c of text)` over 200 000 characters | 11 ms          | not measured    |
| the same over 4 000 000 characters              | about 230 ms   | not measured    |
| `text.split(/\r\n\|\r\|\n/u)`                   | 286 ms         | 224 to 378 ms   |
| the session panel's `feed` over all of it       | 106 ms         | 170 to 216 ms   |
| `JSON.stringify` of its 290 KB state            | 3 ms           | 173 ms          |

The lessons in each row: ask a native function (`Buffer`, `split` with a string, `includes`); do not
walk characters in script; do not split with a regex when a string will do (check for the rare
character first, then take the fast path); and a 4 MiB read is **two to four times the limit** for
anything that is not one of the fast rows, so it must be cut however fast the parser looks on 2 MB.

`utf8Length` is the worked example. The first version used `for (const point of text)` and was ended
by the limit on a 4 MiB read. The second visited the non-ASCII runs with `exec` (169 ms per 2 MB, no
better than regex passes). The third asks `Buffer.byteLength` when the engine has one and keeps a
portable regex count for the engines that do not (the test engines), and tests both against
`TextEncoder` in Node. Keep a portable fallback and test it, or the QuickJS golden runner stops
covering the path.

## What moving things cost

Measured 2026-12-25 (app 0.1.21, Windows), share of one core for the whole window.

- **Letters of a font swapped with `.frames` on one common beat are cheap**: lights that stand still
  and pass their glow along cost up to 2% of a core, 48 of them 2.6%.
- **`.loop` on `left` costs most**, because the window is drawn again all the time: about 8.6% of a
  core in all, against about 6% for the passing light, in one comparison.
- **Each change of a `.frames()` picture draws the whole window, and changes on the same tick share
  one drawing** (2026-12-22). Sixteen creatures, each with its own speed, took 19% of a core; the
  same on multiples of one 150 ms beat took 4%.
- A thing that moves often goes into a view of its own.
- So let light pass between things that stand still. An animated picture is no way out: it is not
  drawn (`api-facts.md`).

## Probing a global before relying on it

Do not trust a type file or a doc for a global. Write one probe that reports `typeof` for each name
you may use, in the engine that matters (`javascript-conventions-taudelta`'s
`constrained-runtimes.md` has the probe). Measured here: `typeof globalThis.Buffer` is `"function"`
and `TextEncoder`/`TextDecoder` are `"undefined"`, which the type files do not say.
