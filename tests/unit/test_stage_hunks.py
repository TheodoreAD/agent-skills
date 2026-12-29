"""`stage-hunks.py`: some of a file's changes reach the index, and the working tree keeps them all."""

import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "skills/parallel-agents-taudelta/scripts/stage-hunks.py"
BEFORE = "one\ntwo\nthree\nfour\nfive\n"
AFTER = "ONE\ntwo\nthree\nfour\nfive\nsix\n"


def git(repo: Path, *args: str) -> str:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.autocrlf=false"]
    done = subprocess.run(["git", *identity, *args], cwd=repo, check=True, capture_output=True, text=True)
    return done.stdout


def run(folder: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=folder, check=False, capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/a.txt").write_bytes(BEFORE.encode())
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    (tmp_path / "docs/a.txt").write_bytes(AFTER.encode())
    return tmp_path


def test_list_numbers_each_change(repo: Path):
    listed = run(repo, "list", "docs/a.txt").stdout.splitlines()

    assert [line.split(":")[0].strip() for line in listed] == ["1", "2"]


# From the root and from below it: the index knows a file by its path from the root.
@pytest.mark.parametrize(("folder", "path"), [(".", "docs/a.txt"), ("docs", "a.txt")], ids=["root", "below"])
def test_stage_takes_the_chosen_change_and_leaves_the_file_alone(repo: Path, folder: str, path: str):
    done = run(repo / folder, "stage", path, "2")

    assert done.returncode == 0, done.stderr
    assert git(repo, "show", ":docs/a.txt") == BEFORE + "six\n"
    assert (repo / "docs/a.txt").read_bytes() == AFTER.encode()


def test_line_endings_are_not_a_change(repo: Path):
    (repo / "docs/a.txt").write_bytes(AFTER.replace("\n", "\r\n").encode())

    assert run(repo, "stage", "docs/a.txt", "1-2").returncode == 0
    assert git(repo, "show", ":docs/a.txt") == AFTER


@pytest.mark.parametrize("spec", ["3", "0", "x", "2-1"])
def test_a_number_that_names_no_hunk_stages_nothing(repo: Path, spec: str):
    done = run(repo, "stage", "docs/a.txt", spec)

    assert done.returncode != 0
    assert git(repo, "show", ":docs/a.txt") == BEFORE


def test_a_new_file_is_refused(repo: Path):
    (repo / "new.txt").write_text("x\n")

    done = run(repo, "list", "new.txt")

    assert done.returncode != 0
    assert "git add" in done.stderr
