"""Every button, label and state of the desk's pages: one word, the sign before it, and the full sentence.

One table for the pages (`desk_page.py`) and their script (`desk.js`, which gets it with the page), so that
one meaning has one sign everywhere. The sign never stands without its word. The sentence is the tooltip, and
what a screen reader says after the word.
"""

from __future__ import annotations

import html
from typing import NamedTuple

# One meaning, one sign. No creatures: those stand for sessions elsewhere. In the list the signs differ in
# colour and shape, and rank by urgency: a red bar holds work up, a key waits to begin, a blue OK
# stays unless they say, an open book is only read.
SIGNS = {
    "later": "\U0001f552",
    "missing": "\U0001f9e9",
    "wrong": "\u274c",
    "more": "\u2795",
    "find": "\U0001f50d",
    "choose": "\U0001f449",
    "write": "\u270f\ufe0f",
    "send": "\u2709\ufe0f",
    "undo": "\u21a9\ufe0f",
    "inbox": "\U0001f4e5",
    "outbox": "\U0001f4e4",
    "archive": "\U0001f4e6",
    "back": "\U0001f4cb",
    "again": "\u270b",
    "news": "\U0001f305",
    "idle": "\U0001f4a4",
    "trouble": "\u26a0\ufe0f",
    "new": "\U0001f535",
    "labels": "\U0001f516",
    "office": "\U0001f3e2",
    "start": "\U0001f511",
    "keep": "\U0001f197",
    "change": "\U0001f501",
    "like": "\U0001f44d",
    "close": "\U0001f6aa",
    "play": "\u25b6\ufe0f",
    "stop": "\u23f9\ufe0f",
    "result": "\U0001f3c1",
    "read": "\U0001f440",
    "understood": "\U0001f9e0",
    "doing": "\U0001f528",
    "loose": "\U0001f9f5",
    "done": "\u2705",
    "advice": "\u2b50",
    "unsure": "\U0001f914",
    "taste": "\U0001f3a8",
    "blocks": "\u26d4",
    "otherwise": "\U0001f507",
    "undone": "\U0001f513",
    "before": "\U0001f4ac",
    "details": "\U0001f5c3\ufe0f",
    "sources": "\U0001f4da",
    "related": "\U0001f517",
    "asker": "\U0001f4e3",
    "soon": "\U0001f331",
    "reading": "\U0001f4d6",
    "started": "\u23f3",
    "page": "\U0001f4c4",
}


class Label(NamedTuple):
    sign: str  # a meaning in SIGNS
    word: str
    full: str


LABELS = {
    # to answer
    "choose": Label("choose", "Choose", "Choose this option, with your words if you wrote any"),
    "missing": Label("missing", "Missing", "None of these: an option is missing"),
    "wrong": Label("wrong", "Wrong", "None of these: the question starts from something wrong"),
    "more": Label("more", "More", "I need more to go on before I can decide"),
    "later": Label("later", "Later", "Not now: it comes back when it has changed"),
    "words": Label("write", "Words", "Your own words; they go with the option you choose"),
    "answer": Label("send", "Send", "Answer with these words alone (Ctrl+Enter)"),
    # similar questions on one screen
    "sendall": Label("send", "Send all", "Send the picked answer of every line, each as an answer of its own"),
    "whole": Label("page", "Open", "Open the whole question on a screen of its own"),
    # the questions of one round on one screen
    "sendround": Label("send", "Send", "Send what you have answered, each as an answer of its own; the rest stays"),
    # what there is to read
    "reading": Label("reading", "Reading", "What there is to read, from every project"),
    "unread": Label("new", "Unread", "Not marked as read, and not opened since it last changed"),
    "started": Label("started", "Started", "Opened, and not marked as read"),
    "readit": Label("done", "Read", "You marked it as read"),
    "markread": Label("done", "Mark as read", "I have read this"),
    "markunread": Label("undo", "Mark as unread", "Put it back among the unread ones"),
    "prompt": Label("write", "Ask", "More research, a link to another piece, or anything to do with these pages"),
    "asked": Label("before", "Asked", "What you sent on this piece, and how it stands"),
    "linked": Label("related", "Links", "The pieces that this one names"),
    "backlinks": Label("related", "Backlinks", "The pieces that name this one"),
    "linkto": Label("related", "Link", "Link this piece to the chosen one"),
    "state-unsent": Label("later", "Unsent", "Kept in this browser until Crowley is running again"),
    "state-taken": Label("read", "Taken", "A session has taken it up"),
    "page": Label("page", "Page", "The whole page, as the project keeps it"),
    "find": Label("find", "Find", "Show the pieces that hold these words"),
    # to send and to take back
    "sendwords": Label("send", "Send", "Send these words (Ctrl+Enter)"),
    "undo": Label("undo", "Undo", "Take your last answer back, while no session has read it"),
    "sure": Label("again", "Sure?", "This can hardly be undone: press once more to send it"),
    # to get about
    "inbox": Label("inbox", "Inbox", "What waits for you, from every project"),
    "outbox": Label("outbox", "Outbox", "What you sent, until it is done"),
    "archive": Label("archive", "Archive", "What is done"),
    "news": Label("news", "News", "What happened since you left"),
    "carried": Label("done", "Answer", "What you answered has been carried out"),
    "trouble": Label("trouble", "Trouble", "It stands still, and not because of you"),
    "waits": Label("blocks", "You", "It waits for an answer of yours"),
    # the finished plans, all on one card
    "finished": Label("done", "Finished", "Plans that ended in the last days"),
    "accept": Label("like", "Accept", "These stay finished; each can still be opened again from the Archive"),
    "reopen": Label("undo", "Reopen", "Open this plan again: a session restores it"),
    "asked-back": Label("send", "Asked", "You asked for it to be opened again, and no session has done it yet"),
    "reopened": Label("done", "Reopened", "It is open again"),
    "landed": Label("done", "Landed", "What it set out to do is done"),
    "retired": Label("archive", "Retired", "What was worth keeping has moved, and the file is gone"),
    "abandoned": Label("close", "Abandoned", "It will not be done"),
    "superseded": Label("related", "Superseded", "Another plan took its place"),
    "head-done": Label("done", "Done", "What has ended: accept it, or open one again"),
    "seen": Label("done", "Seen", "I have read this: put it into the Archive"),
    "idle": Label("idle", "Waiting", "Its turn has not come yet"),
    "open": Label("page", "Look", "Open what came of it"),
    "back": Label("back", "List", "Back to the list"),
    "new": Label("new", "New", "Questions that are new or have changed: show them"),
    "result": Label("result", "Result", "Open the result"),
    "close": Label("close", "Close", "Close the picture"),
    "play": Label("play", "Play", "Play the moving picture"),
    "stop": Label("stop", "Stop", "Stop the moving picture"),
    "hear": Label("play", "Play", "Play the sound"),
    "hush": Label("stop", "Stop", "Stop the sound"),
    # the three kinds of item in the list, and the headings they stand under in the Inbox
    "row-stopped": Label("blocks", "Stopped", "Work in hand waits for your answer"),
    "row-start": Label("start", "Start?", "Nothing is under way: it begins once you answer"),
    "row-keep": Label("keep", "Accept?", "Done on a session's own judgement: the new one stays if you say nothing"),
    "head-stopped": Label("blocks", "Decide: stopped", "Work in hand waits for your answer"),
    "head-start": Label("start", "Decide: start it?", "Nothing is under way: these begin once you answer"),
    "head-keep": Label("keep", "Decide: accept it?", "The new ones stay if you say nothing"),
    # Not "Keep" and "Change": beside a before and an after, each could mean either of the two.
    "keep": Label("like", "Accept", "The new one stays"),
    "change": Label("change", "Rework", "The new one is not right yet: say what to change"),
    "fine": Label("like", "Fine", "I looked at it, and it is fine"),
    "bad": Label("wrong", "Wrong", "Something is wrong with it: say what"),
    "reply": Label("write", "Words", "Your own words: send them alone, or with a button below"),
    # several pieces on one card: marks, and one button that sends them
    "sendpieces": Label("send", "Send", "Send what is listed above (Ctrl+Enter)"),
    "acceptall": Label("send", "Accept", "Every new one stays"),
    "went": Label("outbox", "Sent", "What your last press sent"),
    "misread": Label("wrong", "Wrong", "That is not what I meant: say it again"),
    # what stands before something
    "group": Label("labels", "Group", "Put the list together by this label"),
    "labels": Label("labels", "Labels", "What this belongs to"),
    "office": Label("office", "Office", "What belongs to no project, or to several"),
    "advised": Label("advice", "Advised", "A session is sure of this advice"),
    "unsure": Label("unsure", "Unsure", "A session advises this and is not sure"),
    "taste": Label("taste", "Taste", "A matter of your taste: nothing is advised"),
    "blocks": Label("blocks", "Blocking", "Work stands still until you answer"),
    "otherwise": Label("otherwise", "Otherwise", "What happens if you say nothing"),
    "undone": Label("undone", "Reversible", "Whether it can be changed later"),
    "before": Label("before", "Before", "What you said about this before"),
    "given": Label("before", "Answered", "Your answer to this"),
    "whatsnew": Label("new", "New", "What is new since you answered this"),
    "details": Label("details", "Details", "More about this question"),
    "sources": Label("sources", "Sources", "What stands behind this question"),
    "related": Label("related", "Related", "Other questions that have to do with this one"),
    "asker": Label("asker", "From", "The session that asks"),
    "understood": Label("understood", "Understood", "What the session took your answer to mean"),
    "soon": Label("soon", "Soon", "What is being prepared for you"),
    # what became of an answer
    "state-question": Label("blocks", "Question", "A session asks you something back"),
    "state-sent": Label("send", "Sent", "Sent, and no session has read it yet"),
    "state-read": Label("read", "Read", "A session has read it"),
    "state-doing": Label("doing", "Doing", "It is being worked on"),
    "state-loose": Label("loose", "Loose", "The session that asked has ended, and nobody has said how it went"),
    "state-done": Label("done", "Done", "It is done"),
}


class Stands(NamedTuple):
    """Where a shown thing is, and what silence and each of its two buttons do to it."""

    state: str  # `{where}` is what the sender said: where it is in use, or what would put it there
    silence: str
    yes: str
    no: str
    buttons: tuple[str, str] = ("keep", "change")  # names in LABELS


# What the person reads back after "Accept" and "Rework": on the card, in the Outbox and in the record.
CHOSE = {"fine": "The new one stays", "wrong": "Rework the new one"}


# "" is a thing whose sender did not say: shown before this was asked for.
STANDS = {
    "in-use": Stands(
        "Already in use: {where}.",
        "the new one stays.",
        "the new one stays, and leaves your Inbox.",
        "say what, and it gets changed.",
    ),
    "not-yet": Stands(
        "Made, not in use yet. What puts it there: {where}.",
        "nothing waits for you, and that still puts it there.",
        "the new one stays, and leaves your Inbox.",
        "say what, and it gets changed.",
    ),
    "to-read": Stands(
        "Only to read: there is nothing here to put to use.",
        "it stays unread.",
        "it counts as read.",
        "say what, and a session looks again.",
        ("fine", "bad"),
    ),
    "": Stands(
        "Not said whether this is in use.",
        "nothing changes.",
        "the new one stays, and leaves your Inbox.",
        "say what, and a session looks into it.",
    ),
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
