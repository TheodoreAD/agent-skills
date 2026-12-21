# This skill's home repo: where the mods live and which tasks to run

**Needs the personal repo `power-user-linux-setup` (the "setup repo"). Skip this file anywhere
else.** Everything in the other references holds in any Herdr mod repo; this is the one place the
layout, task names and gates of the repo where it was built are written down. Checked 2026-12-21.

## Where things are

```text
config/herdr-app/
  mods/<name>/        this repo's own mods (each has a mod.json)
  shared/             the single source of each module two mods need, and manifest.toml
  layouts/estro.json  the layout (seeded into the app, not owned by the repo)
  themes/             this repo's themes
  patches/            patches applied to the few upstream mods still installed from clones
  types/              copies of the app's type files and our additions (herdr-typed.d.ts)
  tsconfig*.json      the type passes: strict, core, tests
  biome.json, package.json   lint, format and the pinned tools (npm, with a lockfile)
tests/herdr_mods/<mod>/   node:test files, golden/, support/ (fake hosts, stub gpui modules)
tests/herdr_mods/quickjs-runner.js, golden-runner.js   the QuickJS runner and the golden runner
tests/herdr_panel/        the headless harness the outline and UI tests render a mod with
tests/unit/test_herdr*.py, test_session_panel_ui.py   the Python tests around all of it
tasks/herdr.py, tasks/herdr_shared.py   the invoke tasks
```

The own mods: `herdr-sessions` (names tabs, saves and restores spaces), `session-panel` (the
timeline and plans of the focused session), `tsukimori-toolbar` (the bar: panel buttons, the ⋮ menu,
window controls), `tsukimori-sidebar` (spaces, agents, projects, PR badges), `tsukimori-forest` (the
art at the foot of the sidebar and the spirits). `docs/herdr.md` says what each does, for a person.

## Tasks

Never call `biome`, `tsc`, `ruff` or `dprint` directly; the tasks carry the flags.

- `inv javascript.install`: installs the pinned JS tools into `config/herdr-app/node_modules` (once
  after cloning, and when `package.json` changes). Never `npm install -g`.
- `inv quality.precommit`: the gate (fix, then check, then docs). It includes `quality.js-check`
  (Biome and `tsc --checkJs`) and runs every `node --test` file through
  `tests/unit/test_herdr_mods.py`. **Read its exit status, not its tail**: piping it through a
  filter hid a red gate once.
- `inv herdr.sync-shared`: writes each shared module under every consumer mod's `shared/` folder,
  with a header saying to edit the source. `tests/unit/test_herdr_shared.py` fails the gate on a
  copy that differs, a missing copy, or a module no manifest entry lists. Edit
  `config/herdr-app/shared/<name>.js`, run the task, commit source and copies together.
- `inv herdr.install-mods`: installs the layout (if absent), the own mods, the themes and the
  upstream mods still used. It takes no `--yes`. It copies `shared/creature.js` into the views of
  the mods in `_CREATURE_MODS` at deploy time (a mod cannot import outside its folder).
- `inv herdr.reload-mod --mod <name>`: deploys one own mod's files and runs `herdr-app check`,
  printing the app's errors. **It writes into the running app.**
- `inv herdr.outline [--click <id-prefix> --ids]`: draws the session panel as text from the real
  data layer, in node, with stand-in Herdr modules, and checks every builder method against the
  app's `gpui-kit.d.ts`. No window; judge looks from a picture instead.
- `inv herdr.shot --region window|panel|sidebar|forest|'<left,top,right,bottom as fractions>'
--width N --out <png>`:
  a cropped, scaled picture of the running window. Quote a comma region.
- `inv herdr.render-creatures`: rebuilds the font the spirits are drawn from.

## Adding or changing a mod, in this repo

1. Pure logic in `core/`, with a data-driven test under `tests/herdr_mods/<mod>/` (cases as data).
2. Flows against a Host contract, with a fake host in `support/`; views against the stub harness.
3. Add the mod's `core/` and `flows/` to `tsconfig.core.json` and `tsconfig.tests.json`, and its
   files to `tsconfig.strict.json` once their parameters are annotated. **A file in the strict list
   never leaves it.**
4. Pure goldens run under QuickJS (`tests/herdr_mods/<mod>/quickjs.test.js`, both builds).
5. A module two mods need goes in `config/herdr-app/shared/` and `manifest.toml`, never copied by
   hand.
6. `inv quality.precommit`, commit by pathspec with a body, `git add --` new files first.
7. Deploy and look (`deploying-and-verifying.md`); fix forward.

## Checking and probing the live app here

- `herdr-app check config/herdr-app/mods/<name>` is read-only apart from the two generated files it
  drops in the mod folder: delete `gpui-kit.d.ts` and `jsconfig.json` afterwards (and from
  `views/`).
- The panel and the sidebar show the focused terminal's session, and the user's other spaces. This
  repo's `AGENTS.md` says whether deploying to and looking at the running app is allowed.
- A seeded layout survives a deploy: keep a copy of `~/.config/herdr-app/layouts/estro.json`, delete
  it, run `inv herdr.install-mods`, then `herdr-app do layout.switch '{"name":"estro"}'`.
- A deploy leaves stale files: after a port, delete the old helpers from the installed mod folders,
  and retire an old mod's folder, `data/` folder and `seen.json` entry.

## Where the design and the user's choices are written down

`contributing/session-panel.md` (why the panel is shaped as it is, the looks the user settled,
choices made), `docs/herdr.md` (what each mod does and its settings), the `plans/` files dated
2026-12-20 and 2026-12-21 (the decisions to own every mod and write them in JavaScript, and what
each rewrite did and did not build). Read those before changing a behaviour; this skill has the how,
not the why.
