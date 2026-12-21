// Async fan-out. `Promise.all` rejects on the first failure and leaves its siblings running, which
// is the same hazard as Python's `gather`. The fix is a shared AbortSignal: the first failure aborts
// the rest. A concurrency cap is a few lines, so there is no dependency to add. See ../rationale.md §4.
import assert from "node:assert/strict";
import test from "node:test";

/**
 * Sleeps `ms`, and rejects with the signal's reason as soon as it aborts.
 * @param {number} ms
 * @param {AbortSignal} [signal]
 * @returns {Promise<void>}
 */
export function sleep(ms, signal) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(signal.reason);
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, ms);
    const onAbort = () => {
      clearTimeout(timer);
      reject(signal?.reason);
    };
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

/**
 * Runs `work` over `items`, at most `concurrency` at a time. The first failure aborts the signal every
 * running task was handed and nothing new starts; the call then rejects with that failure.
 * @template T, R
 * @param {readonly T[]} items
 * @param {number} concurrency
 * @param {(item: T, signal: AbortSignal) => Promise<R>} work
 * @param {{ signal?: AbortSignal }} [options] an outer deadline or cancel
 * @returns {Promise<R[]>} results in the order of `items`
 */
export async function mapLimit(items, concurrency, work, options = {}) {
  const failure = new AbortController();
  const signal = options.signal ? AbortSignal.any([options.signal, failure.signal]) : failure.signal;
  /** @type {R[]} */
  const results = new Array(items.length);
  let next = 0;

  async function worker() {
    while (next < items.length && !signal.aborted) {
      const index = next++;
      try {
        results[index] = await work(/** @type {T} */ (items[index]), signal);
      } catch (error) {
        failure.abort(error);
        throw error;
      }
    }
  }

  const workers = Array.from({ length: Math.min(concurrency, items.length) }, worker);
  await Promise.all(workers);
  signal.throwIfAborted();
  return results;
}

/**
 * Partial tolerance: every task runs to the end and each outcome is reported. Nothing is cancelled,
 * because nothing failed as far as the group is concerned.
 * @template R
 * @param {readonly (() => Promise<R>)[]} tasks
 * @returns {Promise<PromiseSettledResult<R>[]>}
 */
export function settleAll(tasks) {
  return Promise.allSettled(tasks.map((task) => task()));
}

test("mapLimit never runs more than `concurrency` at once and keeps the order", async () => {
  let running = 0;
  let peak = 0;
  const out = await mapLimit([30, 10, 20, 5, 15], 2, async (ms) => {
    running += 1;
    peak = Math.max(peak, running);
    await sleep(ms);
    running -= 1;
    return ms * 2;
  });
  assert.deepEqual(out, [60, 20, 40, 10, 30]);
  assert.equal(peak, 2);
});

test("the first failure aborts the siblings instead of orphaning them", async () => {
  /** @type {unknown} */
  let siblingSaw;
  const boom = new Error("boom");
  await assert.rejects(
    mapLimit(["slow", "bad"], 2, async (name, signal) => {
      if (name === "bad") {
        await sleep(5);
        throw boom;
      }
      try {
        await sleep(5000, signal);
      } catch (error) {
        siblingSaw = error;
        throw error;
      }
    }),
    boom,
  );
  assert.equal(siblingSaw, boom);
});

test("an outer signal cancels the whole group", async () => {
  const outer = AbortSignal.timeout(20);
  await assert.rejects(
    mapLimit([1, 2], 2, (_item, signal) => sleep(5000, signal), { signal: outer }),
    (error) => error instanceof Error && error.name === "TimeoutError",
  );
});

test("settleAll reports each outcome and cancels nothing", async () => {
  const results = await settleAll([() => Promise.resolve(1), () => Promise.reject(new Error("no"))]);
  assert.deepEqual(
    results.map((r) => r.status),
    ["fulfilled", "rejected"],
  );
});
