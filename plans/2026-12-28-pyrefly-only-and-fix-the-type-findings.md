---
status: landed
updated: 2026-12-29
source_repo: personal/repo-tasks
source_session: 31ddeb65-e093-4fa6-bac3-cdb703813430.jsonl
source_moment: 2026-12-28T12:16:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# Pyrefly only and fix the type findings

## Context

The user, 2026-12-28, answering desk card 18:

> fix all the typing issues in the projects where the new tool finds failures. we also need to make
> sure we have the new lsp up and running if we no longer use the basedpyright lsp. the old tool
> should be removed, we have git history anyway. having two type checkers could be confusing and
> counterproductive, and would need more code to decide which to use. make sure everything works on
> windows. use vms and wsl if needed.

The new tool is pyrefly. repo-tasks has removed basedpyright (next release, 0.20.0): `configs.pull`
no longer writes `pyrightconfig.json`, it writes `pyrefly.toml` where absent, `[pyright] unchecked`
is now `[typecheck] unchecked`, `[pyright] extra-include` is gone (edit `project-includes`), and the
dev-group manifest no longer lists basedpyright. The language server is power-user-linux-setup's and
is not part of this plan.

## Found (surveyed 2026-12-28 from repo-tasks, on Windows, nothing edited)

pyrefly: 0 findings on its own config (platform linux). With `--python-platform windows`: 5 (4
unused `# pyrefly: ignore` in herdr-remote.py and library.py, 1 `os.confstr` in package_health.py).
basedpyright left: pyrightconfig.json, dev group, `[pyright]` in repo-tasks.toml, skills that
recommend or name it (python-conventions-taudelta, research-library, plan-conveyor,
session-bash-audit).

## Recommended direction

1. Bump repo-tasks to 0.20.0 or later, `inv configs.pull`, `inv configs.migrate` if it says so.
2. Delete `pyrightconfig.json`, `basedpyright` from the dev group (`inv deps.lock`, `inv venv.sync`)
   and every `# pyright:` comment (pyrefly does not read them).
3. Rename `[pyright]` in `repo-tasks.toml` to `[typecheck]`; move any `extra-include` into
   `project-includes`.
4. Rewrite docs and code that name basedpyright, except where history is told.
5. Gate on Windows and in WSL. A search for `basedpyright` finds only history.
6. Fix the findings below. `ensure-deps` adds nothing already declared, so check `pyrefly` is in the
   dev group.

## Landed, 2026-12-29

All six steps, on repo-tasks 0.20.0. The five findings under `--python-platform win32` are fixed by
putting the platform test where the checker narrows by it, with no ignore comment. basedpyright
stays named where a script recognises other repositories' tools, and in dated accounts.

- Windows: the static gate steps and `pytest -n 4`, 3527 passed, 107 skipped (the tests that need
  node among them).
- WSL: `inv quality.check` from a fresh clone, 3548 passed, 86 skipped; `pyrefly check` for win32
  and linux, 0 diagnostics.

The language server is power-user-linux-setup's, and was not part of this plan.
