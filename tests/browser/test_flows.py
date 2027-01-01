"""What a person does on the page, each with the most presses it may take. A change that adds one fails here."""

from __future__ import annotations

import json
import time
import wave
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import pytest
from PIL import Image

from .at_the_page import EACH, SUBJECTS, Bakery, Person


def one_answer(person: Person, bakery: Bakery) -> None:
    """The first question is open by itself."""
    person.answers("1")
    person.until(lambda: "1" in bakery.sent)
    assert bakery.sent["1"]["option"] == "A"


def ten_in_a_row(person: Person, bakery: Bakery) -> None:
    total = EACH * len(SUBJECTS)
    for _ in range(total):
        person.answers("2")
    person.until(lambda: len(bakery.sent) == total)
    assert {answer["option"] for answer in bakery.sent.values()} == {"B"}
    person.until(lambda: person.page.is_visible("#empty"))


def own_words(person: Person, bakery: Bakery) -> None:
    person.click(".own textarea")
    person.types("Neither, we stay at home.")
    person.click(".own button")
    person.until(lambda: "1" in bakery.sent)
    assert (bakery.sent["1"]["kind"], bakery.sent["1"]["words"]) == ("words", "Neither, we stay at home.")


def an_option_is_missing(person: Person, bakery: Bakery) -> None:
    person.click("[data-kind=none]")
    person.until(lambda: "1" in bakery.sent)
    assert bakery.sent["1"]["why"] == "an option is missing"


def later(person: Person, bakery: Bakery) -> None:
    person.answers("n")
    person.until(lambda: "1" in bakery.sent)
    assert bakery.sent["1"]["kind"] == "later"
    person.presses -= 1  # only to look
    person.click("[data-place=later]")
    person.reads("1")


def another_answer_before_it_is_read(person: Person, bakery: Bakery) -> None:
    one_answer(person, bakery)
    person.presses = 0
    person.click("#went .undo")
    person.reads("1")
    assert bakery.sent == {}
    person.answers("2")
    person.until(lambda: "1" in bakery.sent)
    assert bakery.sent["1"]["option"] == "B"


def one_that_is_not_the_next(person: Person, bakery: Bakery) -> None:
    person.click("#rows a[href$='/7']")
    person.reads("7")
    person.answers("1")
    person.until(lambda: "7" in bakery.sent)


def what_became_of_it(person: Person, bakery: Bakery) -> None:
    one_answer(person, bakery)
    bakery.crowley("take", "1")
    bakery.crowley("say", "1", "--doing", "The first stones are laid.")
    person.presses = 0
    person.click("[data-place=outbox]")
    person.sees("text=The first stones are laid.")


def a_session_asks_back(person: Person, bakery: Bakery) -> None:
    one_answer(person, bakery)
    bakery.crowley("take", "1")
    bakery.crowley("say", "1", "--ask", "Uphill first?", "--choice", "Yes", "--choice", "No")
    person.presses = 0
    person.click("#rows .row:has-text('number 1?')")
    person.click(".choices button")
    person.until(lambda: "1" in bakery.sent)
    assert (bakery.sent["1"]["kind"], bakery.sent["1"]["words"]) == ("reply", "Yes")


def a_page_behind_the_question(person: Person, _bakery: Bakery) -> None:
    person.click(".own textarea")
    person.types("half a thought")
    person.presses = 0
    person.click("a.source")
    person.sees("#behind >> text=The second one has a bench.")
    person.key("Escape")
    assert person.page.locator("section.question:not([hidden]) .own textarea").input_value() == "half a thought"
    person.reads("1")


def alike(person: Person, bakery: Bakery, count: int = 9) -> None:
    """Gives the project one subject of like questions, which then has a screen of its own."""
    for number in range(1, len(SUBJECTS) * EACH + 1):
        record = bakery.repo / f"docs/decisions/{number}.md"
        text = record.read_text(encoding="utf-8")
        sure = "leaning" if number == 4 or number > count else "sure"
        text = text.replace(
            "Recommended: none (taste). It is a matter of liking.", f"Recommended: A ({sure}). It is the shorter one."
        )
        if number <= count:
            text = text.replace(f"topic: {SUBJECTS[1]}", f"topic: {SUBJECTS[0]}")
        record.write_text(text, encoding="utf-8")
    bakery.crowley("subjects")
    person.page.goto(bakery.address)
    person.sees(f"section.together .sendall:has-text('Send all {count}')")
    person.sees("section.together li[data-line$='/4'] .label:has-text('Unsure')")
    person.sees(f"#rows >> text={count} similar questions")  # the row that the person reads


def nine_like_questions_with_one_press(person: Person, bakery: Bakery) -> None:
    alike(person, bakery)
    person.click(".together .sendall")
    person.until(lambda: len(bakery.sent) == 9)
    assert {(answer["kind"], answer["option"]) for answer in bakery.sent.values()} == {("option", "A")}
    person.reads("10")


def one_line_changed_before_all_are_sent(person: Person, bakery: Bakery) -> None:
    alike(person, bakery)
    person.click("li[data-line$='/3'] .pick[data-option=B]")
    person.sees("text=1 differs from the advice")
    person.sees(".together .will li:has-text('Second. Your pick.')")
    person.sees(".together .will li:has-text('First. The advice.')")
    person.click(".together .sendall")
    person.until(lambda: len(bakery.sent) == 9)
    assert [number for number, answer in bakery.sent.items() if answer["option"] == "B"] == ["3"]


def all_taken_back_at_once(person: Person, bakery: Bakery) -> None:
    alike(person, bakery)
    person.click(".together .sendall")
    person.until(lambda: len(bakery.sent) == 9)
    person.sees("#went >> text=Sent: 1 First, 2 First")
    person.click("#went .undo")
    person.until(lambda: bakery.sent == {})
    person.sees(".together .sendall:has-text('Send all 9')")


def a_whole_question_from_its_line(person: Person, bakery: Bakery) -> None:
    alike(person, bakery)
    person.click("li[data-line$='/2'] .whole")
    person.reads("2")
    person.answers("2")
    person.until(lambda: "2" in bakery.sent)
    person.sees(".together .sendall:has-text('Send all 8')")
    person.click(".together .sendall")
    person.until(lambda: len(bakery.sent) == 9)
    assert bakery.sent["2"]["option"] == "B"


def a_round(person: Person, bakery: Bakery) -> None:
    """Gives the first five questions one round, which then has a screen of its own with nothing picked."""
    for number in range(1, 6):
        record = bakery.repo / f"docs/decisions/{number}.md"
        text = record.read_text(encoding="utf-8")
        record.write_text(
            text.replace("asked: 2026-12-27", "asked: 2026-12-27\nround: Ways to the mill"), encoding="utf-8"
        )
    bakery.crowley("subjects")
    person.page.goto(bakery.address)
    person.sees("section.round h1:has-text('Ways to the mill')")  # it is open by itself
    person.sees("#rows >> text=Ways to the mill (5)")
    assert person.page.locator("section.round .give[aria-pressed=true]").count() == 0
    assert person.page.locator("section.round .sendround").is_disabled()


def line(number: str, what: str) -> str:
    return f"section.round li[data-line$='/{number}'] {what}"


def four_of_a_round_of_five_with_one_send(person: Person, bakery: Bakery) -> None:
    a_round(person, bakery)
    person.click(line("1", ".give[data-option=A]"))
    person.click(line("1", "textarea"))
    person.types("Yes, but before noon.")
    person.click(line("2", ".give[data-option=B]"))
    person.click(line("3", ".give[data-kind=later]"))
    person.click(line("4", ".give[data-kind=more]"))
    person.click(line("4", "textarea"))
    person.types("How long is the second way?")
    will = person.page.locator("section.round .will li").all_inner_texts()
    assert [text.split("?")[0] for text in will] == [f"{n} Which way for number {n}" for n in (1, 2, 3, 4, 5)]
    assert "First. \u201cYes, but before noon.\u201d" in will[0]
    assert "later, so it is put off." in will[2]
    assert "no answer yet, so it stays here." in will[4]
    person.click("section.round .sendround:has-text('Send 4')")
    person.sees("#went >> text=Sent: 1 First, 2 Second, 3 later, 4 more")
    person.until(lambda: len(bakery.sent) == 4)
    sent = {number: (one["kind"], one.get("option", ""), one["words"]) for number, one in bakery.sent.items()}
    assert sent == {
        "1": ("option", "A", "Yes, but before noon."),
        "2": ("option", "B", ""),
        "3": ("later", "", ""),
        "4": ("more", "", "How long is the second way?"),
    }
    person.reads("5")  # the one that was left is next, and still in the Inbox
    person.sees("#rows .row[href$='/5']")
    assert person.page.locator("#rows .row[href$='/1']").count() == 0
    waited = bakery.crowley("wait", "1", "2", "3", "4", "--seconds", "20")
    assert "Yes, but before noon." in waited
    assert "How long is the second way?" in waited


def a_round_is_taken_back_at_once(person: Person, bakery: Bakery) -> None:
    a_round(person, bakery)
    person.click(line("1", ".give[data-option=A]"))
    person.click(line("2", "textarea"))
    person.types("Neither of them.")
    person.click("section.round .sendround:has-text('Send 2')")
    person.until(lambda: len(bakery.sent) == 2)
    person.click("#went .undo")
    person.until(lambda: bakery.sent == {})
    person.sees(line("1", ".give[data-option=A][aria-pressed=true]"))
    assert person.page.locator(line("2", "textarea")).input_value() == "Neither of them."
    person.sees("section.round .sendround:has-text('Send 2')")


def a_sound_is_played(person: Person, bakery: Bakery) -> None:
    with wave.open(str(bakery.repo / "bell.wav"), "wb") as bell:
        bell.setnchannels(1)
        bell.setsampwidth(2)
        bell.setframerate(8000)
        bell.writeframes(bytes(8000 * 2 * 5))
    record = bakery.repo / "docs/decisions/1.md"
    text = record.read_text(encoding="utf-8")
    record.write_text(text.replace("Which one?", "Which one?\n\n![A bell](bell.wav)"), encoding="utf-8")
    bakery.crowley("subjects")
    person.page.reload()
    shown = "section.question:not([hidden])"
    person.click(f"{shown} .hear")
    person.sees(f"{shown} .hear:has-text('Stop')")
    assert person.page.locator(f"{shown} audio").evaluate("sound => !sound.paused")


def a_piece(bakery: Bakery) -> None:
    """A piece about ovens with a long page behind it, and one about flour."""
    (bakery.repo / "docs/ovens.md").write_text(
        "# Ovens\n\nThe long story of the stone oven.\n\n![The stone oven](oven.png)\n", encoding="utf-8"
    )
    Image.new("RGB", (320, 200), (70, 40, 30)).save(bakery.repo / "docs/oven.png")
    bakery.piece(
        "Three ovens compared",
        "The stone oven bakes best and costs the most.\n\n- It holds its heat through a whole morning.\n"
        "- The steel one is warm in ten minutes.",
        picture="docs/oven.png",
        front={
            "page": "docs/ovens.md",
            "sure": "leaning",
            "labels": "ovens",
            "decisions": "6",
            "asked-by": "oven-study",
        },
    )
    bakery.piece("Where the rye comes from", "One mill sells it.", front={"labels": "flour"})


def rows(person: Person) -> str:
    return person.page.inner_text("#rows")


def a_piece_is_read_and_answered(person: Person, bakery: Bakery) -> None:
    a_piece(bakery)
    person.page.reload()
    person.sees("#top .place[data-place=reading] b:has-text('2')")
    person.click("[data-place=reading]")
    person.sees("section.piece h1:has-text('Reading 2')")  # the newest is open by itself
    person.click("#rows .row:has-text('Three ovens compared')")
    person.sees("section.piece h1:has-text('Reading 1')")
    assert person.page.inner_text("#top .place[data-place=reading] b") == "2"  # opening reads nothing
    person.click("section.piece .markread")
    person.until(lambda: person.page.inner_text("#top .place[data-place=reading] b") == "1")
    person.sees("section.piece .markread:has-text('Mark as unread')")
    person.click("section.piece .choose[data-kind=more]")
    person.until(lambda: "r-1" in bakery.sent)
    assert bakery.sent["r-1"]["kind"] == "more"
    person.sees("section.piece h1:has-text('Reading 1')")  # it stays


def two_things_are_asked_on_a_piece_and_one_is_done(person: Person, bakery: Bakery) -> None:
    a_piece(bakery)
    person.page.reload()
    person.click("[data-place=reading]")
    person.click("#rows .row:has-text('Three ovens compared')")
    person.sees("section.piece h1:has-text('Reading 1')")
    box = "section.piece .own textarea >> visible=true"
    person.click("section.piece .own textarea")
    person.types("Study the clay oven too.")
    person.key("Control+Enter")
    person.types("And compare what they cost.")
    person.key("Control+Enter")
    sent = "section.piece .sent li"
    person.until(lambda: person.page.locator(f"{sent} [data-worded^=state-sent]").count() == 2)
    assert person.page.locator(box).input_value() == ""
    assert "Study the clay oven too." in person.page.locator(sent).nth(0).inner_text()
    assert "And compare what they cost." in person.page.locator(sent).nth(1).inner_text()
    bakery.crowley("take", "r-1", "--understood", "The clay oven and the prices.")
    person.until(lambda: person.page.locator(f"{sent} [data-worded^=state-taken]").count() == 2)
    bakery.piece("The clay oven", "It bakes well and cracks.", answers="1")
    bakery.crowley("say", "r-1", "--state", "done")
    person.until(lambda: person.page.locator(f"{sent} [data-worded^=state-done]").count() == 2)
    person.sees("#list .fresh")
    person.click("#list .fresh")
    person.click("[data-place=reading]")
    person.click("#rows .row:has-text('Three ovens compared')")
    person.click("section.piece .links a:has-text('The clay oven')")  # linked from the follow-up
    person.sees("section.piece h1:has-text('The clay oven')")
    person.sees("section.piece .links a:has-text('Three ovens compared')")


def a_link_is_added_from_the_page(person: Person, bakery: Bakery) -> None:
    a_piece(bakery)
    person.page.reload()
    person.click("[data-place=reading]")
    person.click("#rows .row:has-text('Three ovens compared')")
    person.sees("section.piece h1:has-text('Reading 1')")
    person.page.locator("section.piece .link select >> visible=true").select_option("2")
    person.presses += 1
    person.click("section.piece .link button")
    person.sees("section.piece .links a:has-text('Where the rye comes from')")
    person.until(lambda: "r-1" in bakery.sent)
    bakery.crowley("take", "r-1")
    assert "[[./2|Where the rye comes from]]" in (bakery.repo / "docs/reading/1.md").read_text(encoding="utf-8")
    person.click("section.piece .links a:has-text('Where the rye comes from')")
    person.sees("section.piece h1:has-text('Reading 2')")
    person.sees("section.piece .links a:has-text('Three ovens compared')")


def the_reading_tab_leads_back_to_where_they_were(person: Person, bakery: Bakery) -> None:
    a_piece(bakery)
    long = "\n\n".join(f"Paragraph {i} of a study that takes a while." for i in range(80))
    bakery.piece("A long one", "It takes time.", front={"labels": "flour"})
    file = bakery.repo / "docs/reading/3.md"
    file.write_text(f"{file.read_text(encoding='utf-8')}\n## Text\n\n{long}\n", encoding="utf-8")
    bakery.crowley("subjects")
    person.page.reload()
    person.click("[data-place=reading]")
    person.sees("section.piece h1:has-text('A long one')")
    person.page.mouse.move(900, 500)
    person.page.mouse.wheel(0, 1200)
    person.until(lambda: person.page.evaluate("window.scrollY") > 1000)
    where = person.page.evaluate("window.scrollY")
    person.click("[data-place=inbox]")
    person.sees("section.question")
    person.click("[data-place=reading]")
    person.sees("section.piece h1:has-text('A long one')")
    person.until(lambda: person.page.evaluate("window.scrollY") == where)
    person.page.goto(bakery.address)  # another day: a page anew
    person.click("[data-place=reading]")
    person.until(lambda: person.page.evaluate("window.scrollY") == where)


def the_long_page_of_a_piece(person: Person, bakery: Bakery) -> None:
    a_piece(bakery)
    person.page.reload()
    person.click("[data-place=reading]")
    person.click("#rows .row:has-text('Three ovens compared')")
    person.click("section.piece a.source")
    person.sees("#behind >> text=The long story of the stone oven.")
    person.sees("#behind figure img")
    person.until(lambda: person.page.locator("#behind figure img").evaluate("img => img.naturalWidth") == 320)


def a_piece_is_found_by_a_word(person: Person, bakery: Bakery) -> None:
    a_piece(bakery)
    person.page.reload()
    person.click("[data-place=reading]")
    person.click("#find")
    person.types("rye")
    person.until(lambda: "rye" in rows(person) and "ovens compared" not in rows(person))


def a_note_is_read_to_its_end_and_marked(person: Person, bakery: Bakery) -> None:
    note = bakery.repo / "docs/ovens.md"
    note.write_text(
        "---\ndescription: ovens\n---\n\n# How ovens differ\n\n## In short\n\nThe stone oven bakes best.\n\n"
        "## Figures\n\nThe long story of the figures.\n",
        encoding="utf-8",
        newline="\n",
    )
    bakery.git("add", "docs/ovens.md")
    bakery.git("commit", "-qm", "a note")
    bakery.crowley("subjects")
    person.page.reload()
    person.click("[data-place=reading]")
    person.sees("section.note h1:has-text('How ovens differ')")
    assert not person.page.locator("text=The long story of the figures.").is_visible()
    person.click("section.note .rest summary")
    person.sees("section.note .full >> text=The long story of the figures.")
    person.click("section.note .rest .markread")
    person.until(lambda: "read: " in note.read_text(encoding="utf-8"))


SIGHT = "section.sight:not([hidden])"


def shown(person: Person, bakery: Bakery, *names: str) -> str:
    """A thing to look at with a picture for each name, opened from the list. Gives its number."""
    files: list[str] = []
    for i, name in enumerate(names):
        Image.new("RGB", (120, 60), (40, 40 + 30 * i, 60)).save(bakery.repo / f"{name}.png")
        files += ["--file", str(bakery.repo / f"{name}.png"), "--part", name]
    number = bakery.crowley("show", "Which animal", *files, "--in-use", "in the game").split(":")[0]
    person.page.reload()
    person.click("#rows .row:has-text('Which animal')")
    person.sees(f"{SIGHT} textarea")
    person.sees(f"{SIGHT} .stands >> text=Already in use")
    return number


def a_thing_to_read_is_found_in_reading_and_marked_fine(person: Person, bakery: Bakery):
    note = bakery.repo / "reply.md"
    note.write_text("The shelf stands.", encoding="utf-8")
    number = bakery.crowley("show", "What the joiner left", "--text", str(note), "--to-read").split(":")[0]
    person.page.reload()
    assert "What the joiner left" not in rows(person)
    person.presses = 0
    person.click("[data-place=reading]")
    person.click("#rows .row:has-text('What the joiner left')")
    person.click(f"{SIGHT} .fine")
    person.until(lambda: number in bakery.sent)
    person.sees(f"{SIGHT} h1:has-text('What the joiner left')")


def a_shown_thing_is_answered_in_words_alone(person: Person, bakery: Bakery):
    number = shown(person, bakery, "Cat", "Owl")
    person.presses = 0
    person.click(f"{SIGHT} textarea")
    person.types("The second one.")
    person.click(f"{SIGHT} [type=submit]")
    person.until(lambda: number in bakery.sent)
    assert (bakery.sent[number]["kind"], bakery.sent[number]["words"]) == ("words", "The second one.")


def marks_and_words_go_with_one_send(person: Person, bakery: Bakery):
    number = shown(person, bakery, "Cat", "Owl")
    person.presses = 0
    person.click(f"{SIGHT} [data-part='1'] [data-mark='+']")
    person.click(f"{SIGHT} [data-part='2'] [data-mark='-']")
    person.click(f"{SIGHT} textarea")
    person.types("More cats.")
    person.page.wait_for_timeout(1200)  # the draft is kept
    person.page.reload()
    person.sees(f"{SIGHT} [data-part='2'] [data-mark='-'][aria-pressed=true]")
    assert person.page.locator(f"{SIGHT} textarea").input_value() == "More cats."
    person.click(f"{SIGHT} .sendpieces")
    person.until(lambda: number in bakery.sent)
    sent = bakery.sent[number]
    assert (sent["kind"], sent["about"], sent["words"]) == ("wrong", "Accept: Cat\nRework: Owl", "More cats.")


def wrong_waits_for_what_is_wrong(person: Person, bakery: Bakery):
    number = shown(person, bakery, "Cat")
    person.presses = 0
    person.click(f"{SIGHT} .bad")
    person.sees(f"{SIGHT} .prompt")
    assert bakery.sent == {}
    person.types("It barks.")
    person.click(f"{SIGHT} [type=submit]")
    person.until(lambda: number in bakery.sent)
    assert (bakery.sent[number]["kind"], bakery.sent[number]["words"]) == ("wrong", "It barks.")
    person.click("#went .undo")
    person.until(lambda: bakery.sent == {})
    person.until(lambda: person.page.locator(f"{SIGHT} textarea").input_value() == "It barks.")


def two_replies_sent_while_nobody_listens_both_arrive(person: Person, bakery: Bakery):
    number = shown(person, bakery, "Cat")
    bakery.crowley("open", "--stop")
    for words in ("First thought.", "Second thought."):
        person.page.locator(f"{SIGHT} textarea").fill(words)
        person.click(f"{SIGHT} [type=submit]")
        person.page.evaluate("number => location.hash = `#q${number}`", full(person, number))
    bakery.crowley("open", "--no-browser")
    person.until(lambda: number in bakery.sent)
    assert bakery.sent[number]["words"] == "First thought.\n\nSecond thought."


def full(person: Person, number: str) -> str:
    return person.page.locator(f"section.sight[data-id$='/{number}']").get_attribute("data-id")


class Flow(NamedTuple):
    does: Callable[[Person, Bakery], None]
    most: int


FLOWS = (
    Flow(one_answer, 1),
    Flow(ten_in_a_row, 10),
    Flow(own_words, 2),
    Flow(an_option_is_missing, 1),
    Flow(later, 1),
    Flow(another_answer_before_it_is_read, 2),
    Flow(one_that_is_not_the_next, 2),
    Flow(what_became_of_it, 1),
    Flow(a_session_asks_back, 2),
    Flow(a_page_behind_the_question, 2),
    Flow(nine_like_questions_with_one_press, 1),
    Flow(one_line_changed_before_all_are_sent, 2),
    Flow(all_taken_back_at_once, 2),
    Flow(a_whole_question_from_its_line, 3),
    Flow(four_of_a_round_of_five_with_one_send, 7),
    Flow(a_round_is_taken_back_at_once, 4),
    Flow(a_sound_is_played, 1),
    Flow(a_shown_thing_is_answered_in_words_alone, 2),
    Flow(marks_and_words_go_with_one_send, 4),
    Flow(wrong_waits_for_what_is_wrong, 3),
    Flow(a_thing_to_read_is_found_in_reading_and_marked_fine, 3),
    Flow(two_replies_sent_while_nobody_listens_both_arrive, 3),
    Flow(a_piece_is_read_and_answered, 4),
    Flow(the_long_page_of_a_piece, 3),
    Flow(two_things_are_asked_on_a_piece_and_one_is_done, 9),
    Flow(a_link_is_added_from_the_page, 6),
    Flow(the_reading_tab_leads_back_to_where_they_were, 4),
    Flow(a_piece_is_found_by_a_word, 2),
    Flow(a_note_is_read_to_its_end_and_marked, 3),
)


@pytest.mark.parametrize("flow", FLOWS, ids=lambda flow: flow.does.__name__)
def test_a_flow_takes_no_more_presses_than_this(person: Person, bakery: Bakery, flow: Flow):
    flow.does(person, bakery)
    assert person.presses <= flow.most


def test_what_can_hardly_be_undone_is_asked_twice(person: Person, bakery: Bakery):
    record = bakery.repo / "docs/decisions/1.md"
    text = record.read_text(encoding="utf-8")
    record.write_text(
        text.replace(
            "undo: 'easy: Both ways stay open.'",
            "undo: 'hard: The bridge is burnt.'\nblocks: 'work (Nobody walks until then.)'",
        ),
        encoding="utf-8",
    )
    bakery.crowley("subjects")
    person.page.reload()
    person.reads("1")
    person.key("1")
    person.sees(".sure")
    person.page.wait_for_timeout(300)
    assert bakery.sent == {}
    person.key("Escape")
    assert person.page.locator(".sure").count() == 0
    person.key("1")
    person.sees(".sure")
    person.key("1")
    person.until(lambda: "1" in bakery.sent)


def test_escape_takes_a_waiting_rework_back(person: Person, bakery: Bakery):
    number = shown(person, bakery, "Cat")
    person.click(f"{SIGHT} .bad")
    person.sees(f"{SIGHT} .prompt")
    person.key("Escape")
    assert person.page.locator(f"{SIGHT} .pending").count() == 0
    assert not person.page.locator(f"{SIGHT} .prompt").is_visible()
    person.click(f"{SIGHT} textarea")
    person.types("It barks.")
    person.click(f"{SIGHT} [type=submit]")
    person.until(lambda: number in bakery.sent)
    assert bakery.sent[number]["kind"] == "words"


def test_what_happened_meanwhile_comes_first_until_it_is_seen(person: Person, bakery: Bakery):
    one_answer(person, bakery)
    bakery.crowley("take", "1")
    bakery.crowley("say", "1", "--doing", "The bridge stands.", "--state", "done")
    # As if they had left a day ago.
    news = Path(bakery.env["XDG_STATE_HOME"]) / "plan-conveyor/desk/news.json"
    news.write_text(json.dumps({"from": time.time() - 24 * 3600, "to": 0, "seen": False}), encoding="utf-8")
    bakery.crowley("open", "--stop")
    bakery.crowley("open", "--no-browser")
    person.page.goto(bakery.address)
    person.sees("#news .kind-carried >> text=The bridge stands.")
    person.presses = 0
    person.click("#news .seen")
    person.reads("2")
    assert person.presses == 1
    person.click("[data-place=archive]")
    person.sees("#rows .row:has-text('Since you left')")


def test_every_question_shows_its_number_in_the_list_and_when_open(person: Person, bakery: Bakery):
    person.page.goto(bakery.address)
    person.sees("#rows .row .number")
    pair = "r => [r.getAttribute('href').split('/').pop(), r.querySelector('.number').textContent]"
    rows = person.page.eval_on_selector_all("#rows .row", f"a => a.map({pair})")
    assert rows
    assert all(number == shown for number, shown in rows)
    opened = person.page.locator("section.question:not([hidden]) h1 .number").inner_text()
    assert opened == rows[0][0]


def test_an_open_page_renews_itself_after_an_update_but_not_under_the_pen(person: Person, bakery: Bakery):
    page = person.page
    newer: dict[str, str] = {}  # what the status says from the update on
    page.route("**/status", lambda route: route.fulfill(json=route.fetch().json() | newer))
    page.goto(bakery.address)
    person.sees("section.question:not([hidden])")
    page.wait_for_timeout(2500)
    page.evaluate("window.old = true")
    person.click(".own textarea")
    person.types("half a thought")
    newer["who"] = "newer"
    page.wait_for_timeout(5000)
    assert page.evaluate("window.old") is True
    with page.expect_event("load", timeout=10000):
        page.evaluate("document.activeElement.blur()")
    person.sees("section.question:not([hidden])")
    page.wait_for_timeout(500)
    assert page.locator("section.question:not([hidden]) .own textarea").input_value() == "half a thought"


def test_a_page_that_is_slow_to_answer_is_still_waited_for(person: Person):
    """A busy machine held a screen back past what `sees` waited, 2027-01-02. The page draws nothing before
    `/drafts` answers, so a late answer stands for that."""
    person.page.add_init_script(
        "const real = window.fetch; window.fetch = (what, how) => String(what) === '/drafts'"
        " ? new Promise((go) => setTimeout(go, 12000)).then(() => real(what, how)) : real(what, how);"
    )
    person.page.reload()
    person.sees("section.question:not([hidden]) .own")


@pytest.mark.parametrize("files", [{"file": "still.png", "moving": "film.gif"}, {"file": "film.gif"}])
@pytest.mark.parametrize(("motion", "word"), [("no-preference", "Stop"), ("reduce", "Play")])
def test_a_film_plays_by_itself_unless_the_system_asks_for_rest(
    person: Person, bakery: Bakery, motion: str, word: str, files: dict[str, str]
):
    frames = [Image.new("RGB", (60, 40), (shade, shade, shade)) for shade in (30, 60)]
    frames[0].save(bakery.repo / "still.png")
    frames[0].save(bakery.repo / "film.gif", save_all=True, append_images=frames[1:], duration=200, loop=0)
    asked = {
        "schema": "desk/1",
        "pictures": {"walk": {**files, "alt": "A walk"}},
        "questions": {"1": {"show": ["walk"]}},
    }
    extras = bakery.repo / "extras.json"
    extras.write_text(json.dumps(asked), encoding="utf-8")
    bakery.crowley("subjects", "--extras", str(extras))
    person.page.emulate_media(reduced_motion=motion)
    person.page.goto(bakery.address)
    shown = "section.question:not([hidden]) .pic"
    person.sees(f"{shown} .play:has-text('{word}')")
    source = person.page.locator(f"{shown} img").get_attribute("src")
    assert ("kind=moving" in source) is (word == "Stop")
    person.click(f"{shown} .play")
    assert ("kind=moving" in person.page.locator(f"{shown} img").get_attribute("src")) is (word == "Play")


def test_the_list_says_a_subject_once_and_the_field_is_one_line_until_it_is_used(person: Person, bakery: Bakery):
    page = person.page
    page.goto(bakery.address)
    person.sees("#rows .row")
    said = page.eval_on_selector_all("#rows .subject", "a => a.map(x => x.textContent)")
    assert len(said) == len(set(said)) == len(SUBJECTS)
    assert page.locator("#rows .row small").count() == 0
    field = page.locator("section.question:not([hidden]) .own textarea")
    low = field.bounding_box()["height"]
    person.click(".own textarea")
    assert field.bounding_box()["height"] > 2 * low


def test_the_first_list_is_right_while_the_listener_has_said_nothing_yet(person: Person, bakery: Bakery):
    page = person.page
    page.goto(bakery.address)
    person.sees("#rows .row")
    person.click("section.question:not([hidden]) .choose[data-kind=option]")
    person.sees("#top .place[data-place=outbox] b:has-text('1')")
    listed = "a => a.map(x => x.getAttribute('href'))"
    after = page.eval_on_selector_all("#rows .row", listed)
    page.route("**/status", lambda route: None)  # asked for, and never answered
    page.goto(bakery.address)
    person.sees("#rows .row")
    assert page.eval_on_selector_all("#rows .row", listed) == after
    person.sees("#top .place[data-place=outbox] b:has-text('1')")


def test_a_small_pair_is_drawn_large_and_sharp(person: Person, bakery: Bakery):
    """Four pairs of 110 by 40 points: one to a line, at a whole multiple, without a press."""
    for name, shade in (("now", 40), ("new", 60)):
        Image.new("RGB", (110, 40), (shade, shade, shade)).save(bakery.repo / f"{name}.png")
    asked = {
        "schema": "desk/1",
        "pictures": {name: {"file": f"{name}.png", "alt": name} for name in ("now", "new")},
        "questions": {"1": {"compare": [{"name": f"Row {i}", "now": "now", "new": "new"} for i in range(4)]}},
    }
    extras = bakery.repo / "extras.json"
    extras.write_text(json.dumps(asked), encoding="utf-8")
    bakery.crowley("subjects", "--extras", str(extras))
    person.page.goto(bakery.address)
    person.sees(".compare .large img")
    person.page.wait_for_timeout(300)
    widths = person.page.eval_on_selector_all(".compare img", "a => a.map(i => i.getBoundingClientRect().width)")
    tops = person.page.eval_on_selector_all(
        ".compare > div", "a => a.map(d => Math.round(d.getBoundingClientRect().top))"
    )
    assert len(widths) == 8
    assert len(set(widths)) == 1
    assert widths[0] % 110 == 0
    assert widths[0] >= 4 * 110
    assert len(set(tops)) == 4


def test_what_has_to_be_understood_first_is_read_down_and_has_the_width(person: Person, bakery: Bakery):
    Image.new("RGB", (900, 300), (40, 50, 60)).save(bakery.repo / "bridge.png")
    record = bakery.repo / "docs/decisions/1.md"
    text = record.read_text(encoding="utf-8")
    part = "\n\n### The bridge\n\nIt is narrow.\n\n![A narrow bridge](bridge.png)"
    record.write_text(text.replace("Which one?", f"Which one?{part}"), encoding="utf-8")
    bakery.crowley("subjects")
    person.page.reload()
    part = person.page.locator("section.question:not([hidden]) .explains .part")
    person.sees(".explains .part img")
    words, shown = part.locator("p").first.bounding_box(), part.locator(".drawn").bounding_box()
    assert shown["y"] >= words["y"] + words["height"]
    assert shown["width"] > 0.9 * part.bounding_box()["width"]


def test_an_answer_given_while_nobody_listens_is_sent_later(person: Person, bakery: Bakery):
    bakery.crowley("open", "--stop")
    person.answers("1")
    person.sees("text=Crowley is not running")
    assert bakery.sent == {}
    bakery.crowley("open", "--no-browser")
    person.until(lambda: "1" in bakery.sent)
    assert bakery.sent["1"]["option"] == "A"


def test_what_the_old_page_had_gathered_is_not_lost(person: Person, bakery: Bakery):
    """Until 2026-12-28 answers stayed in the browser until Finish was pressed."""
    desk = bakery.address.rstrip("/").rsplit("/", 1)[1]
    person.page.evaluate(
        """desk => localStorage.setItem(`desk:/${desk}/`, JSON.stringify({ at: 1, answers: { 3: {
            kind: "option", option: "B", said: "Second", why: "", words: "", to: document
              .querySelector(`[data-id="${desk}/3"]`).dataset.to } } }))""",
        desk,
    )
    person.page.reload()
    person.until(lambda: "3" in bakery.sent)
    assert bakery.sent["3"]["option"] == "B"
