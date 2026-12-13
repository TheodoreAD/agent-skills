"""Dogfoods the same quality tasks every template consumer gets — see README.md.

repo_tasks is a pinned dev dependency (2026-12-13), so `inv` lives in this project's own venv and
the venv shim puts that venv on `PATH`; the gate's `ruff`, `dprint` and the rest are found there.
Before, it ran off the globally `uv tool install`ed repo-tasks, which left the venv off `PATH` and
made `inv quality.precommit` report ruff as missing."""

from repo_tasks import ns

__all__ = ["ns"]
