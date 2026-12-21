// An HTTP call with a deadline per attempt, retry with jittered backoff on a narrow set of answers,
// `Retry-After` honoured, and everything with a side effect (fetch, clock, randomness, sleeping)
// passed in, so a test needs no network and no waiting. See ../rationale.md §4.
import assert from "node:assert/strict";
import test from "node:test";

const RETRYABLE_STATUS = new Set([429, 502, 503, 504]);

export class RetryError extends Error {
  /**
   * @param {string} message
   * @param {ErrorOptions} [options]
   */
  constructor(message, options) {
    super(message, options);
    this.name = "RetryError";
  }
}

/**
 * Seconds or an HTTP date, as milliseconds to wait.
 * @param {string | null} header
 * @param {number} now epoch milliseconds
 * @returns {number | undefined}
 */
export function retryAfterMs(header, now) {
  if (header == null || header.trim() === "") return undefined;
  if (/^\d+$/.test(header.trim())) return Number(header) * 1000;
  const at = Date.parse(header);
  return Number.isNaN(at) ? undefined : Math.max(0, at - now);
}

/**
 * @typedef {object} Deps what the function touches, each replaceable in a test
 * @property {typeof fetch} fetch
 * @property {() => number} now
 * @property {() => number} random 0 up to 1
 * @property {(ms: number, signal?: AbortSignal) => Promise<void>} sleep
 */

/**
 * Fetches `url`, retrying 429/502/503/504 and network failures, never a 404 or 403, which are real
 * answers. Each attempt gets its own deadline, and `signal` cancels the whole call.
 * @param {string} url
 * @param {Deps} deps
 * @param {{ attempts?: number; timeoutMs?: number; baseMs?: number; capMs?: number; signal?: AbortSignal }} [options]
 * @returns {Promise<Response>}
 * @throws {RetryError} when every attempt failed, with the last failure as `cause`
 */
export async function fetchWithRetry(url, deps, options = {}) {
  const { attempts = 3, timeoutMs = 10_000, baseMs = 500, capMs = 30_000, signal } = options;
  /** @type {unknown} */
  let last;
  for (let attempt = 0; attempt < attempts; attempt++) {
    const deadline = AbortSignal.timeout(timeoutMs);
    const attemptSignal = signal ? AbortSignal.any([signal, deadline]) : deadline;
    let wait = Math.floor(deps.random() * Math.min(capMs, baseMs * 2 ** attempt)); // full jitter
    try {
      const response = await deps.fetch(url, { signal: attemptSignal });
      if (!RETRYABLE_STATUS.has(response.status)) return response;
      last = new Error(`HTTP ${response.status}`);
      wait = retryAfterMs(response.headers.get("retry-after"), deps.now()) ?? wait;
    } catch (error) {
      signal?.throwIfAborted(); // the caller gave up: that is not a failure to retry
      last = error;
    }
    if (attempt < attempts - 1) await deps.sleep(wait, signal);
  }
  throw new RetryError(`${url}: gave up after ${attempts} attempts`, { cause: last });
}

/**
 * A fake world for the tests: scripted answers, a recorded sleep list, a fixed clock.
 * @param {(Response | Error)[]} script
 */
function fakeDeps(script) {
  /** @type {number[]} */
  const slept = [];
  const queue = [...script];
  return {
    slept,
    deps: /** @type {Deps} */ ({
      fetch: async () => {
        const next = queue.shift();
        if (next instanceof Error) throw next;
        return /** @type {Response} */ (next);
      },
      now: () => 0,
      random: () => 0.5,
      sleep: async (ms) => {
        slept.push(ms);
      },
    }),
  };
}

test("a 503 is retried and a 404 is an answer", async () => {
  const { deps, slept } = fakeDeps([new Response("", { status: 503 }), new Response("nope", { status: 404 })]);
  const response = await fetchWithRetry("https://x/", deps);
  assert.equal(response.status, 404);
  assert.equal(slept.length, 1);
});

test("Retry-After wins over the computed delay, in seconds or as a date", async () => {
  const { deps, slept } = fakeDeps([
    new Response("", { status: 429, headers: { "retry-after": "7" } }),
    new Response("ok"),
  ]);
  await fetchWithRetry("https://x/", deps);
  assert.deepEqual(slept, [7000]);
  assert.equal(retryAfterMs("Thu, 01 Jan 1970 00:00:09 GMT", 0), 9000);
  assert.equal(retryAfterMs("garbage", 0), undefined);
});

test("backoff doubles up to the cap, and exhaustion keeps the last failure as cause", async () => {
  const last = new TypeError("fetch failed");
  const { deps, slept } = fakeDeps([new TypeError("one"), new TypeError("two"), last]);
  await assert.rejects(
    fetchWithRetry("https://x/", deps, { attempts: 3, baseMs: 100 }),
    (error) => error instanceof RetryError && error.cause === last,
  );
  assert.deepEqual(slept, [50, 100]); // random() is 0.5, so half of each 100 ms, 200 ms window
});

test("a caller's abort is not retried", async () => {
  const { deps, slept } = fakeDeps([new Error("aborted")]);
  const controller = new AbortController();
  controller.abort(new Error("stop"));
  await assert.rejects(fetchWithRetry("https://x/", deps, { signal: controller.signal }), /stop/);
  assert.deepEqual(slept, []);
});
