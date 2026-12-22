# herdr-tsukimori: where the mods this skill grew from live, and which tasks to run

**For work on the mods of
[`TheodoreAD/herdr-tsukimori`](https://github.com/TheodoreAD/herdr-tsukimori).** Everything in the
other references holds in any Herdr mod repo; this page is the layout, the tasks and the way a
change reaches a machine in that one. Skip it elsewhere, or read the repo as a worked example.
Checked 2026-12-22 against its v0.1.0.

**Its `AGENTS.md` has the rules and wins over this page.** The mods, their shared code, themes,
layout, tests and development tasks are there and nowhere else. Until 2026-12-22 they were in
`power-user-linux-setup`, which now only installs a release of them, so a checkout or a note that
puts them there is out of date.

## Where things are

```text
config/herdr-app/
  mods/<name>/        the mods (each has a mod.json)
  shared/             the single source of each module two mods need, and manifest.toml
  layouts/estro.json  the layout (seeded into the app, then the person's own)
  themes/             the themes
  patches/            patches to mods of other authors
  types/              copies of the app's type files, and herdr-typed.d.ts, which is the repo's own
  tsconfig*.json      the type passes: strict, core, tests
  biome.json, package.json   lint, format and the pinned tools (npm, with a lockfile)
tests/herdr_mods/<mod>/        node:test files, golden/, support/ (fake hosts, stub gpui modules)
tests/herdr_mods_integration/  the slow tier: real files, the real hc
tests/herdr_panel/             the headless harness the outline and UI tests render a mod with
tests/unit/                    the Python tests around all of it
tasks/herdr.py, tasks/herdr_shared.py   the invoke tasks
contributing/, docs/herdr.md   the decisions, and the page for a person
```

The mods: `herdr-sessions` (names tabs, saves and restores spaces), `session-panel` (the timeline
and plans of the focused session), `tsukimori-toolbar` (the bar: panel buttons, the ⋮ menu, window
controls), `tsukimori-sidebar` (spaces, agents, projects, PR badges), `tsukimori-forest` (the art at
the foot of the sidebar and the spirits).

## Tasks

Never call `biome`, `tsc`, `ruff` or `dprint` directly; the tasks carry the flags.
`inv --help <task>` says what each takes.

- `inv dev-env.setup` once after cloning, and `inv javascript.install` for the pinned JavaScript
  tools, again when `package.json` changes. Never `npm install -g`.
- `inv quality.precommit`: the gate, with the lint, the types and every test. **Read its exit
  status, not its tail**: piping it through a filter hid a red gate once.
- `inv herdr.sync-shared`: writes each shared module under every consumer mod's `shared/` folder.
  Edit `config/herdr-app/shared/<name>.js`, run it, and commit the source and the copies together; a
  copy that differs fails the gate.
- `inv herdr.reload-mod --mod <name>`: deploys one mod and prints what `herdr-app check` says of the
  deployed copy and the window's errors. **It writes into the running app.**
- `inv herdr.outline [--click <id-prefix> --ids]`: the session panel as text, from the real data
  layer, in Node with stand-in Herdr modules. No window; judge looks from a picture instead.
- `inv herdr.shot --region window|panel|sidebar|forest|'<left,top,right,bottom as fractions>'`: a
  cropped, scaled picture of the running window. Quote a comma region.
- `inv herdr.render-creatures`: rebuilds the font the spirits are drawn from.
- `inv herdr.pull-types`: copies the type files of the installed app into `types/`. A deliberate
  step of its own, reviewed and committed like any regeneration.

## Adding or changing a mod

1. Branch from `develop`; nothing is pushed to `develop` or `main` directly.
2. Pure logic in `core/`, with a data-driven test under `tests/herdr_mods/<mod>/` (cases as data).
3. Flows against a Host contract, with a fake host in `support/`; views against the stub harness.
4. Add the mod's `core/` and `flows/` to `tsconfig.core.json` and `tsconfig.tests.json`, and its
   files to `tsconfig.strict.json` once their parameters are annotated. **A file in the strict list
   never leaves it.**
5. Pure goldens run under QuickJS (`tests/herdr_mods/<mod>/quickjs.test.js`, both builds).
6. A module two mods need goes in `config/herdr-app/shared/` and `manifest.toml`, never copied by
   hand.
7. Deploy and look (`deploying-and-verifying.md`); fix forward.
8. `inv quality.precommit`, then a pull request into `develop`, squashed.

An idea or a bug that is not fixed now is a plan of that repository. From a session elsewhere, file
it with plan-conveyor's `new <topic> --for <herdr-tsukimori's path under your projects root>`.

## Checking and looking at the live app

- **Run `herdr-app check` on a deployed or copied mod, never on `config/herdr-app/mods/<name>`**: it
  writes `gpui-kit.d.ts` and `jsconfig.json` into the folder it is given. `inv herdr.reload-mod`
  checks the deployed copy; `api-facts.md` says how to run it by hand on Windows.
- The panel and the sidebar show the focused terminal's session, which may be a private one, and the
  person's other spaces. The repo's `AGENTS.md` says what may be done with what is seen there.
- A seeded layout survives a deploy, and a deploy leaves stale files: `deploying-and-verifying.md`.

## How a change reaches a machine

1. **Release it there**: `inv gitflow.release-start`, `release-push`, `release-finish`,
   `release-finalize`. The pull request into `main` is merged with a merge commit, never squashed,
   and the tag is what everything else names.
2. **Then move the pin** in `power-user-linux-setup`'s `tasks/herdr.py`, tag and commit together.
   Its `inv herdr.install-mods` keeps a checkout of that release in `~/.local/share/herdr-tsukimori`
   and installs the layout (if absent), the mods and the themes from it, and other authors' mods at
   commits it has reviewed. A mod is never edited in that checkout or in the setup repo.

Without the setup repo, `docs/herdr.md` in herdr-tsukimori has the steps to install one mod from a
release.

## Where the design and the choices are written down

In herdr-tsukimori: `contributing/session-panel.md` (why the panel is shaped as it is),
`contributing/herdr-keep-cut-add.md` (what the sidebar and toolbar keep, cut and add),
`contributing/mod-api-probe-results.md` (what a mod can and cannot do, as measured) and
`docs/herdr.md` (what each mod does and its settings). Read those before changing a behaviour; this
skill has the how, not the why.
