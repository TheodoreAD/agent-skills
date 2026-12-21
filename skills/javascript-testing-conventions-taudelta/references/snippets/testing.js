// The shapes a `node:test` file takes here: a pure core tested with plain values, a thin shell tested
// with a hand-written fake that records its calls, a table of cases as a loop, a real temporary
// directory instead of a fake filesystem, and a spy only on something the suite does not own.
// Run it with `node --test --test-timeout=10000 testing.js`. See ../rationale.md.
import assert from "node:assert/strict";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";

/**
 * The core: no I/O, no clock, no globals. A test passes values and reads a value back.
 * @param {readonly string[]} lines
 * @param {number} now epoch milliseconds
 * @returns {{ count: number; checkedAt: number }}
 */
export function summarise(lines, now) {
  return { count: lines.filter((line) => line.trim() !== "").length, checkedAt: now };
}

/**
 * The shell: asks the world for input, calls the core, hands the answer back. Its two collaborators
 * come in as parameters, with the real ones as defaults.
 * @param {string} path
 * @param {{ readText?: (path: string) => Promise<string>; now?: () => number }} [deps]
 */
export async function summariseFile(path, { readText = (p) => readFile(p, "utf8"), now = Date.now } = {}) {
  return summarise((await readText(path)).split("\n"), now());
}

// 1. The core, as a table. One test per row, each named for what it checks, so a failure says which.
/** @type {[name: string, lines: string[], count: number][]} */
const CASES = [
  ["counts non-blank lines", ["a", "b"], 2],
  ["ignores blank lines", ["a", "", "  ", "b"], 2],
  ["an empty input has none", [], 0],
];
for (const [name, lines, count] of CASES) {
  test(`summarise ${name}`, () => {
    assert.equal(summarise(lines, 0).count, count);
  });
}

// 2. The shell, with a fake that records what it was asked. A fake is a few lines you own; it breaks
//    when the real thing's contract changes, which is the point.
test("summariseFile reads the path it was given and stamps the injected time", async () => {
  /** @type {string[]} */
  const asked = [];
  const result = await summariseFile("/notes.txt", {
    readText: async (path) => {
      asked.push(path);
      return "a\nb\n";
    },
    now: () => 1_700_000_000_000,
  });
  assert.deepEqual(asked, ["/notes.txt"]);
  assert.deepEqual(result, { count: 2, checkedAt: 1_700_000_000_000 });
});

test("a failing read is not swallowed", async () => {
  const failure = new Error("EACCES");
  await assert.rejects(
    summariseFile("/x", {
      readText: async () => {
        throw failure;
      },
    }),
    failure,
  );
});

// 3. A real directory beats a fake filesystem: the suite can own its whole lifetime. `t.after` removes
//    it whether the test passed or not.
test("summariseFile against a real file in a throwaway directory", async (t) => {
  const dir = await mkdtemp(join(tmpdir(), "summarise-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const file = join(dir, "notes.txt");
  await writeFile(file, "one\ntwo\n\nthree\n", "utf8");
  assert.equal((await summariseFile(file)).count, 3);
});

// 4. A spy is for a method of something the suite does not own. Through `t.mock` it is restored when
//    the test ends; through the global `mock` it leaks until someone calls `mock.reset()`.
test("a spy records the call and restores the original", (t) => {
  const logger = { warn: (/** @type {string} */ _message) => {} };
  const warn = t.mock.method(logger, "warn");
  logger.warn("careful");
  assert.equal(warn.mock.callCount(), 1);
  assert.deepEqual(warn.mock.calls[0]?.arguments, ["careful"]);
});

// 5. Passing the wrong type on purpose is `@ts-expect-error`, which fails the day it stops being an error.
test("summarise on a non-array fails loudly", () => {
  // @ts-expect-error a string is not a list of lines: the wrong type is the scenario
  assert.throws(() => summarise("not lines", 0), TypeError);
});
