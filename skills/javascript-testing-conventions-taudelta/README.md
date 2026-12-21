# javascript-testing-conventions-taudelta

Settled `node:test` defaults: setup as a function, real dependencies over mocks, a run that cannot
hang.

Coding agents write a lot of tests, and left alone they write them the same way every time. They
reach for a runner the project doesn't have. They put shared setup in a `beforeEach` that assigns to
a `let`. They stub the filesystem the moment a test would touch it. They run the suite with no
timeout, and find out when one promise never settles and the run sits there.

This skill gives the agent one default answer for each of those decisions, for JavaScript projects
that run their tests on Node: what a setup should look like, when to fake and when to run the real
thing, how to test code that uses the clock or `fetch`, how to stub the API of an app whose
JavaScript shell loads your code, and how to keep a suite from writing into your real home
directory.

These are one author's rulings, not a neutral survey. Where you would rule differently, fork the
skill and change it. The `-taudelta` suffix on the name marks it as that kind of skill. It is
derived from [python-testing-conventions-taudelta](../python-testing-conventions-taudelta/) and says
only what changes in JavaScript.

It works with any agent that reads [Agent Skills](https://agentskills.io): Claude Code, Codex,
Cursor, Copilot, Gemini CLI and others.

## What you get

- `node:test` and strict `node:assert`, nothing to install, with tests in a `tests/` tree and the
  tier's directory named on the command line, because a bare `node --test` also runs anything under
  a `test/` folder or called `test-*.js`.
- Setup as a plain function the test calls, not a `beforeEach`; a table of cases as a loop that
  registers tests.
- Fakes that record what they were asked, spies only on what you don't own, and the clock, `fetch`
  and process runner passed in as parameters.
- A recording stub of a host's API, typed against the host's own declarations, and a preload that
  redirects the host's module to it.
- A preload that points the home directory somewhere temporary, with the Windows variable included.
- Why every run needs `--test-timeout`, measured.

## What it looks like

The habit the skill replaces:

```js
let host;
beforeEach(() => {
  host = makeHost();
});
it("lists branches", async () => {
  assert.deepEqual(await listBranches(host), ["main"]);
});
```

The default moves the arrange step into the test, where it has a name and can take arguments:

```js
test("listBranches parses the host's answer", async () => {
  const { host } = createHostStub({ "git branch --format=%(refname:short)": { stdout: "main\n" } });
  assert.deepEqual(await listBranches(host), ["main"]);
});
```

## Built from what was measured

A test whose promise never settles ran for over two minutes under a bare `node --test` and had to be
stopped; with `--test-timeout=1500` it failed in 1.5 seconds with a message. On Windows,
`os.homedir()` reads `USERPROFILE` and ignores `HOME`, so a fake home that sets only the usual
variable writes into the real profile.

## Install

```shell
npx skills add TheodoreAD/agent-skills --global --skill javascript-testing-conventions-taudelta
```

It picks up on its own when the agent writes or restructures JavaScript tests. You can also ask
directly: "should this be a fake or a mock?", "why does my test run hang?", "how do I stop this
suite touching my home folder?".

Design and style questions outside tests are in the companion
[javascript-conventions-taudelta](../javascript-conventions-taudelta/) skill.

## What it touches

Nothing. It has no scripts and runs nothing. It only guides how your agent writes tests.

## Read more

- [`SKILL.md`](SKILL.md): every default, and whether it overrides a model's own habit.
- [`references/rationale.md`](references/rationale.md): the sources, the measurements, and what is
  unverified.
- [`references/snippets/`](references/snippets/): runnable files and two preloads.
