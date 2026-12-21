// Testing code that runs inside a host with its own API (an app's mod shell, an editor extension): a
// stub that records calls and is typed against the host's own declarations, so the day the host
// changes a signature the type check fails here instead of the suite passing against a lie.
// The host's real `.d.ts` stands in below as `HostApi`. See ../rationale.md.
import assert from "node:assert/strict";
import test from "node:test";

/**
 * What this code uses of the host. In a real project this is `typeof import("host-module")`, read
 * from the host's own `.d.ts`, never retyped by hand.
 * @typedef {object} HostApi
 * @property {(command: string, args?: string[], options?: { timeout?: number }) => Promise<{ code: number; stdout: string; stderr: string }>} exec
 * @property {() => string} home
 */

/**
 * A recording stub. `answers` maps a command line to its result; anything unscripted fails the test
 * loudly instead of returning something plausible.
 * @param {Record<string, { code?: number; stdout?: string; stderr?: string }>} [answers]
 */
export function createHostStub(answers = {}) {
  /** @type {{ command: string; args: string[] }[]} */
  const calls = [];
  /** @type {HostApi} */
  const host = {
    exec: async (command, args = []) => {
      calls.push({ command, args });
      const answer = answers[[command, ...args].join(" ")];
      if (!answer) throw new Error(`unscripted exec: ${[command, ...args].join(" ")}`);
      return { code: 0, stdout: "", stderr: "", ...answer };
    },
    home: () => "/home/test",
  };
  return { host, calls };
}

/**
 * The code under test takes the host as a parameter. Only one adapter file in a real project imports
 * the host module; everything else is handed it.
 * @param {HostApi} host
 * @returns {Promise<string[]>}
 */
export async function listBranches(host) {
  const result = await host.exec("git", ["branch", "--format=%(refname:short)"]);
  if (result.code !== 0) throw new Error(`git branch failed: ${result.stderr.trim()}`);
  return result.stdout.split("\n").filter((line) => line !== "");
}

test("listBranches parses the host's answer and asked for exactly one command", async () => {
  const { host, calls } = createHostStub({ "git branch --format=%(refname:short)": { stdout: "main\ndev\n" } });
  assert.deepEqual(await listBranches(host), ["main", "dev"]);
  assert.deepEqual(calls, [{ command: "git", args: ["branch", "--format=%(refname:short)"] }]);
});

test("a non-zero exit becomes an error carrying the program's own words", async () => {
  const { host } = createHostStub({ "git branch --format=%(refname:short)": { code: 128, stderr: "not a repo\n" } });
  await assert.rejects(listBranches(host), /not a repo/);
});

test("an unscripted call fails the test instead of returning something plausible", async () => {
  const { host } = createHostStub();
  await assert.rejects(listBranches(host), /unscripted exec/);
});
