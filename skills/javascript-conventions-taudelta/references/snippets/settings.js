// Settings: read the environment once, at the entry point, into one validated, frozen object, and pass
// it down. A deep module that reads `process.env` itself cannot be tested without editing the process.
// A secret is wrapped, so a stray log line shows nothing. See ../rationale.md §6.
import assert from "node:assert/strict";
import test from "node:test";

export class ConfigurationError extends Error {
  /**
   * @param {readonly string[]} issues every problem found, so one run reports them all
   */
  constructor(issues) {
    super(`invalid settings:\n- ${issues.join("\n- ")}`);
    this.name = "ConfigurationError";
    this.issues = issues;
  }
}

/** Masks `String()`, template literals and `JSON.stringify`. It does not stop `.reveal()`. */
export class Secret {
  #value;

  /** @param {string} value */
  constructor(value) {
    this.#value = value;
  }

  reveal() {
    return this.#value;
  }

  toString() {
    return "[secret]";
  }

  toJSON() {
    return "[secret]";
  }
}

/**
 * @typedef {Readonly<{ apiToken: Secret; port: number; verbose: boolean }>} Settings
 */

/**
 * Parses `env` into settings. Pure: the environment is a parameter, so a test passes an object and
 * the real entry point passes `process.env`.
 * @param {Readonly<Record<string, string | undefined>>} env
 * @returns {Settings}
 * @throws {ConfigurationError} listing every missing or malformed variable
 */
export function loadSettings(env) {
  /** @type {string[]} */
  const issues = [];

  const token = env.APP_API_TOKEN;
  if (token == null || token === "") issues.push("APP_API_TOKEN is required");

  const rawPort = env.APP_PORT ?? "8080";
  const port = Number(rawPort);
  if (!Number.isInteger(port) || port < 1 || port > 65535) issues.push(`APP_PORT must be 1-65535, got "${rawPort}"`);

  const rawVerbose = env.APP_VERBOSE ?? "false";
  if (rawVerbose !== "true" && rawVerbose !== "false")
    issues.push(`APP_VERBOSE must be true or false, got "${rawVerbose}"`);

  if (issues.length > 0) throw new ConfigurationError(issues);
  return Object.freeze({ apiToken: new Secret(token ?? ""), port, verbose: rawVerbose === "true" });
}

test("defaults apply and the result is frozen", () => {
  const settings = loadSettings({ APP_API_TOKEN: "t0ken" });
  assert.equal(settings.port, 8080);
  assert.equal(settings.verbose, false);
  assert.ok(Object.isFrozen(settings));
});

test("every problem is reported in one error, not one per run", () => {
  assert.throws(
    () => loadSettings({ APP_PORT: "http", APP_VERBOSE: "yes" }),
    (error) => error instanceof ConfigurationError && error.issues.length === 3,
  );
});

test("a secret does not survive an accidental log line", () => {
  const settings = loadSettings({ APP_API_TOKEN: "t0ken" });
  assert.equal(`${settings.apiToken}`, "[secret]");
  assert.equal(JSON.stringify(settings), '{"apiToken":"[secret]","port":8080,"verbose":false}');
  assert.equal(settings.apiToken.reveal(), "t0ken");
});
