// Typing plain JavaScript with JSDoc, checked by `tsc --checkJs` under `strict`. Each block is a
// habit this skill asks for; the comment above it says what the checker would otherwise let through.
// See ../rationale.md §7.
import assert from "node:assert/strict";
import test from "node:test";

/** @import { OrderLine } from "./data-modeling.js" */

/**
 * `@typedef` names a shape once. Reading `@import` back in other files costs no runtime import.
 * @typedef {{ line: OrderLine; note?: string }} Entry
 */

/**
 * `@template` is how a JSDoc function says "the same type out as in". Without it the result is `any`.
 * @template T
 * @param {readonly T[]} items
 * @returns {T | undefined}
 */
export function first(items) {
  return items[0];
}

/**
 * `@satisfies` checks a value against a type and keeps the narrower type the literal has.
 * @satisfies {Record<string, number>}
 */
export const TIMEOUTS_MS = { connect: 2_000, read: 10_000 };

/**
 * In a `.js` file a variable initialised with `null` or `[]` is `any`, even under `strict`, so give
 * it the type it will hold.
 * @returns {string[]}
 */
export function collect() {
  /** @type {string[]} */
  const names = [];
  /** @type {string | null} */
  let current = null;
  for (const name of ["a", "b"]) {
    current = name;
    names.push(current);
  }
  return names;
}

/**
 * `catch` binds `unknown`; narrow before reading. A bare `{any}` or `{Object}` here would switch the
 * checker off for everything that touches the value.
 * @param {unknown} error
 * @returns {string}
 */
export function messageOf(error) {
  if (error instanceof Error) return error.message;
  return String(error);
}

/**
 * A callback type is a `@callback`, so a parameter can take it by name.
 * @callback Clock
 * @returns {number}
 */

/**
 * @param {Clock} now
 * @returns {number}
 */
export function age(now) {
  return now() - 1_000;
}

test("first keeps the element type", () => {
  assert.equal(first([1, 2]), 1);
  assert.equal(first([]), undefined);
});

test("satisfies keeps the literal's own keys", () => {
  assert.equal(TIMEOUTS_MS.connect, 2_000);
});

test("collect and messageOf", () => {
  assert.deepEqual(collect(), ["a", "b"]);
  assert.equal(messageOf(new Error("x")), "x");
  assert.equal(messageOf("plain"), "plain");
  assert.equal(
    age(() => 5_000),
    4_000,
  );
});

test("a deliberate type error is @ts-expect-error with a reason, never @ts-ignore", () => {
  // @ts-expect-error a string is not an array: this test passes the wrong type on purpose
  assert.equal(first("abc"), "a");
});
