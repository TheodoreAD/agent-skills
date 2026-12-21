// A minimal error hierarchy: one root per package, deeper leaves only once a caller needs to tell
// them apart. Every class forwards `options`, because that is how `cause` survives. See
// ../rationale.md §3.
import assert from "node:assert/strict";
import test from "node:test";

export class PackageError extends Error {
  /**
   * @param {string} message
   * @param {ErrorOptions} [options]
   */
  constructor(message, options) {
    super(message, options);
    this.name = "PackageError";
  }
}

/** A problem the caller can fix: a missing or invalid setting. */
export class ConfigurationError extends PackageError {
  /**
   * @param {string} message
   * @param {ErrorOptions} [options]
   */
  constructor(message, options) {
    super(message, options);
    this.name = "ConfigurationError";
  }
}

/** The service or program this package talks to failed. */
export class UpstreamError extends PackageError {
  /**
   * @param {string} message
   * @param {ErrorOptions & { status?: number }} [options]
   */
  constructor(message, options) {
    super(message, options);
    this.name = "UpstreamError";
    this.status = options?.status;
  }
}

export class UpstreamTimeoutError extends UpstreamError {
  /**
   * @param {string} message
   * @param {ErrorOptions} [options]
   */
  constructor(message, options) {
    super(message, options);
    this.name = "UpstreamTimeoutError";
  }
}

/**
 * A boundary turns whatever a dependency threw into this package's own type, keeping the original as
 * `cause`. `catch` binds `unknown`, so narrow it before reading anything from it.
 * @template T
 * @param {string} what
 * @param {() => Promise<T>} work
 * @returns {Promise<T>}
 */
export async function atUpstream(what, work) {
  try {
    return await work();
  } catch (error) {
    if (error instanceof PackageError) throw error;
    if (error instanceof Error && error.name === "TimeoutError") {
      throw new UpstreamTimeoutError(`${what} timed out`, { cause: error });
    }
    throw new UpstreamError(`${what} failed`, { cause: error });
  }
}

test("a leaf is catchable at every level that is useful", () => {
  const error = new UpstreamTimeoutError("slow");
  assert.ok(error instanceof UpstreamTimeoutError);
  assert.ok(error instanceof UpstreamError);
  assert.ok(error instanceof PackageError);
  assert.ok(error instanceof Error);
  assert.equal(String(error), "UpstreamTimeoutError: slow");
});

test("atUpstream keeps the original error as cause", async () => {
  const original = new TypeError("fetch failed");
  await assert.rejects(
    atUpstream("GET /items", () => Promise.reject(original)),
    (error) => error instanceof UpstreamError && error.cause === original && error.message === "GET /items failed",
  );
});

test("atUpstream names a timeout, and leaves the package's own errors alone", async () => {
  const timeout = AbortSignal.timeout(1);
  await new Promise((resolve) => setTimeout(resolve, 20));
  await assert.rejects(
    atUpstream("GET /items", () => Promise.reject(timeout.reason)),
    (error) => error instanceof UpstreamTimeoutError && error.cause === timeout.reason,
  );
  const own = new ConfigurationError("no token");
  await assert.rejects(
    atUpstream("GET /items", () => Promise.reject(own)),
    own,
  );
});
