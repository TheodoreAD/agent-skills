// Preload for a test run, so no test can write into the real home directory:
//
//   node --import ./fake-home.js --test --test-timeout=10000 tests/
//
// `os.homedir()` reads `HOME` on POSIX and `USERPROFILE` on Windows, on every call, so a fake home is
// both variables; the XDG ones follow because tools that honour them skip `HOME` altogether. Child
// processes the tests spawn inherit all of it. See ../rationale.md.
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const root = mkdtempSync(join(tmpdir(), "fake-home-"));

process.env.HOME = root;
process.env.USERPROFILE = root;
process.env.XDG_CONFIG_HOME = join(root, ".config");
process.env.XDG_STATE_HOME = join(root, ".local", "state");
process.env.XDG_DATA_HOME = join(root, ".local", "share");
process.env.XDG_CACHE_HOME = join(root, ".cache");

process.on("exit", () => rmSync(root, { recursive: true, force: true }));

export const fakeHome = root;
