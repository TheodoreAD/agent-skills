// Data modeling defaults: a plain object with a JSDoc type, made by a factory that validates it, for
// anything that crosses a boundary; a discriminated union for variants; a class only for state that
// must stay private. See ../rationale.md §1.
import assert from "node:assert/strict";
import test from "node:test";

/**
 * An internal record. `Readonly` is what `tsc` enforces; it costs nothing at runtime.
 * @typedef {Readonly<{ sku: string; quantity: number }>} OrderLine
 */

/**
 * Builds an order line from untrusted input, so every later reader can assume it is well formed.
 * @param {{ sku: unknown; quantity: unknown }} input
 * @returns {OrderLine}
 * @throws {TypeError} when `sku` is not a non-empty string
 * @throws {RangeError} when `quantity` is not a positive integer
 */
export function orderLine(input) {
  const { sku, quantity } = input;
  if (typeof sku !== "string" || sku === "") throw new TypeError("sku must be a non-empty string");
  if (typeof quantity !== "number" || !Number.isInteger(quantity) || quantity < 1) {
    throw new RangeError(`quantity must be a positive integer, got ${String(quantity)}`);
  }
  return Object.freeze({ sku, quantity });
}

/**
 * A variant is a `kind` literal and the fields that kind has, so a `switch` narrows it.
 * @typedef {{ kind: "file"; path: string }} FileSource
 * @typedef {{ kind: "url"; href: string }} UrlSource
 * @typedef {FileSource | UrlSource} Source
 */

/**
 * @param {Source} source
 * @returns {string}
 */
export function describeSource(source) {
  switch (source.kind) {
    case "file":
      return `file ${source.path}`;
    case "url":
      return `url ${source.href}`;
    default:
      return assertNever(source);
  }
}

/**
 * Fails to type-check when a new variant is added and a `switch` forgets it.
 * @param {never} value
 * @returns {never}
 */
function assertNever(value) {
  throw new Error(`unhandled variant: ${JSON.stringify(value)}`);
}

/** A constant table is the one place `Object.freeze` earns its keep: other modules share it. */
export const LEVELS = Object.freeze(["low", "normal", "high"]);

/**
 * A class is for state that must stay private. `#count` cannot be reached from outside, and it is
 * also invisible to `JSON.stringify` and `structuredClone`, so a serialisable class says how.
 */
export class Counter {
  #count = 0;

  increment() {
    this.#count += 1;
    return this.#count;
  }

  toJSON() {
    return { count: this.#count };
  }
}

/**
 * A mapping whose keys arrive as data is a `Map`. An object keyed by `"__proto__"` changes its own
 * prototype instead of storing the key.
 * @param {[string, number][]} entries
 */
export function tally(entries) {
  const counts = new Map();
  for (const [key, amount] of entries) counts.set(key, (counts.get(key) ?? 0) + amount);
  return counts;
}

test("orderLine rejects what a later reader could not trust", () => {
  assert.deepEqual(orderLine({ sku: "widget", quantity: 2 }), { sku: "widget", quantity: 2 });
  assert.throws(() => orderLine({ sku: "", quantity: 2 }), TypeError);
  assert.throws(() => orderLine({ sku: "widget", quantity: 1.5 }), RangeError);
});

test("describeSource narrows on kind", () => {
  assert.equal(describeSource({ kind: "file", path: "/a" }), "file /a");
  assert.equal(describeSource({ kind: "url", href: "https://x" }), "url https://x");
});

test("Object.freeze is shallow: it freezes the container and not its contents", () => {
  const table = Object.freeze({ list: [1], inner: { a: 1 } });
  table.list.push(2);
  table.inner.a = 2;
  assert.deepEqual(table, { list: [1, 2], inner: { a: 2 } });
  assert.throws(() => {
    // @ts-expect-error the property is readonly; the runtime refuses it as well, in a module
    table.list = [];
  }, TypeError);
});

test("a #private field is invisible to JSON unless toJSON says otherwise", () => {
  const counter = new Counter();
  counter.increment();
  assert.equal(JSON.stringify(counter), '{"count":1}');
  assert.deepEqual(Object.keys(counter), []);
});

test("a keyed-by-data mapping is a Map, not an object", () => {
  const plain = /** @type {Record<string, unknown>} */ ({});
  const key = "__proto__"; // a key that arrived as data
  plain[key] = { polluted: true };
  assert.equal(plain.polluted, true);
  assert.equal(tally([["__proto__", 1]]).get("__proto__"), 1);
});
