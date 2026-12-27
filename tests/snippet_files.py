"""Finds the skills' reference snippets and runs one snippet's own tests away from the repo and the home."""

import ast
import os
import shutil
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

SKILLS = Path(__file__).resolve().parent.parent / "skills"
SNIPPETS: list[Path] = sorted(SKILLS.glob("*/references/snippets/**/*.py"))


def snippet_id(path: Path) -> str:
    return f"{path.relative_to(SKILLS).parts[0]}/{path.stem}"


def needs_packages(path: Path) -> bool:
    """Whether the snippet imports anything beyond the standard library and pytest."""
    modules: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            modules.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            modules.add(node.module.split(".")[0])
    return bool(modules - sys.stdlib_module_names - {"pytest"})


def run_snippet(
    snippet: Path, workdir: Path, python: Sequence[str], env: Mapping[str, str], timeout: float
) -> subprocess.CompletedProcess[str]:
    """Run `<python> -m pytest` on a copy of the snippet in `workdir`, with an empty config and a fake home."""
    copy = Path(shutil.copy(snippet, workdir))
    config = workdir / "pytest.ini"
    config.write_text("[pytest]\n", encoding="utf-8")
    home = workdir / "home"
    home.mkdir()
    child_env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "PYTHONDONTWRITEBYTECODE": "1", **env}
    for name in ("PYTEST_ADDOPTS", "VIRTUAL_ENV", "PYTHONPATH"):
        child_env.pop(name, None)
    options = ["-c", str(config), "--rootdir", str(workdir), "--basetemp", str(workdir / "basetemp")]
    return subprocess.run(
        [*python, "-m", "pytest", *options, "-p", "no:cacheprovider", "--color=no", str(copy)],
        cwd=workdir,
        env=child_env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
