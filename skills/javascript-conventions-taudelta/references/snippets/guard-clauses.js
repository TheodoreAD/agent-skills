// Guard clauses validate the caller's contract. A plain if/else keeps two co-equal branches visible.
// A lookup that can legitimately find nothing returns `undefined`; a lookup that must find something
// throws. See ../rationale.md §3.
import assert from "node:assert/strict";
import test from "node:test";

/**
 * One happy path, one rare early-out per broken precondition: guard clauses.
 * @param {unknown} value
 * @returns {number}
 * @throws {TypeError} when `value` is not a number
 * @throws {RangeError} when `value` is not a usable port
 */
export function parsePort(value) {
  if (typeof value !== "number") throw new TypeError(`port must be a number, got ${typeof value}`);
  if (!Number.isInteger(value) || value < 1 || value > 65535) throw new RangeError(`port out of range: ${value}`);
  return value;
}

/**
 * Two equally likely outcomes are a plain if/else. A guard clause here would claim one of them is
 * the exception.
 * @param {number} meters
 * @returns {string}
 */
export function distanceLabel(meters) {
  let label;
  if (meters >= 1000) {
    label = `${(meters / 1000).toFixed(1)} km`;
  } else {
    label = `${Math.round(meters)} m`;
  }
  return label;
}

/**
 * `== null` is the one loose comparison worth having: it matches `null` and `undefined` and nothing
 * else, so `0` and `""` survive.
 * @param {string | null | undefined} text
 * @returns {string}
 */
export function firstLine(text) {
  if (text == null) return "";
  return text.split("\n", 1)[0] ?? "";
}

/**
 * Absence is the answer here, so `undefined` is honest.
 * @param {ReadonlyMap<string, number>} table
 * @param {string} key
 * @returns {number | undefined}
 */
export function lookup(table, key) {
  return table.get(key);
}

/**
 * Absence here is a bug in the caller, so say so instead of letting `undefined` travel.
 * @param {ReadonlyMap<string, number>} table
 * @param {string} key
 * @returns {number}
 * @throws {RangeError} when `key` is not in `table`
 */
export function mustGet(table, key) {
  const value = table.get(key);
  if (value === undefined) throw new RangeError(`no entry for ${key}`);
  return value;
}

test("parsePort throws the error class that names the broken precondition", () => {
  assert.equal(parsePort(8080), 8080);
  assert.throws(() => parsePort("8080"), TypeError);
  assert.throws(() => parsePort(70000), RangeError);
  assert.throws(() => parsePort(1.5), RangeError);
});

test("distanceLabel handles both branches as equals", () => {
  assert.equal(distanceLabel(1500), "1.5 km");
  assert.equal(distanceLabel(40.4), "40 m");
});

test("== null catches null and undefined and spares the falsy values", () => {
  assert.equal(firstLine(null), "");
  assert.equal(firstLine(undefined), "");
  assert.equal(firstLine(""), "");
  assert.equal(firstLine("a\nb"), "a");
});

test("lookup may return undefined and mustGet may not", () => {
  const table = new Map([["a", 0]]);
  assert.equal(lookup(table, "a"), 0);
  assert.equal(lookup(table, "b"), undefined);
  assert.equal(mustGet(table, "a"), 0);
  assert.throws(() => mustGet(table, "b"), RangeError);
});
