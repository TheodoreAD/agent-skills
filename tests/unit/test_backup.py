"""`backup.py`: sources, destinations by volume label, a verified mirror with history, and the
state file `library.py` reads. Real files in `tmp_path`; the volume labels are faked."""

# pyright: reportAny=false, reportExplicitAny=false

import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[2] / "skills" / "research-library" / "scripts"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


library = _load("library", SKILL / "library.py")
backup = _load("backup_under_test", SKILL / "backup.py")


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    monkeypatch.setenv("RESEARCH_ROOTS_CONFIG", str(tmp_path / "cfg" / "roots.toml"))
    source, drive = tmp_path / "lib", tmp_path / "freighter"
    (source / "docs" / "w").mkdir(parents=True)
    drive.mkdir()
    (source / "docs" / "w" / "a.txt").write_text("alpha", encoding="utf-8")
    (source / "docs" / "w" / "b.txt").write_text("beta", encoding="utf-8")
    monkeypatch.setenv("RESEARCH_HOME", str(source))
    monkeypatch.setattr(backup, "volume_labels", lambda: {"Freighter": drive})
    monkeypatch.setattr(backup, "_check_apart", lambda *_: None)  # one test volume holds both here
    assert backup.main(["register-roots"]) == 0
    assert backup.main(["add-destination", "Freighter", "--keep", "2"]) == 0
    return {"source": source, "drive": drive, "cfg": tmp_path / "cfg"}


def backed(setup: dict[str, Path]) -> Path:
    return setup["drive"] / "backups" / "library-primary" / "current"


def test_register_roots_adds_each_root_once(setup):
    assert backup.main(["register-roots"]) == 0
    sources = backup._read_config()["source"]
    assert [(s["name"], s["path"]) for s in sources] == [("library-primary", str(setup["source"]))]


def test_a_destination_must_be_a_connected_label(setup, capsys: pytest.CaptureFixture[str]):
    assert backup.main(["add-destination", "Nowhere"]) == 1
    assert "no connected volume is labelled Nowhere; connected: Freighter" in capsys.readouterr().err


def test_dry_run_writes_nothing(setup, capsys: pytest.CaptureFixture[str]):
    assert backup.main(["--json", "run", "--dry-run"]) == 0
    result = json.loads(capsys.readouterr().out)["results"][0]
    assert (result["copied"], result["kept"]) == (2, 0)
    assert not (setup["drive"] / "backups").exists()


def test_run_copies_verifies_and_records_the_state(setup, capsys: pytest.CaptureFixture[str]):
    assert backup.main(["--json", "run"]) == 0
    result = json.loads(capsys.readouterr().out)["results"][0]
    assert (result["copied"], result["verified"]) == (2, True)
    assert (backed(setup) / "docs" / "w" / "a.txt").read_text(encoding="utf-8") == "alpha"
    root = library.Root("primary", setup["source"], "primary")
    assert library.backed_up_on(root) != ""
    assert backup.main(["--json", "run"]) == 0
    again = json.loads(capsys.readouterr().out)["results"][0]
    assert (again["copied"], again["kept"]) == (0, 2)


def test_unpinned_the_config_and_the_record_sit_apart_in_the_xdg_directories(
    setup, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """`backup.toml` is configuration (`$XDG_CONFIG_HOME`); `backup-state.json` is a record of what
    happened here (`$XDG_STATE_HOME`), and `library.py` reads it from there."""
    monkeypatch.delenv("RESEARCH_ROOTS_CONFIG")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg-state"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))  # so no run here can see the real one
    assert backup.main(["register-roots"]) == 0
    assert backup.main(["add-destination", "Freighter"]) == 0
    assert backup.main(["run"]) == 0
    config_dir = tmp_path / "xdg-config" / "research-library"
    state_dir = tmp_path / "xdg-state" / "research-library"
    assert (config_dir / "backup.toml").is_file()
    assert (state_dir / "backup-state.json").is_file()
    assert not (config_dir / "backup-state.json").exists()
    assert library.backed_up_on(library.Root("primary", setup["source"], "primary")) != ""


def test_a_changed_or_deleted_file_moves_to_history_never_away(setup, capsys: pytest.CaptureFixture[str]):
    backup.main(["run"])
    capsys.readouterr()
    (setup["source"] / "docs" / "w" / "a.txt").write_text("alpha two", encoding="utf-8")
    (setup["source"] / "docs" / "w" / "b.txt").unlink()
    assert backup.main(["--json", "run"]) == 0
    result = json.loads(capsys.readouterr().out)["results"][0]
    assert result["retired"] == 2
    history = list((setup["drive"] / "backups" / "library-primary" / backup.HISTORY).rglob("*.txt"))
    assert sorted(p.name for p in history) == ["a.txt", "b.txt"]
    assert (backed(setup) / "docs" / "w" / "a.txt").read_text(encoding="utf-8") == "alpha two"


def test_history_keeps_only_the_newest_folders(tmp_path: Path):
    history = tmp_path / "h"
    for stamp in ("2026-01-01", "2026-01-02", "2026-01-03"):
        (history / stamp).mkdir(parents=True)
    backup._prune_history(history, 2)
    assert sorted(p.name for p in history.iterdir()) == ["2026-01-02", "2026-01-03"]


def test_verify_finds_a_copy_that_does_not_match_its_source(setup, capsys: pytest.CaptureFixture[str]):
    backup.main(["run"])
    capsys.readouterr()
    copy = backed(setup) / "docs" / "w" / "a.txt"
    original = setup["source"] / "docs" / "w" / "a.txt"
    copy.write_text("alphX", encoding="utf-8")  # same size, other bytes
    os.utime(copy, (original.stat().st_atime, original.stat().st_mtime))
    assert backup.main(["--json", "verify", "--full"]) == 2
    result = json.loads(capsys.readouterr().out)["results"][0]
    assert result["bad"] == ["docs/w/a.txt"]
    assert result["ok"] is False


def test_a_source_and_destination_on_one_volume_are_refused(tmp_path: Path):
    with pytest.raises(backup.BackupError, match="same volume"):
        backup._check_apart(tmp_path, tmp_path)


def test_a_disconnected_destination_stops_with_its_label(
    setup, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    monkeypatch.setattr(backup, "volume_labels", lambda: {})
    assert backup.main(["run"]) == 1
    assert "destination Freighter is not connected" in capsys.readouterr().err


def test_status_says_not_backed_up_until_a_verified_run(setup, capsys: pytest.CaptureFixture[str]):
    backup.main(["status"])
    assert "NOT BACKED UP" in capsys.readouterr().out
    backup.main(["run"])
    capsys.readouterr()
    backup.main(["status"])
    assert "backed up" in capsys.readouterr().out
