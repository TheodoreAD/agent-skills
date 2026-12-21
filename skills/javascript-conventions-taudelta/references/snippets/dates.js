// Dates: an instant is epoch milliseconds, accepted from text only when the text names its offset, and
// converted to a wall clock only to display. Elapsed time is arithmetic on instants; a calendar day
// is not 24 hours. See ../rationale.md §5.
import assert from "node:assert/strict";
import test from "node:test";

const HAS_OFFSET = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})$/;

/**
 * Parses an ISO 8601 timestamp that names its offset, into epoch milliseconds. A date alone parses as
 * UTC midnight and a date-time with no offset parses as the machine's local time, both without a
 * word, so neither is accepted.
 * @param {string} text
 * @returns {number}
 * @throws {RangeError} when the text has no offset, or is not a date
 */
export function parseInstant(text) {
  if (!HAS_OFFSET.test(text)) throw new RangeError(`not a timestamp with an offset: ${text}`);
  const ms = Date.parse(text);
  if (Number.isNaN(ms)) throw new RangeError(`not a date: ${text}`); // Date never throws; it says NaN
  return ms;
}

/**
 * Elapsed time: plain arithmetic on instants, right across a DST change.
 * @param {number} instant epoch milliseconds
 * @param {number} hours
 * @returns {number}
 */
export function addHours(instant, hours) {
  return instant + hours * 3_600_000;
}

/**
 * The only place an instant becomes a wall clock. The zone is a parameter, so the answer does not
 * depend on the machine the code runs on.
 * @param {number} instant epoch milliseconds
 * @param {string} timeZone an IANA name such as "Europe/Bucharest"
 * @returns {string} `YYYY-MM-DD HH:mm`
 */
export function formatInZone(instant, timeZone) {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone,
    hourCycle: "h23",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).formatToParts(instant);
  const part = (/** @type {string} */ type) => parts.find((p) => p.type === type)?.value ?? "";
  return `${part("year")}-${part("month")}-${part("day")} ${part("hour")}:${part("minute")}`;
}

test("parseInstant refuses the two spellings that parse silently", () => {
  assert.equal(parseInstant("2026-03-28T12:00:00+02:00"), Date.UTC(2026, 2, 28, 10));
  assert.equal(parseInstant("2026-03-28T10:00Z"), Date.UTC(2026, 2, 28, 10));
  assert.throws(() => parseInstant("2026-03-28"), RangeError);
  assert.throws(() => parseInstant("2026-03-28T12:00"), RangeError);
  assert.throws(() => parseInstant("2026-13-45T12:00:00Z"), RangeError);
});

// A known-answer test at a real transition, worked out by hand and asserted literally. Romania
// springs forward on 2026-03-29 at 03:00 local, so that Sunday has 23 hours.
test("24 hours after noon the day before the change is 13:00, not 12:00", () => {
  const noon = parseInstant("2026-03-28T12:00:00+02:00");
  assert.equal(formatInZone(noon, "Europe/Bucharest"), "2026-03-28 12:00");
  assert.equal(formatInZone(addHours(noon, 24), "Europe/Bucharest"), "2026-03-29 13:00");
  assert.equal(formatInZone(addHours(noon, 24), "UTC"), "2026-03-29 10:00");
});

test("the answer does not depend on the machine's own zone", () => {
  const instant = parseInstant("2026-10-25T00:30:00Z");
  assert.equal(formatInZone(instant, "Europe/Bucharest"), "2026-10-25 03:30");
  assert.equal(formatInZone(addHours(instant, 1), "Europe/Bucharest"), "2026-10-25 03:30"); // the hour that repeats
});
