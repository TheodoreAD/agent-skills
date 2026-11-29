---
status: landed
updated: 2026-11-29
---

# `move --to store` resolves the repo from cwd, not from the file

## Context

Confirmed live 2026-11-08, from a session in agent-skills. A plan sat in another repo's `plans/`
(the new `hekate` clone, just routed to the store with `config set repos.<root>/hekate store`). Ran:

```shell
python3 plans.py move <hekate clone>/plans/2026-11-08-hekate-tilt-kind-monorepo.md --to store
```

It moved the file into **agent-skills'** store mirror and stamped
`repo: github.com/TheodoreAD/agent-skills` into its frontmatter. `--path` defaults to cwd, and the
repo is taken from `--path` alone, even when the positional file is an absolute path inside a
different repository. It printed no warning, unlike `graduate`, which warns when it touches a repo
other than the session's.

Recovered with `graduate <misplaced file> --to <hekate clone>`, which routed it to hekate's store
folder and recorded the link — but `graduate` kept the wrong `repo:` line, which had to be fixed by
hand.

## Open questions

Decided by the user 2026-11-29, on the recommendations: **`move` refuses** when the two disagree,
and **`graduate` rewrites** an existing `repo:` line to the destination's identity.

## Recommended direction

- When the positional file resolves inside a git repository different from the one `--path` names,
  `move` refuses and names both, rather than silently using `--path`.
- `graduate` overwrites `repo:` with the destination's identity whenever it routes to the store.
- A regression test for each, from a cwd in one repo acting on a file in another.

## Done 2026-11-29

- **`cmd_move`:** when the plan sits in a repo's `plans/` and that repo is not the one `--path`
  resolves to, it raises "belongs to <repo>, but --path resolves to <other>" and names the `--path`
  to use. A store mirror is a git repository too, so only a `plans/` directory is compared.
- **`cmd_graduate`:** when it routes into the store, it always writes `repo:` through
  `with_repo_field`, which replaces any existing line.

Verified by `test_move_refuses_a_file_in_a_different_repo_than_path_names` and
`test_graduate_rewrites_a_wrong_repo_line_to_the_destination`, plus the existing move and graduate
tests.

## Migrated to

- **Why `move` refuses**: the docstring of `_refuse_another_repos_plan` in `scripts/plans.py`.
- **Why `graduate` rewrites `repo:`**: the comment in `cmd_graduate`.
- **The two regressions**: the tests named above.
