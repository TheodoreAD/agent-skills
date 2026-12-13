"""`library.py lens` and `ask`: one project's interests asked of every root."""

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
    spec = importlib.util.spec_from_file_location("library_script_lens", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


library = _load()


def add_entry(root: Path, bucket: str, name: str, url: str = "", kind: str = "site-mirror") -> None:
    entry = root / bucket / name
    entry.mkdir(parents=True)
    (entry / "a.txt").write_text("x", encoding="utf-8")
    (entry / "SOURCE.md").write_text(
        f"url: {url or 'https://example.org/' + name}\nkind: {kind}\nref: r\nfetched: 2026-12-01\nlicense: CC0\n",
        encoding="utf-8",
    )


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    config = tmp_path / "cfg" / "roots.toml"
    monkeypatch.setenv("RESEARCH_ROOTS_CONFIG", str(config))
    primary, bulk = tmp_path / "ssd", tmp_path / "hdd"
    for root in (primary, bulk):
        for bucket in library.BUCKETS:
            (root / bucket).mkdir(parents=True)
    monkeypatch.setenv("RESEARCH_HOME", str(primary))
    library.main(["roots", "add", "bulk", str(bulk), "--kind", "bulk"])
    add_entry(primary, "pages", "store.steampowered.com--xcom", "https://store.steampowered.com/app/1")
    add_entry(primary, "pages", "example.org--isometric-cutaway-walls", kind="page")
    add_entry(bulk, "docs", "www.ufopaedia.org--wiki")
    add_entry(primary, "repos", "github.com--o--isometric-engine", kind="repo")
    work = tmp_path / "game"
    work.mkdir()
    monkeypatch.chdir(work)
    assert (
        library.main(
            [
                *("lens", "init", "game", "--keywords", "isometric,cutaway,wall"),
                *("--include", "pages/store.*", "--include", "docs/*wiki", "--exclude", "repos/*"),
                *("--want", "isometric wall cutaways", "--want", "x-com tilesets"),
            ]
        )
        == 0
    )
    return {"primary": primary, "bulk": bulk, "work": work, "config": config}


def ask(capsys: pytest.CaptureFixture[str], *argv: str) -> dict[str, Any]:
    assert library.main(["ask", *argv, "--json"]) == 0
    return json.loads(capsys.readouterr().out)


def test_init_writes_the_lens_file_in_the_project(project):
    text = (project["work"] / ".research" / "lens-game.toml").read_text(encoding="utf-8")
    assert 'name = "game"' in text
    assert '"pages/store.*"' in text
    lens = library.find_lens(None)
    assert (lens.name, lens.keywords, lens.wants[0]) == (
        "game",
        ("isometric", "cutaway", "wall"),
        "isometric wall cutaways",
    )
    assert library.main(["lens", "init", "game"]) == 1  # never overwrites


def test_init_writes_the_checkout_only_when_asked(project):
    assert library.find_lens(None).checkout == ""
    assert library.main(["lens", "init", "art", "--checkout", "images"]) == 0
    assert library.find_lens("art").checkout == "images"


def test_a_lens_is_found_by_name_by_path_and_by_walking_up(project):
    deeper = project["work"] / "src" / "x"
    deeper.mkdir(parents=True)
    assert library.find_lens(None, deeper).name == "game"
    assert library.find_lens(str(project["work"] / ".research" / "lens-game.toml")).name == "game"
    with pytest.raises(library.LibraryError, match="no lens named other"):
        library.find_lens("other")


def test_several_lenses_need_a_name(project):
    library.main(["lens", "init", "second"])
    with pytest.raises(library.LibraryError, match="several lenses"):
        library.find_lens(None)
    assert library.find_lens("second").name == "second"


def test_ask_names_the_root_and_the_backup_state(project, capsys: pytest.CaptureFixture[str]):
    library.main(["lens", "index", "--lens", "game"])
    capsys.readouterr()
    answer = ask(capsys, "--lens", "game", "ufopaedia")
    assert [(h["entry"], h["root"], h["online"], h["backed_up"]) for h in answer["hits"]] == [
        ("docs/www.ufopaedia.org--wiki", "bulk", True, "")
    ]
    state = {"sources": {str(project["bulk"].resolve()).casefold(): {"verified": "2026-12-10"}}}
    project["config"].with_name("backup-state.json").write_text(json.dumps(state), encoding="utf-8")
    assert ask(capsys, "--lens", "game", "ufopaedia")["hits"][0]["backed_up"] == "2026-12-10"


def test_the_lens_narrows_and_all_widens(project, capsys: pytest.CaptureFixture[str]):
    inside = ask(capsys, "--lens", "game", "isometric")
    assert inside["hits"] == []  # the cutaway page and the engine clone are not of interest by rules
    wide = ask(capsys, "--lens", "game", "isometric", "--all")
    assert {h["entry"] for h in wide["hits"]} == {
        "pages/example.org--isometric-cutaway-walls",
        "repos/github.com--o--isometric-engine",
    }
    assert not any(h["in_lens"] for h in wide["hits"])


def test_a_word_nothing_matches_is_reported_as_a_gap(project, capsys: pytest.CaptureFixture[str]):
    answer = ask(capsys, "--all", "isometric zeppelin")
    assert answer["hits"] == []
    assert {"word": "zeppelin", "entries": 0} in answer["gaps"]
    assert answer["next"]


def test_text_output_marks_gaps_and_next_steps(project, capsys: pytest.CaptureFixture[str]):
    assert library.main(["ask", "--all", "zeppelin"]) == 0
    out = capsys.readouterr().out
    assert "held (0)" in out
    assert '"zeppelin" matches no entry' in out
    assert "next:" in out


def test_an_offline_root_answers_from_its_cached_catalog(project, capsys: pytest.CaptureFixture[str]):
    library.main(["index"])
    capsys.readouterr()
    project["bulk"].rename(project["bulk"].with_name("unplugged"))
    answer = ask(capsys, "--lens", "game", "ufopaedia")
    assert [(h["root"], h["online"]) for h in answer["hits"]] == [("bulk", False)]
    assert answer["offline"] == ["bulk"]
    assert library.main(["ask", "--lens", "game", "ufopaedia"]) == 0
    assert "connect the root bulk" in capsys.readouterr().out


def test_index_writes_interest_per_root_and_dry_run_writes_nothing(project, capsys: pytest.CaptureFixture[str]):
    library.main(["lens", "index", "--lens", "game", "--dry-run"])
    assert not (project["primary"] / "INTEREST.jsonl").exists()
    library.main(["lens", "index", "--lens", "game"])
    rows = [json.loads(x) for x in (project["primary"] / "INTEREST.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [r["entry"] for r in rows] == ["pages/store.steampowered.com--xcom"]
    bulk_rows = (project["bulk"] / "INTEREST.jsonl").read_text(encoding="utf-8")
    assert "www.ufopaedia.org--wiki" in bulk_rows


def test_a_hand_tag_survives_a_rebuild_and_an_untag_removes_an_auto_member(project):
    library.main(["lens", "tag", "pages/example.org--isometric-cutaway-walls"])
    library.main(["lens", "untag", "pages/store.steampowered.com--xcom"])
    library.main(["lens", "index", "--lens", "game"])
    rows = {r["entry"]: r["how"] for r in library.read_interest(project["primary"], "game")}
    assert rows["pages/example.org--isometric-cutaway-walls"] == "tagged"
    assert rows["pages/store.steampowered.com--xcom"] == "untagged"
    members = library.lens_members(library.find_lens("game"), library.catalog(project["primary"]), rows)
    assert [m["entry"] for m in members] == ["pages/example.org--isometric-cutaway-walls"]


def test_suggest_shows_keyword_matches_and_apply_tags_them(project, capsys: pytest.CaptureFixture[str]):
    library.main(["lens", "suggest", "--lens", "game", "--json"])
    payload = json.loads(capsys.readouterr().out)
    suggested = {s["entry"] for r in payload["roots"] for s in r["suggested"]}
    assert "pages/example.org--isometric-cutaway-walls" in suggested
    assert "repos/github.com--o--isometric-engine" in suggested  # exclude shapes membership, not suggestions
    library.main(["lens", "suggest", "--lens", "game", "--apply"])
    rows = {r["entry"]: r["how"] for r in library.read_interest(project["primary"], "game")}
    assert rows["pages/example.org--isometric-cutaway-walls"] == "tagged"


def test_report_lists_wants_held_and_gaps_and_backup_state(project, capsys: pytest.CaptureFixture[str]):
    library.main(["lens", "report", "--lens", "game", "--json"])
    report = json.loads(capsys.readouterr().out)
    wants = {w["want"]: w for w in report["wants"]}
    assert wants["isometric wall cutaways"]["held"] == 1  # the page named isometric-cutaway-walls
    assert wants["x-com tilesets"]["gap"] is True
    assert {s["root"]: s["backed_up"] for s in report["state"]} == {"primary": "", "bulk": ""}


def test_members_lists_what_a_relocation_would_move(project, capsys: pytest.CaptureFixture[str]):
    library.main(["lens", "index", "--lens", "game"])
    capsys.readouterr()
    library.main(["lens", "members", "--lens", "game", "--root", "primary"])
    assert capsys.readouterr().out.split() == ["primary", "pages/store.steampowered.com--xcom"]


def test_roots_and_check_say_not_backed_up(project, capsys: pytest.CaptureFixture[str]):
    library.main(["roots", "--no-size"])
    assert capsys.readouterr().out.count("NOT BACKED UP") == 2
    library.main(["check"])
    assert "NOT BACKED UP" in capsys.readouterr().out
