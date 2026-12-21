// For code that imports the host module directly (`import { exec } from "host-module"`) and must be
// run under Node with a stub in its place, without a `node_modules/host-module/` directory to keep in
// step. A preload that redirects one bare specifier:
//
//   node --import ./host-redirect.js --test tests/
//
// `module.registerHooks` runs in the same thread (added in Node 22.15 and 23.5, stability "release
// candidate" in the Node 26 docs), so the stub a test imports is the same instance the code under
// test gets. Set the two constants for your host. The stub file is hand-written, exports the names
// the host does, and is not part of these snippets.
import { registerHooks } from "node:module";

const HOST_SPECIFIER = "host-module";
const STUB_URL = new URL("./host-module-stub.js", import.meta.url).href;

registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier === HOST_SPECIFIER) return { url: STUB_URL, shortCircuit: true };
    return nextResolve(specifier, context);
  },
});
