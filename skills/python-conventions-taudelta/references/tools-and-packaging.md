# Versions, tool installs, flags and modes

Read before setting a version floor, wiring a `uv tool install` or shared dependency, adding a flag,
changing a default, or designing a tool with modes.

## Contents

- Setting or changing a Python project's version floor
- Designing a uv tool-install or shared-dependency mechanism
- Adding a flag, or changing what a tool does by default
- Designing a generator or multi-mode tool

## Setting or changing a Python project's version floor

One question decides it — **who picks the interpreter this code will run on** — and the three
answers each have their own declaration:

- **Nothing does: it meets an ambient `python3`.** A skill script, anything a consumer runs
  directly. Floor **3.11**, standard library only, and a version guard at the top of the file
  _before_ any 3.11-only import, failing with a sentence that names the requirement. There is no
  resolver to enforce it, so the repo develops at that floor and its ordinary test run is the check.
  **A skill whose code has grown large may instead run through uv**: a PEP 723 block on every
  script, `uv run <path>` in every command, a `<script>.lock` beside any script that declares a
  dependency, and uv named in `compatibility:`. Hand-rolled stand-ins for maintained libraries stop
  being worth it there; research-library moved on 2026-12-10, at about 7,500 lines. The guard and
  the 3.11 floor stay, since a script is still run by path now and then.
- **A resolver does, bounded by what you declare.** A library, a shared dependency, or anything
  installed with `uv tool install` — which reads `requires-python` like any other resolver, so an
  installed tool is a library for this purpose. Declare `requires-python = ">=3.11"`.
- **You do.** An application you deploy, or tooling nothing resolves into anyone else's environment:
  the newest stable release, 3.14 today.

Emit a `.python-version` matching the floor in every case — a repo without one states its intent to
nobody, and it is the file a venv is rebuilt from.

Developing _above_ your own declared floor is the failure this prevents, and it produces no error
anywhere: the type checker derives its version from the same `requires-python` you set, so both then
describe an interpreter neither was asked to check, and the break lands on a consumer's machine at
install time. A floor is only enforced where something actually runs at it.

## Designing a uv tool-install or shared-dependency mechanism

Three traps. `uv tool install --with-executables-from <dep> <pkg>` only adds _extra_ console scripts
from `<dep>`, so a package with zero `[project.scripts]` of its own still fails to install as a
tool. And `dependency-groups` (PEP 735) are per-project, never inherited through a regular
dependency — a shared package that wants consumers to pick up its tool list needs an explicit
mechanism, either a task editing the consumer's own `pyproject.toml` or an optional-dependencies
extra.

The third is which interpreter the tool lands on. With neither `--python` nor `UV_PYTHON` set,
`uv tool install` derives the request from the target's own `requires-python`, then takes the newest
installed interpreter satisfying it. It does that through a git URL too, since it fetches the static
metadata first. Set either one and uv never reads that metadata at all: it installs against your
version, and says nothing when the package excludes it. **So a version pinned into a shared
installer is not a floor. It is a silent override of every consumer's own floor.** A _local_
`.python-version` is ignored here; a global one is honoured where it intersects `requires-python`.

## Adding a flag, or changing what a tool does by default

Match the surrounding ecosystem's shape, checking the wrapped CLI's own flags too, rather than
inventing a bespoke one. For confirmation prompts that means apt/dnf's: prompt on by default,
`-y`/`--yes` to skip, never an opt-in `--confirm`. `rm -i`'s inverted shape is only for the
genuinely destructive-by-default. And don't add a bypass flag that overrides a marker/manifest the
tool uses to decide what it owns — that gives ownership two meanings, one with the flag and one
without. No hacks that complicate the mental model unless the alternative is utterly impractical.

Least surprise, in the form that bites beyond flag shape: **when you change what a tool already
does, the documented behaviour stays the default and the departure is opt-in.** Most sharply when
the tool is a shared dependency, where "default" means every consumer's next upgrade. A change that
only some call sites get is worse than either choice made whole, because the tool then has two
behaviours and no rule saying which applies. If the departure has an audience that genuinely needs
it by default, reach that audience through their environment rather than by moving the default under
everyone else.

## Designing a generator or multi-mode tool

Default to independent, combinable axes/flags, each gating a small module, over one top-level enum
branching into near-duplicate trees. Ask whether the "modes" are really orthogonal concerns
conflated into one axis. Design the user-facing interaction as a first-class concern: minimal
necessary prompts, skip what doesn't apply, concrete examples in helper text, and first-run output
that doesn't read as a diff against unchosen branches.
