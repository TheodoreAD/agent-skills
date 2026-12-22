# Publishing a mods repo, and how Herdr finds and installs it

Read before creating or restructuring a repo whose mods other people will install, and before
changing a mod's name, its folder layout or what it asks the machine to do. Source: Herdr's own
installed guide (`~/.config/herdr-app/AGENTS.md`, the section "Layouts and mods other people made",
app 0.1.21, read 2026-12-21), plus the repo conventions of the author's other repos. What is
documented but not yet exercised is marked.

## Contents

- [How a mod reaches a person](#how-a-mod-reaches-a-person)
- [What a shareable repo holds](#what-a-shareable-repo-holds)
- [What the installing agent will do, so make it true](#what-the-installing-agent-will-do-so-make-it-true)
- [What Herdr never does](#what-herdr-never-does)
- [Running the repo around it](#running-the-repo-around-it)

## How a mod reaches a person

There is no installer and no package. Herdr's catalogue is a **public GitHub repo with a topic**:

- **Topic `herdr-mod`** for a mod, **`herdr-layout`** for a layout. It appears at `herdr.dev/mods`
  or `herdr.dev/layouts` "within the hour" (documented, not yet exercised for this repo). A page is
  `herdr.dev/mods/<owner>/<name>`.
- A person asks their own agent to "add" a mod by that URL, or by a GitHub folder. The agent follows
  the steps in the person's installed guide (below). Herdr itself does not fetch, update or verify
  it.
- The folder is laid out **like Herdr's own home**, so that copying it is the install: a layout is
  `layouts/<name>.json` plus every `mods/<name>/` it needs; a mod is only `mods/<name>/` and perhaps
  a `keys.json` of the keys it expects.

## What a shareable repo holds

- **One folder per layout or mod** when the repo has several, each laid out as above, each with:
  - `RECIPE.md`: the brief another agent can rebuild it from, with an empty folder. The files are
    "one build of the recipe"; if they do not work on the person's version, the agent builds from
    the recipe instead, so the recipe is a second, version-proof path to the same result.
  - `preview.png`: a real screenshot (`herdr-app shot`). Neither is copied into the person's home;
    they are for reading before installing.
- **A `RECIPE.md` has six parts, in this order:** `# Name` with a paragraph of what the person sees
  and the preview; **What you see** (regions, sizes, colours, type); **How it behaves** (every agent
  status, clicks, keys, hovers); **Built from** (the layout's node tree, each mod and its `props`
  roles, the `herdr` functions and commands it calls, **any programs it runs**, its art); **Watch
  out** (what tripped the build, limits, controls that do nothing yet, what it assumes of the
  setup); **Done when** (checks that prove a build works, each one something the build really does).
  The person and what they see come first; exact values over vague ones (`#ab7748`, 29 px,
  `agent.focus`).
- **Each mod folder is self-contained**, because the install is a copy of that one folder. The
  engine already forbids importing outside a mod's folder; in herdr-tsukimori the code shared
  between mods is synced into each folder (`config/herdr-app/shared/manifest.toml`,
  `inv herdr.sync-shared`), and a test fails on drift. A repo that publishes must run that sync
  before a release.
- **Names are claimed globally in a person's home**, so namespace them (`tsukimori-sidebar`, not
  `sidebar`). If a name is taken the agent renames the folder, the `mod` names in the layout and the
  mod's own `mods/<name>/` asset paths, which is why a mod must reference its own assets through its
  folder name and never hard-code it elsewhere.

## What the installing agent will do, so make it true

The guide tells the agent, in order: read the recipe and **every file** before writing anything;
**tell the person if a mod reaches the network, runs programs (`exec`, `hc`) or reads files outside
its own folder**; copy without overwriting; fit it to the setup only where an assumption fails;
merge `keys.json` and ask before replacing a key the person uses; run `herdr-app check` on each mod;
for a layout, `layout.switch`. So:

- **The disclosure is a feature of the repo, not of the install.** List in each recipe's "Watch out"
  exactly what the mod runs and reads. For the session panel that is `hc file read`, a system shell
  (`powershell.exe` on Windows, `sh` elsewhere) only for a file `hc` refuses, `git`, and reads under
  `~/.claude/` and `~/.cache/claude-status`. An agent that finds a program the recipe did not list
  has a reason to refuse it; one that finds them all listed has a reason to trust it.
- **The files and the recipe must agree.** Both paths install the same thing, and a test or a review
  that builds from the recipe is the check (not yet done for this repo).
- **`herdr-app check` must pass on a clean home**, without our own seed files, our `data/` or a
  `seen.json` entry.

## What Herdr never does

- **It does not update a mod** that was copied in. "Clones are yours and never updated." A person
  gets a new version by asking their agent to add it again, which renames on a clash. The repo's
  tags and releases are the only channel, so cut tags and say in the README what changed.
- **It moves an edited shipped file** to `<name>-edited` on the next start; a mod folder or layout
  JSON the person changed is not overwritten and is not merged.
- **It does not sandbox a mod.** Mods are "trusted JavaScript with command and network access". The
  trust the person gives is the reading their agent does, which is the argument for a short, listed,
  audited set of calls (see the security notes of the repo, not this skill).

## Running the repo around it

Read from `hekate` (a private repo of the author's that moved to pull requests), 2026-12-21; none of
this is Herdr's. herdr-tsukimori is run this way with two differences: its default branch is `main`
(2026-12-22), and a release, a hotfix and the sync back are merged with a merge commit, because a
squash there makes the next release conflict.

- **Branches:** `develop` is the default branch, `main` is the released trunk. Features land on
  `develop` by **squash-merging a pull request** (merge commits and rebase are switched off, the
  head branch is deleted on merge). The tasks that drive it are repo-tasks' `gitflow.feature-start`
  and `gitflow.feature-finish` (PR mode, the default), `gitflow.release-start/finish/finalize` and
  `trunkflow.cut`.
- **CI** runs on `pull_request` and on push to `main`, **not** on push to `develop`: the PR's run
  already tested that tree. `permissions: contents: read`, `persist-credentials: false`, one
  concurrency group per ref that cancels a superseded run.
- **Security** is a separate workflow so a red one reads as "a dependency has an advisory" and not
  "the code is wrong": it calls repo-tasks' reusable `security-reusable.yml` (`uv audit --locked`,
  which queries OSV), **pinned to a commit** with the release in a trailing comment.
- **Workflow files are linted** by actionlint and zizmor from the quality gate (`zizmor.yml`:
  `unpinned-uses` at `ref-pin`, so a tag is acceptable and a floating `uses:` is not; hash-pin where
  a workflow holds `id-token: write`).
- **Branch protection and rulesets are not available on a private repo on a free plan** (HTTP 403
  from the API, 2026-12-21). A public repo gets them, so the rules a private repo could only follow
  by habit (PR required, a green check required, no force push) can be enforced on the public one.
- **Dependabot was declined** for repos pushed to directly ("a standing PR stream"). A public repo
  that takes pull requests is where that decision should be looked at again.
- Private repos disable CI on push to save Actions minutes and run the gate locally; a public repo
  keeps CI, since minutes are free there.
