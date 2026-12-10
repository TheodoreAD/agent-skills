"""Progressive disclosure, held to one standard in every skill that routes to references by moment.

SKILL.md is loaded into every model call of a session once the skill fires, and re-injected after
every compaction; a reference is read only when its moment arrives. Measured 2026-12-09 in a
behaviour A/B on plan-conveyor: the whole procedure in SKILL.md (~44.6k tokens) and a ~3k-token core
routing to references passed the same scenarios, the core at 43% less cost
(plans/2026-12-09-plan-conveyor-progressive-disclosure-and-behaviour-evals.md). research-library was
split the same way on 2026-12-10. These checks keep that shape from eroding one harmless-looking
paragraph at a time, and keep the router honest: a link, a guide name or an example that does not
exist is an instruction no agent can follow. What is particular to one skill stays in its own file.
"""

# The modules under test are standalone CLI scripts, loaded by path because `skills/` holds no
# importable package — so every symbol they expose is Any by construction.
# pyright: reportAny=false

import argparse
import importlib.util
import re
import shlex
import sys
from collections import Counter
from pathlib import Path
from types import ModuleType

import pytest

SKILLS_DIR = Path(__file__).resolve().parents[2] / "skills"
# skill -> (its CLI, references the TOC rule exempts because they are read whole, as an argument)
ROUTED: dict[str, tuple[str, frozenset[str]]] = {
    "plan-conveyor": ("plans.py", frozenset({"design-rationale.md", "prior-art-task-trackers.md"})),
    "research-library": ("library.py", frozenset({"rationale.md"})),
}

# The Agent Skills spec: a body "under 500 lines" and "< 5000 tokens recommended". This prose runs at
# ~3.04 characters per token (measured over 215 transcripts), so 15,000 characters is that token
# budget with no margin to spare.
MAX_LINES = 500
MAX_CHARS = 15_000
# Anthropic's authoring guide: a reference over 100 lines opens with a table of contents, because an
# agent previewing a long file reads its head and decides from that.
TOC_OVER_LINES = 100


def _load(skill: str) -> ModuleType:
    script = SKILLS_DIR / skill / "scripts" / ROUTED[skill][0]
    spec = importlib.util.spec_from_file_location(f"{skill.replace('-', '_')}_disclosure_under_test", script)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


MODULES = {skill: _load(skill) for skill in ROUTED}
SKILL_IDS = list(ROUTED)


def _body(skill: str) -> str:
    text = (SKILLS_DIR / skill / "SKILL.md").read_text(encoding="utf-8")
    return text.split("\n---\n", 1)[1]


def _subcommands(skill: str) -> set[str]:
    parser = MODULES[skill].build_parser()
    actions = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
    return set(actions[0].choices)


@pytest.mark.parametrize("skill", SKILL_IDS)
def test_skill_md_stays_within_the_spec_budget(skill: str):
    body = _body(skill)
    assert body.count("\n") <= MAX_LINES, f"{skill} SKILL.md body is {body.count(chr(10))} lines; move a moment out"
    assert len(body) <= MAX_CHARS, f"{skill} SKILL.md body is {len(body)} chars (~{len(body) // 3} tokens)"


@pytest.mark.parametrize("skill", SKILL_IDS)
def test_skill_md_repeats_no_sentence_verbatim(skill: str):
    """A guard against copy-paste only, and it should not be read as more.

    plan-conveyor's old SKILL.md said "only set-status writes the status" three times and "plans/
    empties out" four (measured 2026-12-09), every time paraphrased. Run against that file, this
    check finds nothing, so a reworded repeat still needs a reviewer's eye. What it does stop is a
    paragraph pasted into a second section, the cheapest way for a file loaded on every call to grow.
    """
    sentences = [s.strip(" *`-|\n") for s in re.split(r"(?<=[.!?])\s+|\n\s*\n", _body(skill))]
    seen = Counter(s.lower() for s in sentences if len(s) >= 40)
    repeated = [s for s, n in seen.items() if n > 1]
    assert not repeated, f"stated more than once in {skill} SKILL.md: {repeated}"


@pytest.mark.parametrize("skill", SKILL_IDS)
def test_every_link_in_skill_md_resolves_one_level_deep(skill: str):
    links = re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", _body(skill))
    assert links
    for link in links:
        assert (SKILLS_DIR / skill / link).is_file(), f"{skill} SKILL.md links to {link}, which does not exist"
        assert link.count("/") <= 1, f"{link} is nested; the spec keeps references one level deep"


@pytest.mark.parametrize("skill", SKILL_IDS)
def test_every_reference_is_reachable_from_skill_md(skill: str):
    body = _body(skill)
    for reference in (SKILLS_DIR / skill / "references").glob("*.md"):
        assert f"references/{reference.name}" in body, f"{skill}: {reference.name} is not linked from SKILL.md"


@pytest.mark.parametrize("skill", SKILL_IDS)
def test_every_guide_names_a_reference_that_exists(skill: str):
    module = MODULES[skill]
    for moment, (stem, _) in module.GUIDES.items():
        assert (SKILLS_DIR / skill / "references" / f"{stem}.md").is_file(), f"guide {moment} names a missing file"
    for alias, moment in module.GUIDE_ALIASES.items():
        assert moment in module.GUIDES, f"alias {alias} points at unknown guide {moment}"


@pytest.mark.parametrize("skill", SKILL_IDS)
def test_every_guide_skill_md_names_exists(skill: str):
    module = MODULES[skill]
    named = set(re.findall(r"`guide ([a-z-]+)`", _body(skill)))
    assert named
    assert named <= set(module.GUIDES) | set(module.GUIDE_ALIASES)


@pytest.mark.parametrize("skill", SKILL_IDS)
def test_every_subcommand_names_the_guide_holding_its_procedure(skill: str):
    """`<command> --help` is where an agent looks first, so its foot says where the rules are."""
    module = MODULES[skill]
    unguided = _subcommands(skill) - set(module.COMMAND_GUIDES) - {"guide"}
    assert not unguided, f"{skill}: no guide named for: {sorted(unguided)}"
    assert set(module.COMMAND_GUIDES.values()) <= set(module.GUIDES)


@pytest.mark.parametrize(
    ("skill", "example"),
    [(skill, e) for skill in SKILL_IDS for examples in MODULES[skill].COMMAND_EXAMPLES.values() for e in examples],
)
def test_every_help_example_parses(skill: str, example: str):
    """An example that does not parse teaches the wrong spelling to every agent that copies it."""
    argv = shlex.split(example.split("  #", 1)[0])
    MODULES[skill].build_parser().parse_args(argv)


@pytest.mark.parametrize(
    "reference",
    sorted(p for skill in SKILL_IDS for p in (SKILLS_DIR / skill / "references").glob("*.md")),
    ids=lambda p: f"{p.parent.parent.name}/{p.name}",
)
def test_a_long_reference_opens_with_contents(reference: Path):
    text = reference.read_text(encoding="utf-8")
    if text.count("\n") <= TOC_OVER_LINES or reference.name in ROUTED[reference.parent.parent.name][1]:
        return
    if len(re.findall(r"^## ", text, flags=re.MULTILINE)) < 3:  # one argument end to end: nothing to list
        return
    head = "\n".join(text.splitlines()[:16])
    assert "## Contents" in head, f"{reference.name} is over {TOC_OVER_LINES} lines and has no table of contents"


@pytest.mark.parametrize("skill", SKILL_IDS)
def test_bare_guide_lists_every_moment(skill: str, capsys: pytest.CaptureFixture[str]):
    assert MODULES[skill].main(["guide"]) == 0
    out = capsys.readouterr().out
    assert all(moment in out for moment in MODULES[skill].GUIDES)


@pytest.mark.parametrize("skill", SKILL_IDS)
def test_an_unknown_guide_names_the_real_ones(skill: str, capsys: pytest.CaptureFixture[str]):
    assert MODULES[skill].main(["guide", "nope"]) == 1
    assert next(iter(MODULES[skill].GUIDES)) in capsys.readouterr().err
