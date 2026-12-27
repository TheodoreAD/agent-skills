"""What Crowley's page works out without a page (`desk_logic.js`), asked of Node one call at a time."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

LOGIC = Path(__file__).parents[2] / "skills/plan-conveyor/scripts/desk_logic.js"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="needs node")

STATUS = {"questions": {"1": "a", "2": "b", "3": "c"}, "given": {"2": {"kind": "option"}}, "later": ["3"]}
QUESTIONS = [{"id": "1", "set": "x"}, {"id": "2", "set": "y"}, {"id": "3", "set": "x"}, {"id": "4", "set": "x"}]


def ask(expression: str) -> object:
    code = f"const l = require({json.dumps(str(LOGIC))}); console.log(JSON.stringify({expression}) ?? 'null')"
    done = subprocess.run(
        [str(NODE), "-e", code], capture_output=True, text=True, encoding="utf-8", check=True, timeout=30
    )
    return json.loads(done.stdout)


@needs_node
@pytest.mark.parametrize(
    ("number", "answers", "status", "answered"),
    [
        pytest.param("1", {}, STATUS, False, id="open"),
        pytest.param("1", {"1": {"kind": "option"}}, STATUS, True, id="answered here, not sent"),
        pytest.param("2", {}, STATUS, True, id="sent, not read"),
        pytest.param("3", {}, STATUS, True, id="put off"),
        pytest.param("9", {}, STATUS, True, id="taken by a session"),
        pytest.param("1", {}, None, False, id="the listener has not spoken yet"),
    ],
)
def test_whether_a_question_still_needs_the_person(number: str, answers: object, status: object, answered: bool):
    assert ask(f"l.isAnswered({json.dumps(number)}, {json.dumps(answers)}, {json.dumps(status)})") is answered


@needs_node
@pytest.mark.parametrize(
    ("start", "done", "following"),
    [
        pytest.param("1", [], "3", id="the next of the same subject"),
        pytest.param("4", [], "1", id="round to the start"),
        pytest.param("1", ["3"], "4", id="past an answered one"),
        pytest.param("1", ["3", "4"], None, id="none left, though another subject has one"),
    ],
)
def test_which_question_comes_next(start: str, done: list[str], following: str | None):
    found = ask(f"l.nextIn({json.dumps(QUESTIONS)}, {json.dumps(start)}, (id) => {json.dumps(done)}.includes(id))")
    assert found == following


@needs_node
def test_a_line_is_never_said_twice_in_a_row():
    assert ask('[0, 0.5, 0.99].map((chance) => l.lineOf(["a", "b"], "a", chance))') == ["b", "b", "b"]


def test_the_logic_touches_no_page():
    code = re.sub(r"//.*", "", LOGIC.read_text(encoding="utf-8"))
    assert not re.search(r"\b(document|window|fetch|location|localStorage|Date|setTimeout)\b", code)
