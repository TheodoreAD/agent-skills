"""`backup.py`: sources, destinations by volume label, a verified mirror with history, and the
state file `library.py` reads. Real files in `tmp_path`; the volume labels are faked."""

import importlib.util
import json
import os
import shutil
import sqlite3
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


@pytest.fixture
def home(setup: dict[str, Path], tmp_path: Path) -> Path:
    """A home with two harnesses, each holding a credential beside its conversations."""
    root = tmp_path / "home"
    for relative, text in {
        ".claude/projects/p/one.jsonl": "first\n",
        ".claude/projects/p/two.jsonl": "second\n",
        ".claude/.credentials.json": "secret",
        ".claude/settings.json": "secret",
        ".codex/sessions/2026/s.jsonl": "codex\n",
        ".codex/auth.json": "secret",
        ".codex/config.toml": "secret",
    }.items():
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        (root / relative).write_text(text, encoding="utf-8")
    assert backup.main(["register-transcripts", "Freighter", "--home", str(root)]) == 0
    return root


def archive(setup: dict[str, Path], name: str = "claude-code") -> Path:
    return setup["drive"] / "_backups" / "agent-transcripts" / name


def transcript_run(capsys: pytest.CaptureFixture[str]) -> dict[str, dict[str, object]]:
    capsys.readouterr()
    assert backup.main(["--json", "run", "--set", "transcripts"]) == 0
    return {r["source"]: r for r in json.loads(capsys.readouterr().out)["results"]}


def test_transcripts_take_conversations_and_never_credentials(setup, home: Path, capsys: pytest.CaptureFixture[str]):
    results = transcript_run(capsys)
    assert sorted(results) == ["claude-code", "codex"]
    assert all(r["verified"] for r in results.values())
    everything = setup["drive"] / "_backups" / "agent-transcripts"
    assert sorted(p.name for p in everything.rglob("*") if p.is_file()) == ["one.jsonl", "s.jsonl", "two.jsonl"]


def test_a_deleted_transcript_outlives_any_number_of_runs(setup, home: Path, capsys: pytest.CaptureFixture[str]):
    config = backup._read_config()
    for destination in config["destination"]:
        destination["keep"] = 1
    backup._write_config(config)
    transcript_run(capsys)
    (home / ".claude/projects/p/one.jsonl").unlink()
    for turn in range(5):  # more runs with a replaced file than any `keep`
        (home / ".claude/projects/p/two.jsonl").write_text(f"{'x' * turn} rewritten", encoding="utf-8")
        transcript_run(capsys)
    assert (archive(setup) / "current/projects/p/one.jsonl").read_text(encoding="utf-8") == "first\n"
    earlier = [p.read_text(encoding="utf-8") for p in (archive(setup) / backup.HISTORY).rglob("two.jsonl")]
    assert "second\n" in earlier
    assert len(earlier) == 5  # every earlier version, whatever `keep` says


def test_a_transcript_that_only_grew_leaves_no_history(setup, home: Path, capsys: pytest.CaptureFixture[str]):
    transcript_run(capsys)
    with (home / ".claude/projects/p/one.jsonl").open("a", encoding="utf-8") as handle:
        handle.write("more\n")
    assert transcript_run(capsys)["claude-code"]["retired"] == 0
    assert not (archive(setup) / backup.HISTORY).exists()


def test_verify_accepts_a_transcript_still_being_written(setup, home: Path, capsys: pytest.CaptureFixture[str]):
    transcript_run(capsys)
    for name in ("one", "two"):
        with (home / f".claude/projects/p/{name}.jsonl").open("a", encoding="utf-8") as handle:
            handle.write("later\n")
    assert backup.main(["--json", "verify", "--source", "claude-code", "--full"]) == 0
    assert json.loads(capsys.readouterr().out)["results"][0]["checked"] == 2


def test_a_live_database_is_copied_whole_and_opens(setup, home: Path, capsys: pytest.CaptureFixture[str]):
    database = home / ".codex/thread_history_1.sqlite"
    writer = sqlite3.connect(database)
    writer.execute("PRAGMA journal_mode=WAL")
    writer.execute("CREATE TABLE turns (text)")
    writer.execute("INSERT INTO turns VALUES ('still in the wal')")
    writer.commit()
    try:
        assert transcript_run(capsys)["codex"]["verified"]
    finally:
        writer.close()
    restored = sqlite3.connect(archive(setup, "codex") / "current" / "thread_history_1.sqlite")
    assert restored.execute("SELECT text FROM turns").fetchall() == [("still in the wal",)]
    restored.close()


def test_reading_a_closed_database_does_not_make_it_look_changed(setup, home: Path, capsys: pytest.CaptureFixture[str]):
    database = home / ".codex/thread_history_1.sqlite"
    writer = sqlite3.connect(database)
    writer.execute("PRAGMA journal_mode=WAL")
    writer.execute("CREATE TABLE turns (text)")
    writer.commit()
    writer.close()
    os.utime(database, (1_700_000_000, 1_700_000_000))
    transcript_run(capsys)
    assert transcript_run(capsys)["codex"]["copied"] == 0
    assert backup.main(["--json", "verify", "--source", "codex", "--full"]) == 0
    assert json.loads(capsys.readouterr().out)["results"][0]["skipped"] == 0


def test_a_harness_installed_later_is_picked_up_and_a_removed_one_keeps_its_archive(
    setup, home: Path, capsys: pytest.CaptureFixture[str]
):
    transcript_run(capsys)
    (home / ".cursor/chats/a").mkdir(parents=True)
    (home / ".cursor/chats/a/meta.json").write_text("{}", encoding="utf-8")
    shutil.rmtree(home / ".codex")
    results = transcript_run(capsys)
    assert results["codex"]["missing"]
    assert results["cursor"]["copied"] == 1
    assert (archive(setup, "codex") / "current/sessions/2026/s.jsonl").is_file()


def test_each_set_goes_only_to_its_own_destination(setup, home: Path):
    assert backup.main(["run"]) == 0
    assert not (setup["drive"] / "backups" / "claude-code").exists()
    assert not (setup["drive"] / "_backups" / "agent-transcripts" / "library-primary").exists()
