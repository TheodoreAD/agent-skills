"""`research-library/scripts/dossier.py`: parsers, registry, dossier files and a gather against a fake library.

The parsers and their fixtures were first written and tested in the user's own game-research
project, which kept them as `tasks/_games_parse.py`, `_games_critics.py` and `_games_harvest.py`;
they moved here so a project keeps its subject list and not the code. Small stored text only:
nothing here reaches the network or the real research library.
"""

# pyright: reportAny=false

import importlib.util
import json
import random
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = REPO_ROOT / "skills" / "research-library" / "scripts"


def _load():
    spec = importlib.util.spec_from_file_location("dossier_script", SCRIPTS / "dossier.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


dossier = _load()
TOPIC = dossier.Topic()

PAGE = """About Reviews

580 people found this review helpful
14 people found this review funny
6

Recommended

74.1 hrs on record

Posted: 27 November, 2017

Bottom line up front: the walls go see-through when a soldier stands behind them.

The longer story: I liked the music.

SHOGUN_YAMATO

6

183 people found this review helpful
0

Not Recommended

1,116.4 hrs on record

Posted: 4 January, 2014

Early Access Review

The camera cannot rotate, and that hides units behind tall buildings every time.

Pain

0

See More Content

Loading
"""


def test_parse_reviews_reads_each_block():
    first, second = dossier.parse_reviews(PAGE)
    assert (first.helpful, first.recommended, first.hours) == (580, True, 74.1)
    assert first.posted == "27 November, 2017"
    assert "SHOGUN_YAMATO" not in first.text
    assert first.text.endswith("I liked the music.")
    assert (second.helpful, second.recommended, second.hours) == (183, False, 1116.4)
    assert second.early_access
    assert "Pain" not in second.text
    assert "Loading" not in second.text


def test_parse_reviews_on_no_reviews():
    assert dossier.parse_reviews("nothing here") == []


def test_passages_find_topic_words_and_clip():
    found = dossier.passages("Nothing here at all, really. The camera cannot rotate at all.", "src", TOPIC)
    assert [p.quote for p in found] == ["The camera cannot rotate at all."]
    assert len(dossier.clip("word " * 200)) <= 244


def test_a_registry_can_replace_the_keywords():
    topic = dossier.Topic(keywords=("economy",), strong=r"inflation")
    assert dossier.passages("Prices follow the economy closely in this one.", "s", topic)
    assert not dossier.passages("The camera cannot rotate at all, sadly.", "s", topic)


def test_review_passages_rank_strong_words_then_helpfulness():
    best = dossier.review_passages(dossier.parse_reviews(PAGE), TOPIC)
    assert best[0].weight == 580
    assert all(p.source.startswith("Steam review, ") for p in best)
    assert any("camera" in p.quote for p in best)


def test_licence_seen_is_never_guessed():
    assert dossier.licence_seen("Text is available under CC BY-SA 3.0 unless noted.") != ""
    assert dossier.licence_seen("All rights reserved.") == ""


def test_parse_steam_app():
    body = {
        "1": {
            "success": True,
            "data": {
                "name": "Game",
                "release_date": {"date": "1 Jan, 2000"},
                "genres": [{"description": "Strategy"}],
                "developers": ["Dev"],
                "short_description": "A game.",
                "screenshots": [{}, {}],
            },
        }
    }
    facts = dossier.parse_steam_app(json.dumps(body), 1)
    assert facts is not None
    assert (facts.name, facts.genres, facts.screenshots) == ("Game", ("Strategy",), 2)
    assert dossier.parse_steam_app(json.dumps({"1": {"success": False}}), 1) is None
    assert dossier.parse_steam_app("not json", 1) is None


@pytest.mark.parametrize(("wanted", "expected"), [("Fallout 2", 2), ("fallout", 1), ("Brigador", 4), ("Quake", None)])
def test_best_search_hit_takes_exact_then_prefix(wanted, expected):
    items = {
        "items": [
            {"id": 1, "name": "Fallout 2: A Post Nuclear Role Playing Game"},
            {"id": 2, "name": "Fallout 2"},
            {"id": 4, "name": "Brigador: Up-Armored Edition"},
        ]
    }
    hit = dossier.best_search_hit(json.dumps(items), wanted)
    assert (hit[0] if hit else None) == expected


def test_blocks_and_front_matter_round_trip():
    body = dossier.replace_block("# T\n\nhand text\n", "dossier", "reviews", "first")
    body = dossier.replace_block(body, "dossier", "reviews", "second")
    assert body.count("dossier:reviews:begin") == 1
    assert "second" in body
    assert "first" not in body
    assert body.startswith("# T\n\nhand text\n")
    front, rest = dossier.split_front(dossier.join_front({"title": "T", "year": 1999}, body))
    assert front == {"title": "T", "year": 1999}
    assert rest == body


def test_table_row_marks_unknown_fields():
    row = dossier.table_row({"title": "G", "year": 1994, "projection": "isometric"}, "g.md", ("projection", "floors"))
    assert row == "| [G](g.md) | 1994 | isometric | ? |"


# -- critics ----------------------------------------------------------------------------------

CRITIC_PAGE = (
    "The cutaway \u201cfloor view\u201d is clumsy,\nbut the soldiers \u2014 so small \u2014 read well. Score: 8/10"
)
TOPICS = ("camera", "art", "ui", "praise")


def critic(**kw):
    return dossier.Critic(**{"url": "https://example.test/a", "outlet": "Example", **kw})


def test_a_quote_found_in_the_page_passes_despite_typography():
    row = critic(quotes=(dossier.Quote('The cutaway "floor view" is clumsy', "camera"),))
    assert dossier.quote_problems(row, CRITIC_PAGE, TOPICS) == []


def test_a_quote_not_in_the_page_is_reported():
    row = critic(quotes=(dossier.Quote("walls fade beautifully", "art"),))
    assert dossier.quote_problems(row, CRITIC_PAGE, TOPICS) == ["not in the saved page: 'walls fade beautifully'"]


def test_a_long_quote_and_an_unknown_topic_are_reported():
    row = critic(quotes=(dossier.Quote(" ".join(["word"] * 25), "nonsense"),))
    problems = dossier.quote_problems(row, None, TOPICS)
    assert any("over 24 words" in p for p in problems)
    assert any("unknown topic" in p for p in problems)


@pytest.mark.parametrize(
    ("text", "expected"), [("Score: 8/10 overall", "8/10"), ("we give it 85 %", "85%"), ("no score here", "")]
)
def test_score_in(text, expected):
    assert dossier.score_in(text) == expected


def test_mean_score_ignores_missing_and_mixes_scales():
    assert dossier.mean_score((critic(score="9/10"), critic(score="80%"), critic(score=""))) == "85%"
    assert dossier.mean_score((critic(),)) == ""


def test_critics_block_marks_held_pages_read_and_the_rest_searched():
    rows = (critic(summary="Good tactics.", praised=("tension",)), critic(url="https://x.test/b"))
    text = dossier.critics_block(rows, {"https://example.test/a": True})
    assert "(read)" in text
    assert "(searched)" in text
    assert "Praised: tension" in text


def test_critics_cell_counts_and_names_the_commonest_themes():
    rows = (critic(score="8/10", praised=("atmosphere",), criticised=("camera",)), critic(praised=("atmosphere",)))
    assert dossier.critics_cell(rows) == "2 read, mean 80%; atmosphere, camera"
    assert dossier.critics_cell(()) == "?"


def test_load_critics_reads_a_registry_and_names_a_typo(tmp_path):
    path = tmp_path / "critics.yaml"
    path.write_text(
        "a:\n  - url: https://a.test/x\n    outlet: A\n    quotes:\n      - {text: short one, topic: ui}\n",
        encoding="utf-8",
    )
    assert dossier.load_critics(path)["a"][0].quotes[0].topic == "ui"
    assert dossier.load_critics(tmp_path / "none.yaml") == {}
    path.write_text("a:\n  - {url: u, outlet: A, outlett: B}\n", encoding="utf-8")
    with pytest.raises(dossier.DossierError, match="outlett"):
        dossier.load_critics(path)


# -- picking pictures -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "alt", "skipped"),
    [
        ("site-logo.png", "", True),
        ("shot-01.jpg", "the map view", False),
        ("a.png", "Author avatar", True),
        ("ad-x.png", "", False),
    ],
)
def test_skip_by_name(name, alt, skipped):
    assert dossier.skip_by_name(name, alt) is skipped


def test_choose_pictures_drops_small_furniture_and_copies(tmp_path):
    PIL = pytest.importorskip("PIL.Image")
    images = tmp_path / "images"
    images.mkdir()
    (images / "MANIFEST.tsv").write_text("file\turl\talt\nshot.png\tu\tthe view\nlogo.png\tu\t\n", encoding="utf-8")

    def make(name, size, seed):
        data = random.Random(seed).randbytes(size[0] * size[1] * 3)
        PIL.frombytes("RGB", size, data).save(images / name)

    make("shot.png", (800, 600), 3)
    make("logo.png", (800, 600), 5)
    make("tiny.png", (50, 50), 7)
    held = tmp_path / "held.png"
    held.write_bytes((images / "shot.png").read_bytes())
    assert dossier.choose_pictures(images, []) == [(images / "shot.png", "the view")]
    assert dossier.choose_pictures(images, [held]) == []


# -- the registry -------------------------------------------------------------------------------

REGISTRY = """\
topic:
  marker: games
  prefix: games
  table_fields: [projection, floors]
  sections: [What it is, What we learn]
subjects:
  - slug: xcom
    name: XCOM
    year: 1994
    core: true
    steam: null
    wikis: [https://wiki.example.org/wiki/Xcom]
    fields: {projection: isometric}
  - slug: other
    name: Other
    year: 2000
    steam: 42
"""


def test_a_registry_loads_with_its_topic(tmp_path):
    path = tmp_path / "subjects.yaml"
    path.write_text(REGISTRY, encoding="utf-8")
    registry = dossier.load_registry(path)
    assert [s.slug for s in registry.subjects] == ["xcom", "other"]
    assert registry.subjects[0].hand == {"projection": "isometric"}
    assert registry.topic.marker == "games"
    assert registry.topic.table_fields == ("projection", "floors")
    assert registry.find("other").steam == 42
    with pytest.raises(dossier.DossierError, match="no subject 'nope'"):
        registry.find("nope")


def test_a_plain_list_is_a_registry_and_a_typo_is_named(tmp_path):
    path = tmp_path / "subjects.yaml"
    path.write_text("- {slug: a, name: A, year: 1}\n", encoding="utf-8")
    assert dossier.load_registry(path).topic.marker == "dossier"
    path.write_text("- {slug: a, name: A, year: 1, wikipedai: X}\n", encoding="utf-8")
    with pytest.raises(dossier.DossierError, match="wikipedai"):
        dossier.load_registry(path)


def test_set_steam_id_changes_only_that_subjects_line(tmp_path):
    path = tmp_path / "subjects.yaml"
    path.write_text(REGISTRY, encoding="utf-8")
    dossier.set_steam_id(path, "xcom", 7)
    text = path.read_text(encoding="utf-8")
    assert "    steam: 7\n" in text
    assert "steam: 42" in text
    assert text.count("steam: null") == 0


# -- a gather against a fake library ----------------------------------------------------------------


class FakeLibrary:
    """The library's calls, answered from a dict and the disk, recording what was asked."""

    def __init__(self, root: Path):
        self.root: Path = root
        self.asked: list[tuple[object, ...]] = []

    def entry(self, bucket, name):
        return self.root / bucket / name

    def api(self, kind, query, name):
        self.asked.append(("api", kind, query, name))
        target = self.entry("pages", name)
        target.mkdir(parents=True, exist_ok=True)
        if kind == "steam":
            data = {
                query: {
                    "success": True,
                    "data": {"name": "Other", "genres": [], "developers": ["Dev"], "screenshots": [{}]},
                }
            }
        else:
            data = {"items": [{"id": 99, "name": "XCOM"}]}
        (target / "response.json").write_text(json.dumps(data), encoding="utf-8")
        return target

    def page(self, url, name=None):
        self.asked.append(("page", url, name))
        target = self.entry("pages", name or "wikipedia-entry")
        target.mkdir(parents=True, exist_ok=True)
        (target / "page.txt").write_text(PAGE, encoding="utf-8")
        return target

    def pages(self, urls, *, images=False):
        self.asked.append(("pages", tuple(urls)))
        for _ in urls:
            entry = self.entry("pages", "wiki.example.org--Xcom")
            entry.mkdir(parents=True, exist_ok=True)
            (entry / "page.txt").write_text(
                "The isometric camera shows every floor of the base well.", encoding="utf-8"
            )
        return [dossier.PageResult(u, "saved", "wiki.example.org--Xcom", "") for u in urls]

    def screenshots(self, app, slug, count):
        self.asked.append(("screenshots", app, slug, count))
        return 3

    def shelf_count(self, slug):
        return 3

    def held_pages(self):
        return {}

    def reindex(self):
        self.asked.append(("index",))


def test_gather_writes_a_dossier_and_a_rerun_keeps_what_a_person_wrote(tmp_path):
    path = tmp_path / "subjects.yaml"
    path.write_text(REGISTRY, encoding="utf-8")
    registry = dossier.load_registry(path)
    lib = FakeLibrary(tmp_path / "lib")
    subject = registry.find("other")
    found = dossier.gather(lib, registry, subject, review_pages=2, shots=5)
    assert found.shots == 3
    assert len(found.reviews) == 4  # two review pages of the same fixture
    assert found.review_pages == ["games--steam-reviews-42-p1", "games--steam-reviews-42-p2"]
    assert ("screenshots", 42, "other", 5) in lib.asked
    out = tmp_path / "out"
    written = dossier.write_dossier(lib, registry, found, out)
    front, body = dossier.split_front(written.read_text(encoding="utf-8"))
    assert (front["title"], front["steam_id"], front["reviews_read"], front["screenshots"]) == ("Other", 42, 4, 3)
    assert "<!-- games:reviews:begin -->" in body
    assert "## What it is" in body
    written.write_text(
        written.read_text(encoding="utf-8").replace("(not written yet)", "Written by hand.", 1), encoding="utf-8"
    )
    dossier.write_dossier(lib, registry, found, out)
    assert "Written by hand." in written.read_text(encoding="utf-8")


def test_hand_set_fields_survive_in_the_front_matter(tmp_path):
    path = tmp_path / "subjects.yaml"
    path.write_text(REGISTRY, encoding="utf-8")
    registry = dossier.load_registry(path)
    lib = FakeLibrary(tmp_path / "lib")
    subject = registry.find("xcom")
    found = dossier.gather(lib, registry, subject, review_pages=0, shots=0)
    assert found.failures == []
    assert [kind for _, _, kind in found.pages] == ["wiki"]
    written = dossier.write_dossier(lib, registry, found, tmp_path / "out")
    front, _ = dossier.split_front(written.read_text(encoding="utf-8"))
    assert front["projection"] == "isometric"
    assert front["floors"] is None


def test_the_command_line_resolves_gathers_and_digests(tmp_path, capsys):
    path = tmp_path / "subjects.yaml"
    path.write_text(REGISTRY, encoding="utf-8")
    lib = FakeLibrary(tmp_path / "lib")
    assert dossier.main(["resolve", "--registry", str(path)], lib) == 0
    assert "xcom: 99 = 'XCOM'" in capsys.readouterr().out
    assert "steam: 99" in path.read_text(encoding="utf-8")
    assert (
        dossier.main(["gather", "--registry", str(path), "--slug", "other", "--out", str(tmp_path / "out")], lib) == 0
    )
    assert dossier.main(["digest", "--registry", str(path), "--out", str(tmp_path / "out")], lib) == 0
    readme = (tmp_path / "out" / "README.md").read_text(encoding="utf-8")
    assert "<!-- games:table:begin -->" in readme
    assert "| Subject | Year | Projection | Floors | Critics |" in readme
    assert "[Other](other.md)" in readme
    assert dossier.main(["gather", "--registry", str(path), "--slug", "nope"], lib) == 1


def test_critics_save_holds_pages_and_rewrites_the_block(tmp_path, capsys):
    path = tmp_path / "subjects.yaml"
    path.write_text(REGISTRY, encoding="utf-8")
    (tmp_path / "critics.yaml").write_text(
        "other:\n  - url: https://example.test/a\n    outlet: Example\n    score: 8/10\n    praised: [tension]\n",
        encoding="utf-8",
    )
    lib = FakeLibrary(tmp_path / "lib")
    out = tmp_path / "out"
    assert dossier.main(["gather", "--registry", str(path), "--slug", "other", "--out", str(out)], lib) == 0
    assert dossier.main(["critics", "--registry", str(path), "--slug", "other", "--out", str(out), "--save"], lib) == 0
    assert "other" in capsys.readouterr().out
    front, body = dossier.split_front((out / "other.md").read_text(encoding="utf-8"))
    assert front["critics"] == 1
    assert front["critics_mean"] == "80%"
    assert "<!-- games:critics:begin -->" in body
