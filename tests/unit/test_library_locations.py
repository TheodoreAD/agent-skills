"""Where research-library keeps its own config and records: the Linux layout on every OS.

`skill-authoring-taudelta` states the layout once — `$XDG_CONFIG_HOME` → `~/.config/<skill>/` for
configuration, `$XDG_STATE_HOME` → `~/.local/state/<skill>/` for records, "on every OS" — and the
user restated it 2026-12-12: "all of our configs should follow xdg conventions, regardless of os".
This skill kept `roots.toml` under `%APPDATA%` on Windows until then. `test_locations.py` pins the
other skills' scripts the same way; this file pins this one, with a fake home and a cleared
environment so a test can never read or write the real one.

Platform is faked through `library.WINDOWS`, never `os.name`: patching that makes `pathlib` hand out
`WindowsPath` objects a Linux interpreter refuses to instantiate.
"""

# The module under test is a standalone CLI script, loaded by path because `skills/` holds no
# importable package — so every symbol it exposes is Any by construction.
# pyright: reportAny=false, reportExplicitAny=false
# pyrefly: ignore-errors[explicit-any]

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "skills" / "research-library" / "scripts" / "library.py"


def _load():
    spec = importlib.util.spec_from_file_location("library_script_locations", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


library = _load()


@pytest.fixture
def bare_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A machine with nothing set: a fake home, no XDG variables, no roots variable, no Windows base."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))  # what `expanduser` reads on Windows
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    for var in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "RESEARCH_ROOTS_CONFIG", "RESEARCH_HOME", "APPDATA"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(library, "WINDOWS", False)  # POSIX by default whatever the runner is
    monkeypatch.setattr(library, "_LEGACY_NOTED", set())  # the notice prints once per process
    return tmp_path


def _windows(bare_env: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Windows with `%APPDATA%` set, as it always is there; returns that base."""
    roaming = bare_env / "AppData" / "Roaming"
    monkeypatch.setattr(library, "WINDOWS", True)
    monkeypatch.setenv("APPDATA", str(roaming))
    return roaming


def _write_legacy(roaming: Path, text: str = "") -> Path:
    path = roaming / "research-library" / "roots.toml"
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_the_default_is_dot_config_on_posix(bare_env: Path):
    assert library.roots_config_path() == bare_env / ".config" / "research-library" / "roots.toml"


def test_windows_gets_dot_config_too_whatever_appdata_says(bare_env: Path, monkeypatch: pytest.MonkeyPatch):
    """`%APPDATA%` being set changes nothing when nothing was ever written there."""
    _windows(bare_env, monkeypatch)
    assert library.roots_config_path() == bare_env / ".config" / "research-library" / "roots.toml"


def test_the_xdg_variable_wins_on_every_os(bare_env: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(bare_env / "elsewhere"))
    assert library.roots_config_path() == bare_env / "elsewhere" / "research-library" / "roots.toml"
    _windows(bare_env, monkeypatch)
    assert library.roots_config_path() == bare_env / "elsewhere" / "research-library" / "roots.toml"


def test_the_skills_own_variable_beats_everything(bare_env: Path, monkeypatch: pytest.MonkeyPatch):
    roaming = _windows(bare_env, monkeypatch)
    _write_legacy(roaming)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(bare_env / "xdg"))
    monkeypatch.setenv("RESEARCH_ROOTS_CONFIG", str(bare_env / "pinned.toml"))
    assert library.roots_config_path() == bare_env / "pinned.toml"


def test_resolving_the_path_creates_nothing(bare_env: Path, monkeypatch: pytest.MonkeyPatch):
    _windows(bare_env, monkeypatch)
    library.roots_config_path()
    assert sorted(p.name for p in bare_env.iterdir()) == []


def test_windows_reads_the_old_file_while_it_is_the_only_copy(
    bare_env: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    """Reading past it would answer with no roots, which reads as a library that never had a second
    drive. The notice names the move once, on stderr, and the roots are the ones in the old file."""
    roaming = _windows(bare_env, monkeypatch)
    old = _write_legacy(roaming, '[[root]]\nname = "bulk"\nkind = "primary"\npath = "D:/lib"\n')

    assert library.roots_config_path() == old
    assert library.roots_config_path() == old  # a second call is quiet
    assert [(r.name, str(r.path)) for r in library.configured_roots()] == [("bulk", str(Path("D:/lib")))]

    captured = capsys.readouterr()
    assert captured.err.count("roots migrate") == 1
    assert str(old) in captured.err
    assert str(bare_env / ".config" / "research-library" / "roots.toml") in captured.err
    assert captured.out == ""


def test_once_the_new_file_exists_the_old_one_is_ignored_quietly(
    bare_env: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    roaming = _windows(bare_env, monkeypatch)
    _write_legacy(roaming)
    new = bare_env / ".config" / "research-library" / "roots.toml"
    new.parent.mkdir(parents=True)
    new.write_text("", encoding="utf-8")
    assert library.roots_config_path() == new
    assert capsys.readouterr().err == ""


def test_posix_never_looks_at_appdata(bare_env: Path, monkeypatch: pytest.MonkeyPatch):
    """WSL inherits an `APPDATA` export from Windows; a POSIX run must still resolve the Linux layout."""
    roaming = _windows(bare_env, monkeypatch)
    monkeypatch.setattr(library, "WINDOWS", False)
    _write_legacy(roaming)
    assert library.roots_config_path() == bare_env / ".config" / "research-library" / "roots.toml"


def test_records_default_to_dot_local_state_on_every_os(bare_env: Path, monkeypatch: pytest.MonkeyPatch):
    """Records of what happened here (the last index, the last verified backup) are state, not config."""
    expected = bare_env / ".local" / "state" / "research-library"
    assert library.state_dir() == expected
    _windows(bare_env, monkeypatch)
    monkeypatch.setenv("LOCALAPPDATA", str(bare_env / "AppData" / "Local"))
    assert library.state_dir() == expected


def test_the_state_variable_wins(bare_env: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(bare_env / "elsewhere"))
    assert library.state_dir() == bare_env / "elsewhere" / "research-library"


def test_a_pinned_config_keeps_its_records_beside_it(bare_env: Path, monkeypatch: pytest.MonkeyPatch):
    """A relocated setup stays one folder, and a test that pins the config never reaches the real home."""
    monkeypatch.setenv("RESEARCH_ROOTS_CONFIG", str(bare_env / "pinned" / "roots.toml"))
    monkeypatch.setenv("XDG_STATE_HOME", str(bare_env / "elsewhere"))
    assert library.state_dir() == bare_env / "pinned"


def test_the_legacy_config_keeps_its_records_beside_it_until_migrated(bare_env: Path, monkeypatch: pytest.MonkeyPatch):
    """A `backup-state.json` or `catalog-cache/` written beside the old file is the only copy: looking
    in the new state directory would report a backed-up root as NOT BACKED UP."""
    roaming = _windows(bare_env, monkeypatch)
    old = _write_legacy(roaming)
    assert library.state_dir() == old.parent


def test_the_catalog_cache_is_kept_in_the_state_directory_not_the_config_one(bare_env: Path):
    root = library.Root("bulk", bare_env / "hdd", "bulk")
    library.save_cache(root, [{"bucket": "docs", "name": "w"}])
    assert (bare_env / ".local" / "state" / "research-library" / "catalog-cache" / "bulk.jsonl").is_file()
    assert not (bare_env / ".config").exists()
    assert library.read_cache(root) == [{"bucket": "docs", "name": "w"}]


def _old_layout(roaming: Path) -> dict[str, Path]:
    """What an earlier version left in `%APPDATA%\\research-library`, with distinct contents."""
    base = roaming / "research-library"
    files = {
        "roots.toml": base / "roots.toml",
        "backup.toml": base / "backup.toml",
        "backup-state.json": base / "backup-state.json",
        "cache": base / "catalog-cache" / "primary.jsonl",
    }
    for name, path in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"old {name}\n", encoding="utf-8")
    return files


def _migrate(capsys: pytest.CaptureFixture[str], *flags: str) -> dict[str, Any]:
    assert library.main(["roots", "migrate", "--json", *flags]) == 0
    return json.loads(capsys.readouterr().out)


def test_migrate_copies_each_file_verified_and_deletes_nothing(
    bare_env: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    old = _old_layout(_windows(bare_env, monkeypatch))
    result = _migrate(capsys)

    config_dir = bare_env / ".config" / "research-library"
    state = bare_env / ".local" / "state" / "research-library"
    moved = {
        old["roots.toml"]: config_dir / "roots.toml",
        old["backup.toml"]: config_dir / "backup.toml",
        old["backup-state.json"]: state / "backup-state.json",
        old["cache"]: state / "catalog-cache" / "primary.jsonl",
    }
    for source, target in moved.items():
        assert target.read_bytes() == source.read_bytes()  # identical
        assert source.is_file()  # and the old one is still there
    assert {row["result"] for row in result["files"]} == {"copied and verified"}
    assert result["old_files_deleted"] == 0
    # From now on the new file is the one read, quietly.
    assert library.roots_config_path() == config_dir / "roots.toml"
    assert library.state_dir() == state


def test_migrate_twice_changes_nothing_the_second_time(
    bare_env: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    _old_layout(_windows(bare_env, monkeypatch))
    _migrate(capsys)
    again = _migrate(capsys)
    assert {row["result"] for row in again["files"]} == {"already there"}


def test_migrate_never_overwrites_a_file_the_new_place_holds(
    bare_env: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    old = _old_layout(_windows(bare_env, monkeypatch))
    new = bare_env / ".config" / "research-library" / "roots.toml"
    new.parent.mkdir(parents=True)
    new.write_text("newer, edited by hand\n", encoding="utf-8")
    result = _migrate(capsys)
    assert new.read_text(encoding="utf-8") == "newer, edited by hand\n"
    rows = {Path(row["from"]).name: row["result"] for row in result["files"]}
    assert rows["roots.toml"] == "kept the new file: the old one differs"
    assert old["roots.toml"].read_text(encoding="utf-8") == "old roots.toml\n"


def test_migrate_dry_run_writes_nothing(
    bare_env: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    _old_layout(_windows(bare_env, monkeypatch))
    result = _migrate(capsys, "--dry-run")
    assert {row["result"] for row in result["files"]} == {"would copy"}
    assert not (bare_env / ".config").exists()
    assert not (bare_env / ".local").exists()


def test_migrate_says_what_it_did_and_that_the_old_files_stay(
    bare_env: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    roaming = _windows(bare_env, monkeypatch)
    _old_layout(roaming)
    assert library.main(["roots", "migrate"]) == 0
    out = capsys.readouterr().out
    assert "copied and verified" in out
    assert f"untouched under {roaming / 'research-library'}" in out
    assert "never deletes" in out


def test_migrate_on_posix_has_nothing_to_do_even_with_an_appdata_export(
    bare_env: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    _old_layout(_windows(bare_env, monkeypatch))
    monkeypatch.setattr(library, "WINDOWS", False)
    assert _migrate(capsys)["files"] == []
    assert not (bare_env / ".config").exists()


def test_migrate_refuses_while_the_config_is_pinned(
    bare_env: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    monkeypatch.setenv("RESEARCH_ROOTS_CONFIG", str(bare_env / "pinned.toml"))
    assert library.main(["roots", "migrate"]) == 1
    assert "pins the config" in capsys.readouterr().err


def test_a_write_on_windows_lands_in_dot_config_never_appdata(bare_env: Path, monkeypatch: pytest.MonkeyPatch):
    """The end-to-end check: `roots add` on a Windows machine with nothing saved creates the new path
    and leaves `%APPDATA%` untouched."""
    roaming = _windows(bare_env, monkeypatch)
    primary, bulk = bare_env / "ssd", bare_env / "hdd"
    for root in (primary, bulk):
        for bucket in library.BUCKETS:
            (root / bucket).mkdir(parents=True)
    monkeypatch.setenv("RESEARCH_HOME", str(primary))

    assert library.main(["roots", "add", "bulk", str(bulk), "--kind", "bulk"]) == 0

    assert (bare_env / ".config" / "research-library" / "roots.toml").is_file()
    assert not roaming.exists()
