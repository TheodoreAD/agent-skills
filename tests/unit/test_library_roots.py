"""`library.py roots`, the union of several roots for reading, the rules for writing, `move`, `prune`
and `archive`. Real files in `tmp_path`; an offline root is a path that is not there."""

# pyright: reportAny=false, reportExplicitAny=false
# pyrefly: ignore-errors[explicit-any]

import argparse
import importlib.util
import json
import sys
import threading
from pathlib import Path
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "skills" / "research-library" / "scripts" / "library.py"


def _load():
    spec = importlib.util.spec_from_file_location("library_script_roots", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


library = _load()


def make_root(path: Path) -> Path:
    for bucket in library.BUCKETS:
        (path / bucket).mkdir(parents=True, exist_ok=True)
    return path


def add_entry(root: Path, bucket: str, name: str, files: dict[str, bytes] | None = None) -> Path:
    entry = root / bucket / name
    for relative, data in (files or {"a.txt": b"hello"}).items():
        (entry / relative).parent.mkdir(parents=True, exist_ok=True)
        (entry / relative).write_bytes(data)
    (entry / "SOURCE.md").write_text(
        f"url: https://example.org/{name}\nkind: asset-pack\nref: r\nfetched: 2026-12-01\nlicense: CC0\n",
        encoding="utf-8",
    )
    return entry


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """A primary and a bulk root, both configured."""
    config = tmp_path / "config" / "roots.toml"
    monkeypatch.setenv("RESEARCH_ROOTS_CONFIG", str(config))
    primary, bulk = make_root(tmp_path / "ssd"), make_root(tmp_path / "hdd")
    monkeypatch.setenv("RESEARCH_HOME", str(primary))
    assert library.main(["roots", "add", "bulk", str(bulk), "--kind", "bulk"]) == 0
    return {"config": config, "primary": primary, "bulk": bulk, "tmp": tmp_path}


def run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, dict[str, Any]]:
    code = library.main([*argv, "--json"])
    out = capsys.readouterr().out
    return code, json.loads(out) if out.strip().startswith(("{", "[")) else {}


def test_a_drive_that_never_answers_is_unknown_and_holds_nothing_up(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    never = threading.Event()
    asked: list[str] = []

    def label(drive: Path) -> str | None:
        letter = str(drive)[0]
        asked.append(letter)
        if letter == "Z":
            never.wait()
        return "Freighter" if letter == "D" else None

    monkeypatch.setattr(library, "WINDOWS", True)
    monkeypatch.setattr(library, "DRIVE_ANSWER_SECONDS", 0.2)
    monkeypatch.setattr(library, "_SILENT_DRIVES", set())
    monkeypatch.setattr(library, "_drive_label", label)
    try:
        assert list(library.volume_labels()) == ["Freighter"]
        assert list(library.volume_labels()) == ["Freighter"]
    finally:
        never.set()
    assert asked.count("Z") == 1, "a silent drive is not asked again in the same run"
    assert capsys.readouterr().err.count("drive Z: did not answer") == 1


def test_no_config_is_the_one_default_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("RESEARCH_HOME", str(make_root(tmp_path / "lib")))
    roots = library.configured_roots()
    assert [(r.name, r.kind, r.path) for r in roots] == [("primary", "primary", tmp_path / "lib")]


def test_add_writes_the_primary_and_the_new_root(world):
    names = [(r.name, r.kind) for r in library.configured_roots()]
    assert names == [("primary", "primary"), ("bulk", "bulk")]
    assert "[[root]]" in world["config"].read_text(encoding="utf-8")


def test_research_home_replaces_the_primary_path(world, monkeypatch: pytest.MonkeyPatch):
    other = make_root(world["tmp"] / "elsewhere")
    monkeypatch.setenv("RESEARCH_HOME", str(other))
    assert library.configured_roots()[0].path == other


def test_add_refuses_a_second_primary_an_overlap_and_a_missing_path(world, capsys: pytest.CaptureFixture[str]):
    for argv in (
        ["roots", "add", "x", str(world["tmp"] / "x"), "--kind", "primary"],
        ["roots", "add", "x", str(world["primary"] / "inside")],
        ["roots", "add", "x", str(world["tmp"] / "not-there")],
        ["roots", "add", "x", "relative/path"],
        ["roots", "add", "BAD NAME", str(world["tmp"] / "y")],
    ):
        assert library.main(argv) == 1, argv
    assert "error:" in capsys.readouterr().err


def test_add_creates_the_buckets_on_request(world):
    new = world["tmp"] / "cold"
    assert library.main(["roots", "add", "cold", str(new), "--kind", "archive", "--create"]) == 0
    assert all((new / b).is_dir() for b in library.BUCKETS)


def test_remove_touches_no_files(world):
    add_entry(world["bulk"], "docs", "w")
    assert library.main(["roots", "remove", "bulk"]) == 0
    assert (world["bulk"] / "docs" / "w" / "a.txt").is_file()
    assert [r.name for r in library.configured_roots()] == ["primary"]
    assert library.main(["roots", "remove", "primary"]) == 1


def test_kind_changes_but_keeps_one_primary(world):
    assert library.main(["roots", "kind", "bulk", "--kind", "archive"]) == 0
    assert library.configured_roots()[1].kind == "archive"
    assert library.main(["roots", "kind", "bulk", "--kind", "primary"]) == 1


def test_list_reports_entries_size_and_free_space(world, capsys: pytest.CaptureFixture[str]):
    add_entry(world["bulk"], "docs", "w", {"big.bin": b"x" * 5000})
    _, payload = run(capsys, "roots", "list")
    rows = {r["name"]: r for r in payload["roots"]}
    assert rows["bulk"]["entries"] == 1
    assert rows["bulk"]["online"] is True
    assert "free_gb" in rows["bulk"]
    assert rows["primary"]["entries"] == 0


def test_drives_are_listed_read_only(world, capsys: pytest.CaptureFixture[str]):
    before = sorted(p.name for p in world["tmp"].iterdir())
    _, payload = run(capsys, "roots", "drives")
    assert payload["drives"]
    assert {"drive", "kind", "free_gb", "total_gb"} <= set(payload["drives"][0])
    assert sorted(p.name for p in world["tmp"].iterdir()) == before


def test_an_entry_in_the_bulk_root_is_found_and_the_first_root_wins(world, capsys: pytest.CaptureFixture[str]):
    add_entry(world["bulk"], "docs", "only-bulk")
    add_entry(world["bulk"], "docs", "both", {"a.txt": b"bulk copy"})
    add_entry(world["primary"], "docs", "both", {"a.txt": b"primary copy"})
    roots = library.configured_roots()
    assert library.locate_entry(roots, "only-bulk").name == "bulk"
    assert library.locate_entry(roots, "both").name == "primary"
    assert library.locate_entry(roots, "nowhere") is None
    code, payload = run(capsys, "map", "only-bulk")
    assert code == 0
    assert payload["entry"].endswith("only-bulk") or "only-bulk" in json.dumps(payload)


def test_index_fans_out_and_reports_an_entry_held_twice(world, capsys: pytest.CaptureFixture[str]):
    add_entry(world["bulk"], "docs", "both")
    add_entry(world["primary"], "docs", "both")
    add_entry(world["bulk"], "docs", "big")
    _, payload = run(capsys, "index")
    assert set(payload["roots"]) == {"primary", "bulk"}
    assert payload["held_twice"] == {"docs/both": ["primary", "bulk"]}
    assert (world["bulk"] / "INDEX.md").is_file()
    assert (world["primary"] / "INDEX.md").is_file()


def test_an_offline_root_is_skipped_with_a_notice_and_its_entries_are_remembered(
    world, capsys: pytest.CaptureFixture[str]
):
    add_entry(world["bulk"], "docs", "far-away")
    library.main(["index", "--json"])
    capsys.readouterr()
    moved = world["bulk"].rename(world["tmp"] / "unplugged")
    assert not moved.parent.joinpath("hdd").exists()
    code, payload = run(capsys, "check")
    assert code == 0
    assert payload["offline"] == [{"name": "bulk", "path": str(world["bulk"]), "entries_on_offline_root": 1}]
    assert list(payload["roots"]) == ["primary"]
    with pytest.raises(library.LibraryError, match="on an offline root: bulk"):
        library.locate_entry(library.configured_roots(), "far-away")
    assert library.main(["index", "--grep", "far-away"]) == 0
    assert "[on an offline root: bulk]" in capsys.readouterr().out
    assert library.main(["add", "https://github.com/o/r", "--bulk", "--dry-run"]) == 1
    assert "offline" in capsys.readouterr().err


def test_bulk_flag_and_root_name_choose_where_writes_go(world, capsys: pytest.CaptureFixture[str]):
    code, payload = run(capsys, "index", "--bulk")
    assert code == 0
    assert payload["root"] == str(world["bulk"])
    code, payload = run(capsys, "index", "--root", "bulk")
    assert payload["root"] == str(world["bulk"])
    code, payload = run(capsys, "index")
    assert set(payload["roots"]) == {"primary", "bulk"}  # no flag, several roots: a listing reads all


def test_wiki_with_images_goes_to_the_bulk_root(world, monkeypatch: pytest.MonkeyPatch):
    seen: list[str] = []
    monkeypatch.setitem(library.COMMANDS, "wiki", lambda args, runner: seen.append(args.root) or {})
    library.main(["wiki", "https://w.example.org/", "--images", "--json"])
    library.main(["wiki", "https://w.example.org/", "--json"])
    assert seen == [str(world["bulk"]), str(world["primary"])]


def test_the_cloud_warning_names_the_folder():
    assert "cloud-synced (onedrive)" in library.cloud_warning(Path("C:/Users/x/OneDrive/research"))
    assert library.cloud_warning(Path("D:/research")) == ""


def test_move_carries_the_record_and_both_indexes_follow(world, capsys: pytest.CaptureFixture[str]):
    add_entry(world["primary"], "docs", "site", {"pages/a.wiki": b"text", "files/x.png": b"png"})
    code, dry = run(capsys, "move", "docs/site", "--to", "bulk", "--dry-run")
    assert dry["from"] == "primary"
    assert (world["primary"] / "docs" / "site").is_dir()
    code, payload = run(capsys, "move", "docs/site", "--to", "bulk")
    assert code == 0
    assert payload["to"] == "bulk"
    moved = world["bulk"] / "docs" / "site"
    assert (moved / "SOURCE.md").is_file()
    assert (moved / "files" / "x.png").read_bytes() == b"png"
    assert not (world["primary"] / "docs" / "site").exists()
    assert library.main(["move", "docs/site", "--to", "bulk"]) == 1  # already there, and no longer in primary


def test_move_across_volumes_copies_verifies_then_deletes(world, monkeypatch: pytest.MonkeyPatch):
    add_entry(world["primary"], "docs", "site", {"a.bin": b"1234"})
    monkeypatch.setattr(library, "_same_volume", lambda a, b: False)
    assert library.main(["move", "docs/site", "--to", "bulk", "--json"]) == 0
    assert (world["bulk"] / "docs" / "site" / "a.bin").read_bytes() == b"1234"
    assert not (world["primary"] / "docs" / "site").exists()


def test_move_refuses_a_name_the_destination_holds(world):
    add_entry(world["primary"], "docs", "site")
    add_entry(world["bulk"], "docs", "site")
    assert library.main(["move", "docs/site", "--to", "bulk", "--from", "primary", "--json"]) == 1
    assert (world["primary"] / "docs" / "site" / "a.txt").is_file()


def prune_args(entry: str, **extra) -> list[str]:
    return [
        "prune",
        entry,
        *[x for k, v in extra.items() for x in (f"--{k.replace('_', '-')}", *([v] if v is not True else []))],
    ]


def test_prune_dry_run_deletes_nothing(world, capsys: pytest.CaptureFixture[str]):
    add_entry(world["bulk"], "docs", "site", {"files/s.png": b"x" * 10, "files/logo.png": b"y", "pages/a.wiki": b"t"})
    _, payload = run(capsys, "prune", "docs/site", "--keep", "pages/*", "--dry-run")
    assert payload["dropped"] == 2
    assert payload["kept"] == 2  # the page and SOURCE.md
    assert (world["bulk"] / "docs" / "site" / "files" / "s.png").is_file()
    assert not (world["bulk"] / "docs" / "site" / "PRUNED.tsv").exists()


def test_prune_drops_records_and_protects_the_record_files(world, capsys: pytest.CaptureFixture[str]):
    entry = add_entry(
        world["bulk"], "docs", "site", {"files/s.png": b"sprite", "files/logo.png": b"l", "FILES.tsv": b"h\n"}
    )
    _, payload = run(capsys, "prune", "docs/site", "--drop", "*logo*", "--reason", "not art")
    assert payload["dropped"] == 1
    assert not (entry / "files" / "logo.png").exists()
    assert (entry / "files" / "s.png").is_file()
    rows = (entry / "PRUNED.tsv").read_text(encoding="utf-8").splitlines()
    assert rows[0] == library.PRUNED_HEADER
    assert rows[1].startswith("files/logo.png\t1\t")
    assert "\tnot art\t" in rows[1]
    assert "pruned:" in (entry / "SOURCE.md").read_text(encoding="utf-8")
    _, again = run(capsys, "prune", "docs/site", "--drop-all")
    assert (entry / "FILES.tsv").is_file()
    assert (entry / "SOURCE.md").is_file()
    assert not (entry / "files").exists()
    assert again["dropped"] == 1


def test_prune_takes_a_rules_file_and_a_keep_list(world, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    entry = add_entry(world["bulk"], "docs", "site", {"files/a.png": b"1", "files/b.png": b"2", "files/c.gif": b"3"})
    listed = tmp_path / "keep.txt"
    listed.write_text("files/c.gif\n", encoding="utf-8")
    rules = tmp_path / "rules.txt"
    rules.write_text(f"# only sprites\nkeep *.png\ndrop b.png\nlist {listed}\n", encoding="utf-8")
    run(capsys, "prune", "docs/site", "--rules", str(rules))
    left = sorted(p.name for p in (entry / "files").iterdir())
    assert left == ["a.png", "c.gif"]


def test_prune_refuses_a_clone_and_a_prune_with_no_rule(world):
    clone = add_entry(world["primary"], "repos", "github.com--o--r")
    (clone / ".git").mkdir()
    assert library.main(["prune", "repos/github.com--o--r", "--drop-all", "--json"]) == 1
    add_entry(world["primary"], "docs", "d")
    assert library.main(["prune", "docs/d", "--json"]) == 1


def test_archive_maps_a_wiki_and_an_archive_to_the_commands_that_exist(world, monkeypatch: pytest.MonkeyPatch):
    seen: list[argparse.Namespace] = []
    monkeypatch.setattr(library, "dispatch", lambda args, runner: seen.append(args) or {})
    library.cmd_archive(
        library.build_parser().parse_args(["archive", "add", "https://w.example.org/", "--args", "--max-images 5"]),
        None,
    )
    library.cmd_archive(
        library.build_parser().parse_args(["archive", "add", "https://x.org/pack.zip", "--args", "--license CC0"]),
        None,
    )
    wiki, asset = seen
    assert (wiki.command, wiki.images, wiki.bulk, wiki.max_images) == ("wiki", True, True, 5)
    assert (asset.command, asset.bulk, asset.license) == ("asset", True, "CC0")


def test_a_path_root_still_works_without_any_config(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    lone = make_root(tmp_path / "lone")
    add_entry(lone, "docs", "d")
    code, payload = run(capsys, "index", "--root", str(lone))
    assert code == 0
    assert payload["entries"] == 1


def test_a_root_added_by_volume_label_follows_the_label_not_the_drive_letter(world, monkeypatch: pytest.MonkeyPatch):
    first, second = world["tmp"] / "letter-f", world["tmp"] / "letter-g"
    first.mkdir()
    second.mkdir()
    monkeypatch.setattr(library, "volume_labels", lambda: {"Freighter": first})
    assert library.main(["roots", "add", "research", "research", "--volume", "Freighter", "--create"]) == 0
    text = world["config"].read_text(encoding="utf-8")
    assert 'volume = "Freighter"' in text
    assert 'path = "research"' in text
    assert str(first) not in text
    assert library.configured_roots()[-1].path == first / "research"
    (first / "research").rename(second / "research")  # the drive came back as another letter
    monkeypatch.setattr(library, "volume_labels", lambda: {"Freighter": second})
    assert library.configured_roots()[-1].path == second / "research"
    monkeypatch.setattr(library, "volume_labels", lambda: {})
    gone = library.configured_roots()[-1]
    assert gone.online is False
    assert library.main(["roots", "add", "x", "y", "--volume", "Nowhere"]) == 1


def test_first_changes_the_reading_order(world):
    assert library.main(["roots", "first", "bulk"]) == 0
    assert [r.name for r in library.configured_roots()] == ["bulk", "primary"]
    assert next(r for r in library.configured_roots() if r.kind == "primary").name == "primary"


# --------------------------------------------------------------------------------------------
# one copy of each item


def hold(root: Path, bucket: str, name: str, url: str) -> Path:
    entry = root / bucket / name
    entry.mkdir(parents=True)
    (entry / "SOURCE.md").write_text(f"url: {url}\nkind: site-mirror\nref: r\nfetched: f\n", encoding="utf-8")
    return entry


@pytest.fixture
def two_roots(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    monkeypatch.setenv("RESEARCH_ROOTS_CONFIG", str(tmp_path / "cfg" / "roots.toml"))
    primary, bulk = make_root(tmp_path / "ssd"), make_root(tmp_path / "hdd")
    monkeypatch.setenv("RESEARCH_HOME", str(primary))
    assert library.main(["roots", "add", "bulk", str(bulk), "--kind", "bulk"]) == 0
    return primary, bulk


@pytest.mark.parametrize(
    ("name", "url"),
    [("example.org--a", ""), ("another-name", "https://Example.org/a?utm_source=x#top")],
    ids=["same-name", "same-url-under-another-name"],
)
def test_an_item_held_on_any_root_is_found_before_a_second_copy_is_made(two_roots, name, url):
    primary, bulk = two_roots
    held = hold(bulk, "pages", "example.org--a", "https://example.org/a")
    assert library.held_entry(primary, "pages", name, url).resolve() == held.resolve()
    assert library.held_entry(primary, "assets", name, url) == primary / "assets" / name  # another kind of item
    assert library.held_entry(primary, "pages", "new", "https://example.org/new") == primary / "pages" / "new"


def test_a_library_given_by_path_is_its_own(two_roots, tmp_path):
    _, bulk = two_roots
    _ = hold(bulk, "pages", "example.org--a", "https://example.org/a")
    other = make_root(tmp_path / "elsewhere")
    assert library.held_entry(other, "pages", "example.org--a", "https://example.org/a").parent == other / "pages"


@pytest.mark.parametrize("name", ["example.org--a", "again"], ids=["same-name", "same-url"])
def test_page_refuses_what_another_root_holds_and_names_it(two_roots, capsys, name):
    _, bulk = two_roots
    _ = hold(bulk, "pages", "example.org--a", "https://example.org/a")
    assert library.main(["page", "https://example.org/a", "--name", name]) == 1
    assert "example.org--a already exists" in capsys.readouterr().err
    assert not (two_roots[0] / "pages" / name).exists()


def test_an_item_on_an_offline_root_is_an_error_not_a_second_fetch(two_roots, capsys):
    primary, bulk = two_roots
    _ = hold(bulk, "pages", "example.org--a", "https://example.org/a")
    assert library.main(["index"]) == 0  # the last catalog, kept for when the drive is away
    bulk.rename(bulk.with_name("unplugged"))
    with pytest.raises(library.LibraryError, match="offline root: bulk"):
        library.held_entry(primary, "pages", "again", "https://example.org/a")
    capsys.readouterr()
