"""Tests for `scripts/skill_ratings.py`. Every one is offline: the fetch is handed in."""

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "skill_ratings.py"


def _load():
    spec = importlib.util.spec_from_file_location("skill_ratings_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


ratings = _load()


def scan(risk: str = "safe", alerts: int = 0) -> dict[str, object]:
    return {"risk": risk, "alerts": alerts, "analyzedAt": "2026-12-28T08:39:05Z"}


def fetcher(summary: object, details: object = None):
    return lambda url: summary if url.startswith(ratings.SUMMARY_URL) else details


def run(summary: object, details: object = None, skills: tuple[str, ...] = ("bread", "soup")):
    return ratings.report("acme/recipes", list(skills), fetcher(summary, details))


def test_none_critical() -> None:
    code, lines = run({"bread": {"ath": scan()}, "soup": {"snyk": scan("low")}})

    assert code == 0
    assert lines == ["acme/recipes: 0 of 2 rated skills are critical"]


def test_a_critical_summary_names_the_skill_and_the_scanner() -> None:
    code, lines = run({"bread": {"socket": scan("critical", 1)}, "soup": {"ath": scan()}}, {"audits": []})

    assert code == 1
    assert lines[1] == ("  bread  (Socket 2026-12-28)  https://skills.sh/acme/recipes/bread")


def test_the_detail_can_rate_critical_what_the_summary_rates_high() -> None:
    details = {"audits": [{"slug": "agent-trust-hub", "riskLevel": "CRITICAL"}]}

    code, lines = run({"bread": {"ath": scan("high")}}, details, skills=("bread",))

    assert code == 1
    assert "bread  (Gen 2026-12-28)" in lines[1]


def test_a_skill_without_a_rating_is_said() -> None:
    code, lines = run({"bread": {"ath": scan()}})

    assert code == 0
    assert "not rated: soup" in lines


@pytest.mark.parametrize("answer", [None, {}, []], ids=["unreachable", "empty", "not-a-mapping"])
def test_no_answer_is_unknown_and_not_clean(answer: object) -> None:
    code, _ = run(answer)

    assert code == 3


def test_a_flagged_skill_whose_detail_is_unread_is_not_clean() -> None:
    code, lines = run({"bread": {"snyk": scan("medium")}}, None, skills=("bread",))

    assert code == 3
    assert "details not read: bread" in lines


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/acme/recipes.git",
        "git@github.com:acme/recipes.git",
        "https://github.com/acme/recipes\n",
    ],
)
def test_the_repository_is_read_from_the_remote(url: str) -> None:
    assert ratings.repo_from_url(url) == "acme/recipes"


def test_another_host_is_not_guessed() -> None:
    assert ratings.repo_from_url("https://example.com/acme/recipes.git") is None
