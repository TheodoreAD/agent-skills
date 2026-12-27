"""`trigger.py` without an agent: its gate, its reading of the stream, its scoring and its files.

Every other measure in `skill-fitness` ranks and never gates. The refusal of a shipped suite that
expects skills the machine lacks is the exception because the cost it prevents is the reader's money —
`trigger.py` is the only script in the skill that spends tokens, and a suite ships inside its skill as
a worked example, so a reader who installed two of an author's skills holds the author's suites for
every one of them. Decided 2026-09-03, built 2026-09-05.

The rest decides which description of a skill gets adopted, so a misread stream or a miscounted
result misleads that decision without any sign of it. No test here starts the real `claude`.
"""

# The module under test is a standalone CLI script, loaded by path because `skills/` holds no
# importable package — so every symbol it exposes is Any by construction.
# pyright: reportAny=false

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, final

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
TRIGGER_PY = REPO_ROOT / "skills" / "skill-fitness" / "scripts" / "trigger.py"


def _load():
    spec = importlib.util.spec_from_file_location("trigger_script", TRIGGER_PY)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


trigger = _load()


def install(root: Path, name: str) -> None:
    (root / name).mkdir(parents=True)
    (root / name / "SKILL.md").write_text(f"---\nname: {name}\ndescription: x\n---\n", encoding="utf-8")


def test_a_suite_expecting_an_absent_skill_is_named(tmp_path):
    install(tmp_path, "alpha")
    cases = [
        {"prompt": "a", "expect": "alpha"},
        {"prompt": "b", "expect": "beta"},
        {"prompt": "c", "expect": None},  # should-not-trigger needs nothing installed
    ]

    assert trigger.missing_expectations(cases, roots=[tmp_path]) == ["beta"]


def test_a_suite_whose_skills_are_all_installed_passes(tmp_path):
    install(tmp_path, "alpha")
    install(tmp_path, "beta")
    cases = [{"prompt": "a", "expect": "alpha"}, {"prompt": "b", "expect": "beta"}]

    assert trigger.missing_expectations(cases, roots=[tmp_path]) == []


def test_a_directory_without_a_skill_md_does_not_count_as_installed(tmp_path):
    (tmp_path / "beta").mkdir()
    cases = [{"prompt": "b", "expect": "beta"}]

    assert trigger.missing_expectations(cases, roots=[tmp_path]) == ["beta"]


def test_the_skill_a_candidate_proposes_need_not_be_installed(tmp_path):
    """Candidate and split modes register the proposal themselves, so the incumbent's absence is
    not a reason to refuse — the proposal is exactly what is being scored."""
    cases = [{"prompt": "a", "expect": "alpha"}]

    assert trigger.missing_expectations(cases, roots=[tmp_path], exempt={"alpha"}) == []


def test_a_missing_root_is_simply_empty(tmp_path):
    cases = [{"prompt": "a", "expect": "alpha"}]

    assert trigger.missing_expectations(cases, roots=[tmp_path / "nowhere"]) == ["alpha"]


# --- reading the stream -------------------------------------------------------------------------


def stream_line(kind: str, **fields: object) -> str:
    return json.dumps({"type": "stream_event", "event": {"type": kind, **fields}})


def tool_start(name: str) -> str:
    return stream_line("content_block_start", content_block={"type": "tool_use", "name": name})


def input_delta(fragment: str) -> str:
    return stream_line("content_block_delta", delta={"type": "input_json_delta", "partial_json": fragment})


TEXT_START = stream_line("content_block_start", content_block={"type": "text"})
TEXT_DELTA = stream_line("content_block_delta", delta={"type": "text_delta", "text": '"skill": "quoted"'})


def first_verdict(lines: list[str]) -> object:
    """The first thing `_StreamState` settles on, or "undecided" when it never does."""
    state = trigger._StreamState()
    for line in lines:
        verdict = state.feed(line)
        if not isinstance(verdict, trigger._Undecided):
            return verdict
    return "undecided"


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        pytest.param([tool_start("Skill"), input_delta('{"skill": "alpha"}')], "alpha", id="one-fragment"),
        pytest.param(
            [tool_start("Skill"), input_delta('{"ski'), input_delta('ll": "al'), input_delta('pha", "args": ""}')],
            "alpha",
            id="name-cut-across-fragments",
        ),
        pytest.param([tool_start("Skill"), input_delta('{"skill": "alp')], "undecided", id="name-not-closed-yet"),
        pytest.param([TEXT_START, TEXT_DELTA, tool_start("Skill"), input_delta('{"skill":"b"}')], "b", id="text-first"),
        pytest.param([tool_start("Read"), tool_start("Skill")], None, id="another-tool-first-means-no-skill"),
        pytest.param([input_delta('{"skill": "alpha"}')], "undecided", id="input-without-a-skill-call"),
        pytest.param([tool_start("Skill"), TEXT_DELTA], "undecided", id="text-is-not-tool-input"),
        pytest.param(
            ["", "   ", "not json", json.dumps({"type": "assistant", "event": {"type": "content_block_start"}})],
            "undecided",
            id="noise",
        ),
    ],
)
def test_the_stream_decides_on_the_first_tool_call(lines, expected):
    assert first_verdict(lines) == expected


FAKE_CLAUDE = """\
import json, os, sys, time

script = json.loads(open(sys.argv[1], encoding="utf-8").read())
seen = {"args": sys.argv[2:], "cwd": os.getcwd(), "claudecode": os.environ.get("CLAUDECODE")}
open(script["seen"], "w", encoding="utf-8").write(json.dumps(seen))
for line in script["lines"]:
    print(line, flush=True)
time.sleep(script["sleep"])
sys.exit(script["exit"])
"""


@final
class FakeClaude:
    """A real child process standing where `claude` would: only the program is swapped."""

    def __init__(self, root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.script = root / "script.json"
        self.seen = root / "seen.json"
        # Text or bytes, as the caller opens it.
        self.processes: list[subprocess.Popen[Any]] = []  # pyright: ignore[reportExplicitAny]  # pyrefly: ignore[explicit-any]
        program = root / "fake_claude.py"
        program.write_text(FAKE_CLAUDE, encoding="utf-8")
        real_popen = subprocess.Popen

        def popen(cmd, **kwargs):
            process = real_popen([sys.executable, str(program), str(self.script), *cmd[1:]], **kwargs)
            self.processes.append(process)
            return process

        monkeypatch.setattr(trigger.subprocess, "Popen", popen)

    def will_print(self, lines: list[str], *, sleep: float = 0, exit_code: int = 0) -> None:
        script = {"lines": lines, "sleep": sleep, "exit": exit_code, "seen": str(self.seen)}
        self.script.write_text(json.dumps(script), encoding="utf-8")


@pytest.fixture
def fake_claude(tmp_path, monkeypatch):
    return FakeClaude(tmp_path, monkeypatch)


def test_a_run_passes_the_request_on_and_is_killed_once_a_skill_is_named(fake_claude, tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    fake_claude.will_print([tool_start("Skill"), input_delta('{"skill": "alpha"}')], sleep=60)

    fired = trigger.run_query("name a task", tmp_path, timeout=30, model="some-model")

    assert fired == "alpha"
    assert fake_claude.processes[0].poll() is not None
    seen = json.loads(fake_claude.seen.read_text(encoding="utf-8"))
    assert seen["args"][:2] == ["-p", "name a task"]
    assert seen["args"][-2:] == ["--model", "some-model"]
    assert Path(seen["cwd"]).resolve() == tmp_path.resolve()
    assert seen["claudecode"] is None


def test_a_run_that_ends_without_a_tool_call_fired_nothing(fake_claude, tmp_path):
    fake_claude.will_print([TEXT_START, TEXT_DELTA])

    assert trigger.run_query("capital of France?", tmp_path, timeout=30, model=None) is None


def test_a_claude_that_fails_is_not_scored_as_no_skill_fired(fake_claude, tmp_path):
    """Counted as "nothing fired", a signed-out `claude` passes every should-not-trigger case."""
    fake_claude.will_print([], exit_code=1)

    with pytest.raises(SystemExit, match="exited with 1"):
        trigger.run_query("capital of France?", tmp_path, timeout=30, model=None)


def test_a_silent_run_is_cut_off_at_its_timeout(fake_claude, tmp_path):
    fake_claude.will_print([], sleep=60)

    assert trigger.run_query("hang", tmp_path, timeout=1, model=None) is None
    assert fake_claude.processes[0].poll() is not None


# --- scoring ------------------------------------------------------------------------------------

TWINS = frozenset({"alpha", "alpha-candidate-1"})


@pytest.mark.parametrize(
    ("expect", "fired", "equivalent", "rate", "passed"),
    [
        pytest.param("alpha", ["alpha", "alpha", "beta"], frozenset(), 2 / 3, True, id="two-of-three"),
        pytest.param("alpha", ["alpha", None], frozenset(), 0.5, False, id="half-is-not-a-pass"),
        pytest.param(None, [None, None, "alpha"], frozenset(), 2 / 3, True, id="should-not-trigger"),
        pytest.param("alpha", [], frozenset(), 0.0, False, id="no-runs"),
        pytest.param("alpha-candidate-1", ["alpha", "alpha-candidate-1"], TWINS, 1.0, True, id="either-twin"),
        pytest.param("beta", ["alpha", "beta"], TWINS, 0.5, False, id="twins-do-not-stand-in-for-others"),
        pytest.param(None, ["alpha"], TWINS, 0.0, False, id="twins-still-must-not-trigger"),
    ],
)
def test_a_case_passes_when_most_runs_did_what_it_expects(expect, fired, equivalent, rate, passed):
    result = trigger.Result(prompt="p", expect=expect, fired=fired, equivalent=equivalent)

    assert result.rate == pytest.approx(rate)
    assert result.passed is passed


def row(skill: str, tp: int, fp: int, fn: int, precision: float, recall: float) -> dict[str, object]:
    return {"skill": skill, "tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall}


def test_the_table_counts_hits_misses_and_wrong_winners_per_skill():
    results = [
        trigger.Result(prompt="meant for alpha", expect="alpha", fired=["alpha", "beta", None]),
        trigger.Result(prompt="meant for nothing", expect=None, fired=["beta", None]),
    ]

    assert trigger.summarise(results)["per_skill"] == [
        row("alpha", tp=1, fp=0, fn=2, precision=1.0, recall=0.33),
        row("beta", tp=0, fp=2, fn=0, precision=0.0, recall=1.0),
    ]


@pytest.mark.parametrize(
    ("collapse", "rows"),
    [
        pytest.param(
            None,
            [
                row("alpha", tp=0, fp=1, fn=0, precision=0.0, recall=1.0),
                row("alpha-candidate-1", tp=1, fp=0, fn=2, precision=1.0, recall=0.33),
                row("beta", tp=0, fp=1, fn=0, precision=0.0, recall=1.0),
            ],
            id="apart",
        ),
        pytest.param(
            {"alpha-candidate-1": "alpha"},
            [
                row("alpha", tp=2, fp=0, fn=1, precision=1.0, recall=0.67),
                row("beta", tp=0, fp=1, fn=0, precision=0.0, recall=1.0),
            ],
            id="folded",
        ),
    ],
)
def test_a_candidate_is_counted_as_the_skill_it_proposes_only_when_collapsed(collapse, rows):
    results = [trigger.Result(prompt="p", expect="alpha-candidate-1", fired=["alpha", "alpha-candidate-1", "beta"])]

    assert trigger.summarise(results, collapse)["per_skill"] == rows


# --- case and proposal files --------------------------------------------------------------------

CASES = [{"prompt": "a", "expect": "alpha"}, {"prompt": "b", "expect": None}]


@pytest.mark.parametrize("data", [{"about": "x", "cases": CASES}, CASES], ids=["object", "bare-list"])
def test_cases_load_from_either_shape(tmp_path, data):
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(data), encoding="utf-8")

    assert trigger.load_cases(path) == CASES


@pytest.mark.parametrize(
    ("text", "error"),
    [
        pytest.param('{"cases": [', json.JSONDecodeError, id="cut-off"),
        pytest.param('{"case": []}', KeyError, id="no-cases-key"),
        pytest.param('{"cases": []}', SystemExit, id="empty"),
        pytest.param('{"cases": {"prompt": "a"}}', SystemExit, id="not-a-list"),
        pytest.param('[{"prompt": "a", "expects": "alpha"}]', SystemExit, id="misspelled-expect"),
        pytest.param('["a"]', SystemExit, id="case-not-an-object"),
    ],
)
def test_a_broken_case_file_stops_before_anything_runs(tmp_path, text, error):
    path = tmp_path / "cases.json"
    path.write_text(text, encoding="utf-8")

    with pytest.raises(error):
        trigger.load_cases(path)


def command_file(root: Path, registered: str) -> tuple[dict[str, str], str]:
    """A registered command file as its frontmatter and its body."""
    text = (root / ".claude" / "commands" / f"{registered}.md").read_text(encoding="utf-8")
    _, frontmatter, body = text.split("---\n", 2)
    return yaml.safe_load(frontmatter), body


def test_a_candidate_is_listed_with_its_whole_description(tmp_path):
    # Colons, quotes, `#` and a blank line would each break or cut an unquoted YAML value.
    description = 'Use when: "naming" a task # not a comment\n\nSecond paragraph.'

    registered = trigger.write_candidate(tmp_path, "alpha", description)

    frontmatter, body = command_file(tmp_path, registered)
    assert registered.startswith("alpha-candidate-")
    assert frontmatter == {"description": description + "\n"}
    assert description in body


def test_every_skill_of_a_split_is_registered_under_its_own_name(tmp_path):
    proposal = {"skills": [{"name": "alpha", "description": "first"}, {"name": "beta", "description": "second"}]}

    mapping = trigger.write_proposal(tmp_path, proposal)

    assert {name: command_file(tmp_path, registered)[0] for name, registered in mapping.items()} == {
        "alpha": {"description": "first\n"},
        "beta": {"description": "second\n"},
    }
