"""Every button, label and state of the desk's pages: one word, the sign before it, and the full sentence.

One table for the pages (`desk_page.py`) and their script (`desk.js`, which gets it with the page), so that
one meaning has one sign everywhere. The sign never stands without its word. The sentence is the tooltip, and
what a screen reader says after the word.
"""

from __future__ import annotations

import html
from typing import NamedTuple

# One meaning, one sign. No creatures: those stand for sessions elsewhere.
SIGNS = {
    "yes": "\U0001f44d",
    "later": "\U0001f552",
    "missing": "\U0001f9e9",
    "wrong": "\u274c",
    "more": "\U0001f50d",
    "choose": "\U0001f449",
    "write": "\u270f\ufe0f",
    "send": "\u2709\ufe0f",
    "finish": "\U0001f3c1",
    "undo": "\u21a9\ufe0f",
    "start": "\U0001f680",
    "review": "\U0001f4cb",
    "answers": "\U0001f4ec",
    "next": "\u23ed\ufe0f",
    "new": "\U0001f195",
    "home": "\U0001f3e0",
    "projects": "\U0001f5c2\ufe0f",
    "office": "\U0001f3e2",
    "waiting": "\U0001f514",
    "look": "\U0001f5bc\ufe0f",
    "fine": "\U0001f44c",
    "remove": "\U0001f5d1\ufe0f",
    "copy": "\U0001f4c4",
    "close": "\u2716\ufe0f",
    "play": "\u25b6\ufe0f",
    "stop": "\u23f9\ufe0f",
    "result": "\U0001f381",
    "question": "\u2753",
    "read": "\U0001f440",
    "understood": "\U0001f9e0",
    "doing": "\U0001f528",
    "done": "\u2705",
    "advice": "\u2b50",
    "unsure": "\U0001f914",
    "taste": "\U0001f3a8",
    "blocks": "\u26d4",
    "otherwise": "\U0001f507",
    "undone": "\U0001f513",
    "before": "\U0001f4ac",
    "details": "\U0001f5d2\ufe0f",
    "sources": "\U0001f4da",
    "related": "\U0001f517",
    "asker": "\U0001f3f7\ufe0f",
    "soon": "\U0001f331",
}


class Label(NamedTuple):
    sign: str  # a meaning in SIGNS
    word: str
    full: str


LABELS = {
    # to answer
    "yes": Label("yes", "Yes", "Yes, as advised"),
    "yesall": Label("yes", "All", "Yes to all that are advised here; what you put to Later is left out"),
    "choose": Label("choose", "Choose", "Choose this option, with your words if you wrote any"),
    "missing": Label("missing", "Missing", "None of these: an option is missing"),
    "wrong": Label("wrong", "Wrong", "None of these: the question starts from something wrong"),
    "more": Label("more", "More", "I need more to go on before I can decide"),
    "later": Label("later", "Later", "Not now: it comes back when it has changed"),
    "laterall": Label("later", "Later", "Not now: this whole subject"),
    "words": Label("write", "Words", "Your own words; they go with the option you choose"),
    "answer": Label("send", "Send", "Answer with these words alone (Ctrl+Enter)"),
    # to send and to take back
    "finish": Label("finish", "Finish", "Hand all your answers to the sessions of this project"),
    "sendwords": Label("send", "Send", "Send these words (Ctrl+Enter)"),
    "undo": Label("undo", "Undo", "Undo your last answer"),
    "withdraw": Label("undo", "Undo", "Take this answer back: no session has read it yet"),
    "review": Label("review", "Review", "See all your answers before you send them"),
    "remove": Label("remove", "Remove", "Remove this answer: the question is open again"),
    "copy": Label("copy", "Copy", "Copy the message, to paste into the chat"),
    # to get about
    "start": Label("start", "Start", "Go to the first open question"),
    "home": Label("home", "Home", "Back to all open questions of this project"),
    "projects": Label("projects", "Projects", "All projects"),
    "answers": Label("answers", "Answers", "What became of your answers"),
    "next": Label("next", "Next", "The next open questions"),
    "new": Label("new", "New", "Questions that are new or have changed: show them"),
    "toask": Label("question", "Question", "Go to what a session asks you back"),
    "result": Label("result", "Result", "Open the result"),
    "close": Label("close", "Close", "Close the picture"),
    "play": Label("play", "Play", "Play the moving picture"),
    "stop": Label("stop", "Stop", "Stop the moving picture"),
    "fine": Label("fine", "Fine", "I looked at it, and it is fine"),
    "bad": Label("wrong", "Wrong", "Something is wrong with it: say what"),
    "misread": Label("wrong", "Wrong", "That is not what I meant: say it again"),
    # what stands before something
    "waiting": Label("waiting", "Waiting", "What waits for you"),
    "office": Label("office", "Office", "What belongs to no project, or to several"),
    "advised": Label("advice", "Advised", "A session is sure of this advice"),
    "unsure": Label("unsure", "Unsure", "A session advises this and is not sure"),
    "taste": Label("taste", "Taste", "A matter of your taste: nothing is advised"),
    "blocks": Label("blocks", "Blocking", "Work stands still until you answer"),
    "otherwise": Label("otherwise", "Otherwise", "What happens if you say nothing"),
    "undone": Label("undone", "Reversible", "Whether it can be changed later"),
    "before": Label("before", "Before", "What you said about this before"),
    "given": Label("before", "Answered", "Your answer to this"),
    "details": Label("details", "Details", "More about this question"),
    "sources": Label("sources", "Sources", "What stands behind this question"),
    "related": Label("related", "Related", "Other questions that have to do with this one"),
    "asker": Label("asker", "From", "The session that asks"),
    "look": Label("look", "Look", "Things to look at, when you like; nothing is asked"),
    "understood": Label("understood", "Understood", "What the session took your answer to mean"),
    "soon": Label("soon", "Soon", "What is being prepared for you"),
    # what became of an answer
    "state-question": Label("question", "Question", "A session asks you something back"),
    "state-sent": Label("send", "Sent", "Sent, and no session has read it yet"),
    "state-read": Label("read", "Read", "A session has read it"),
    "state-doing": Label("doing", "Doing", "It is being worked on"),
    "state-done": Label("done", "Done", "It is done"),
}


def sign(name: str) -> str:
    return f"<span class=sign aria-hidden=true>{SIGNS[LABELS[name].sign]}</span>"


def label(name: str, kind: str = "label") -> str:
    """A label as it stands before something."""
    return f'<span class="{kind}" title="{html.escape(LABELS[name].full)}">{sign(name)} {LABELS[name].word}</span>'


def button(name: str, classes: str, attributes: str = "", *, key: str = "", of: str = "") -> str:
    """`key` presses it, and `of` tells a screen reader which one of several it is."""
    pressed = f"<kbd>{key}</kbd> " if key else ""
    which = f"<span class=sr> {of}</span>" if of else ""
    return (
        f'<button type=button class="{classes}" title="{html.escape(LABELS[name].full)}"'
        f"{f' {attributes}' if attributes else ''}>{pressed}{sign(name)} {LABELS[name].word}{which}</button>"
    )


def link(name: str, where: str, classes: str = "") -> str:
    kind = f' class="{classes}"' if classes else ""
    return f'<a{kind} href="{where}" title="{html.escape(LABELS[name].full)}">{sign(name)} {LABELS[name].word}</a>'


def for_script() -> dict[str, list[str]]:
    """The table as the page's script reads it: the sign, the word, the sentence."""
    return {name: [SIGNS[found.sign], found.word, found.full] for name, found in LABELS.items()}
