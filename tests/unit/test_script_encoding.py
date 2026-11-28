"""Every shipped script decodes and encodes text as UTF-8 by name, never by the locale's default.

On Windows the locale's preferred encoding is the ANSI code page — cp1252 on a Western install — and
neither PowerShell 7 nor Windows Terminal changes it: Python reads it from the OS. So a text-mode
subprocess call or an `open()` that names no encoding reads `git` and `gh` output, both UTF-8, as
cp1252. The first byte cp1252 leaves undefined (0x81, 0x8d, 0x8f, 0x90, 0x9d) kills subprocess's
reader thread, `stdout` comes back None, and the caller fails somewhere unrelated. Measured
2026-11-27..29: five sessions in three repos, through `plans.py` scan and commit and through
`package_health.py`; see plans/2026-11-28-windows-subprocess-decoding-crashes.md.

Python's UTF-8 mode (`PYTHONUTF8=1`, the default from 3.15) is not a substitute: it changes the
default to UTF-8 but keeps `errors="strict"`, so a diff of a file that is not valid UTF-8 still
raises. Hence the rule is per call, and names `errors` too for a subprocess, whose output the
script does not control.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = sorted(ROOT.glob("skills/*/scripts/*.py"))
IDS = [f"{path.parent.parent.name}/{path.name}" for path in SCRIPTS]

SUBPROCESS_CALLS = {"run", "check_output", "Popen", "call", "check_call", "getoutput", "getstatusoutput"}
FILE_TEXT_METHODS = {"read_text", "write_text"}
# `.open(...)` on these is not a text file open, or takes no `encoding` at all.
NOT_A_TEXT_OPEN = {"os", "webbrowser", "tarfile", "zipfile", "shelve", "dbm", "wave", "sqlite3"}


def _keywords(call: ast.Call) -> dict[str, ast.expr]:
    return {kw.arg: kw.value for kw in call.keywords if kw.arg is not None}


def _is_true(node: ast.expr | None) -> bool:
    return isinstance(node, ast.Constant) and node.value is True


def _mode(call: ast.Call, position: int) -> str | None:
    """The mode argument as a literal, or None when it is absent or computed."""
    kw = _keywords(call).get("mode")
    if kw is None and len(call.args) > position:
        kw = call.args[position]
    if kw is None:
        return "r"
    return kw.value if isinstance(kw, ast.Constant) and isinstance(kw.value, str) else None


def _owner_is(func: ast.Attribute, names: set[str]) -> bool:
    return isinstance(func.value, ast.Name) and func.value.id in names


def _subprocess_problem(call: ast.Call, func: ast.Attribute) -> str | None:
    if func.attr not in SUBPROCESS_CALLS or not _owner_is(func, {"subprocess"}):
        return None
    kws = _keywords(call)
    text_mode = _is_true(kws.get("text")) or _is_true(kws.get("universal_newlines"))
    if (text_mode or "encoding" in kws or "errors" in kws) and not {"encoding", "errors"} <= kws.keys():
        return f"text-mode subprocess.{func.attr} must name both encoding= and errors="
    return None


def _open_problem(call: ast.Call, label: str, mode_position: int) -> str | None:
    mode = _mode(call, mode_position)
    if mode is not None and "b" not in mode and "encoding" not in _keywords(call):
        return f"{label} in text mode must name encoding="
    return None


def _call_problem(call: ast.Call) -> str | None:
    func = call.func
    if isinstance(func, ast.Name):
        return _open_problem(call, "open()", 1) if func.id == "open" else None
    if not isinstance(func, ast.Attribute):
        return None
    if func.attr in FILE_TEXT_METHODS:
        # `read_text(encoding)` and `write_text(data, encoding)` may pass it positionally.
        positional = len(call.args) >= (1 if func.attr == "read_text" else 2)
        if "encoding" in _keywords(call) or positional:
            return None
        return f".{func.attr}() must name encoding="
    if func.attr == "open" and not _owner_is(func, NOT_A_TEXT_OPEN):
        return _open_problem(call, ".open()", 0)
    return _subprocess_problem(call, func)


def _findings(path: Path, root: Path = ROOT) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [
        f"{path.relative_to(root)}:{node.lineno}: {problem}"
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and (problem := _call_problem(node)) is not None
    ]


def test_there_are_scripts_to_check():
    assert len(SCRIPTS) >= 10, "the glob found almost nothing, so every test below would pass vacuously"


@pytest.mark.parametrize("script", SCRIPTS, ids=IDS)
def test_a_shipped_script_names_its_text_encoding(script: Path):
    findings = _findings(script)
    assert not findings, "\n".join(findings)


def test_the_check_catches_what_it_is_for(tmp_path: Path):
    """The gate's own oracle: each shape it exists to refuse, and the shapes it must let through."""
    bad = tmp_path / "skills" / "x" / "scripts" / "bad.py"
    bad.parent.mkdir(parents=True)
    bad.write_text(
        "import subprocess\n"
        "subprocess.run(['git'], capture_output=True, text=True)\n"
        "subprocess.run(['git'], capture_output=True, encoding='utf-8')\n"
        "p.read_text()\n"
        "open(p)\n"
        "p.open('w')\n",
        encoding="utf-8",
    )
    good = tmp_path / "skills" / "x" / "scripts" / "good.py"
    good.write_text(
        "import subprocess, os\n"
        "subprocess.run(['git'], capture_output=True)\n"
        "subprocess.run(['git'], capture_output=True, text=True, encoding='utf-8', errors='replace')\n"
        "p.read_text(encoding='utf-8')\n"
        "open(p, 'rb')\n"
        "p.open('rb')\n"
        "os.open(p, 0)\n",
        encoding="utf-8",
    )
    assert len(_findings(bad, tmp_path)) == 5
    assert _findings(good, tmp_path) == []
