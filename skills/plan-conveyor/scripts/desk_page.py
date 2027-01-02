"""Crowley's page as HTML, drawn from each desk's `screens.json` alone: one page over every desk, with a screen
for each question. The script puts them into a list. Only drawing: which questions may be shown, what may be
answered and how long a text may be is settled in `desk_questions.py`. The script is `desk.js`, the style `desk.css`.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import PurePath
from typing import Any
from urllib.parse import quote

import desk_voice
from decisions import ELSEWHERE_RE
from desk_reading import WIKI_RE, picture_name
from desk_state import decidable
from desk_words import CHOSE, LABELS, SIGNS, STANDS, Stands, button, for_script, label, sign

UNDO_WORDS = {"easy": "easily", "some work": "with some work", "hard": "hardly"}
# What is wrong with all the options: its button, and as the agent reads it.
REASONS = (("missing", "an option is missing"), ("wrong", "the question is wrong"))
MANY_PICTURES = 3  # side by side they need the width, and the facts go below
# A screen of this width or more is not read at a third of it: such pictures of options get the card's whole width.
WIDE_PICTURE = 600
REPEATS = 0.7  # from this share of its words standing above, a line says nothing new
PICTURE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")

Json = dict[str, Any]
NO_PICTURES: Mapping[str, str] = {}


def esc(text: str) -> str:
    return html.escape(text)


def inline(text: str) -> str:
    """**Bold**, `code`, and a link shown as its words. Everything else is text."""
    out = esc(PICTURE_RE.sub("", text))
    out = WIKI_RE.sub(lambda m: f"<a class=wiki data-piece={m[1]}>{m[2] or f'reading {m[1]}'}</a>", out)
    out = re.sub(r"\[\[note:([\w.-]+)\|([^\[\]]*)\]\]", r"<a class=wiki data-note=\1>\2</a>", out)
    out = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", out)
    out = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", out)
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", out)


def sentence(text: str) -> str:
    """A reason stands among others on the page, so it begins and ends like a sentence however it was typed."""
    text = text.strip()
    if text[:1].islower():
        text = text[0].upper() + text[1:]
    ends = text.rstrip("\"'`*)\u201d")[-1:] in {".", "!", "?", ":", "\u2026"}
    return inline(text) + ("" if ends or not text else ".")


def _joined(text: str) -> str:
    return inline(re.sub(r"\s+", " ", text))


def paragraphs(text: str, kind: str = "") -> str:
    """Paragraphs and lists; the lines that a formatter wrapped are joined again."""
    out = ""
    for block in (block for block in re.split(r"\n\s*\n", PICTURE_RE.sub("", text).strip()) if block.strip()):
        if re.match(r"[-*] ", block):
            items = re.split(r"\n(?=[-*] )", block)
            out += "<ul>" + "".join(f"<li>{_joined(item[2:])}</li>" for item in items) + "</ul>"
        else:
            out += f"<p{kind}>{_joined(block)}</p>"
    return out


# ---------------------------------------------------------------- pictures


SOUNDS = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".opus": "audio/ogg",
    ".flac": "audio/flac",
    ".m4a": "audio/mp4",
}


def is_sound(file: str) -> bool:
    return PurePath(file).suffix.lower() in SOUNDS


def uid(drawn: Json, number: str) -> str:
    """What an item is called on a page that has those of several desks."""
    return f"{drawn['desk']}/{number}" if drawn.get("desk") else number


def address(drawn: Json, name: str, view: str, kind: str = "") -> str:
    """Where the listener gives a picture out: by its name in `screens.json`, never by a path. `kind` is
    "moving" for another file of the same picture, "still" for the first frame of a film that has none."""
    of = f"&amp;kind={kind}" if kind else ""
    desk = f"/{quote(drawn['desk'])}/" if drawn.get("desk") else ""
    return f"{desk}picture?name={quote(name, safe='')}&amp;view={quote(view, safe='')}{of}"


def picture(drawn: Json, name: str, switch: Sequence[str] = (), *, caption: bool = False) -> str:
    """A picture in each of its views, loaded when its screen is near (`data-src`). A sound stands there as a
    player, and starts only when it is told to."""
    found = drawn["pictures"].get(name)
    if not found:
        return "<p class=none>No picture</p>"
    out = ""
    for view, file in found["views"].items():
        changes = bool(view) and view in switch
        attrs = f' data-view="{esc(view)}"' if changes else ""
        attrs += " hidden" if changes and view != switch[0] else ""
        if is_sound(file["file"]):
            out += f"<div class=sound{attrs}>{button('hear', 'hear', of=esc(found['alt']))}"
            out += f'<audio controls preload=metadata data-src="{address(drawn, name, view)}" '
            out += f'aria-label="{esc(found["alt"])}"></audio></div>'
            continue
        size = f' width="{file["width"]}" height="{file["height"]}"' if "width" in file else ""
        moves = f' data-moving="{address(drawn, name, view, "moving")}"' if file.get("moving") else ""
        play = button("play", "play") if moves else ""
        still = "still" if file.get("moving") == file["file"] else ""
        image = f'<img data-src="{address(drawn, name, view, still)}"{moves} alt="{esc(found["alt"])}"{size}'
        cut = _cut(found["crop"], file)
        inside = f"<span class=crop style='{cut[0]}'>{image} style='{cut[1]}'></span>" if cut else f"{image}>"
        zoom = f'<button type=button class=zoom aria-label="Enlarge: {esc(found["alt"])}">{inside}</button>'
        out += f"<figure{attrs}>{zoom}{play}</figure>"
    if caption and found["caption"]:
        out += f"<p class=cap>{inline(found['caption'])}</p>"
    return f"<div class=pic>{out}</div>"


def _cut(crop: Sequence[float], file: Json) -> tuple[str, str] | None:
    """The styles that show a share of a picture: the frame's, and the picture's inside it."""
    if not crop or "width" not in file:
        return None
    left, top, right, bottom = crop
    wide, high = right - left, bottom - top
    frame = f"aspect-ratio:{wide * file['width']:.2f}/{high * file['height']:.2f}"
    return frame, f"width:{100 / wide:.3f}%;left:{-100 * left / wide:.3f}%;top:{-100 * top / high:.3f}%"


# ---------------------------------------------------------------- a question's screen


def _shape(drawn: Json, options: Sequence[Json]) -> str:
    """How the pictures of options are laid out to be compared: "stacked", one under another, where one is a
    wide screen; "pairs", two abreast, where they are large and upright; "" where they are small enough to
    stand in one row, or there are none."""
    views = (drawn["pictures"].get(o["picture"], {}).get("views", {}) for o in options)
    large = [file for found in views for file in found.values() if file.get("width", 0) >= WIDE_PICTURE]
    if not large:
        return ""
    return "stacked" if any(file["width"] > file.get("height", 0) for file in large) else "pairs"


def question_screen(drawn: Json, subject: Json, question: Json) -> str:
    qid, number = esc(uid(drawn, question["id"])), esc(question["id"])
    kinds = question["may"]
    advice = question["advice"]
    options = question["options"]
    chosen = next((option for option in options if option["key"] == advice["option"]), None)
    holds = f"<p class=kind>{sign(f'row-{_held(question)}')} {LABELS[f'row-{_held(question)}'].full}</p>"
    holds += "".join(f"<p class=holds>{label('blocks')} {sentence(held)}</p>" for held in question["holds_up"])
    stakes = f"{label('otherwise')} {sentence(question['otherwise'])}"
    if question["undo"]["how"]:
        how = UNDO_WORDS.get(question["undo"]["how"], question["undo"]["how"])
        stakes += f"</p><p class=stakes>{label('undone')} {sentence(how)} {sentence(question['undo']['why'])}"
    advised = ""
    if chosen:
        advised = f"<p class=advice>{_advised(advice)} <b>{inline(chosen['label'])}.</b> {sentence(advice['why'])}</p>"
    elif options:
        advised = f"<p class=advice>{label('taste')} {sentence(advice['why'])}</p>"
    # What they said last stands on top where something is new, so it is not said again here.
    older = question["said_before"][1 if question.get("new") else 0 :]
    before = "".join(f"<p><small>{esc(_day(one['at']))}</small></p>{_spoken(one)}" for one in older)
    before += _result(drawn, question) if question["said_before"] else ""
    said = f"<div class=before><p>{label('before')}</p>{before}</div>" if before else ""
    none = f"<div class=why role=group aria-label='None of these'>{_reasons()}</div>"
    details, more = paragraphs(subject["intro"]) + _details(drawn, question), label("details")
    # What is short is read before the choice, where it helps; what is long would push the choice out of sight.
    first, details = (f"<div class=brief>{details}</div>", "") if _is_brief(details) else ("", details)
    hard = " data-hard" if question["undo"]["how"] == "hard" else ""
    # Pictures of the options are what is to be compared: whatever else there is to see follows the choice.
    explains = _explains(drawn, question)
    after = explains if any(option["picture"] for option in options) else ""
    before_choice = "" if after else explains and f"{explains}<h2 class=pick>{inline(question['short'])}</h2>"
    pictures = sum(bool(option["picture"]) for option in options) + len(question["show"])
    pictures += 2 * len(question["compare"]) + sum(len(r["cells"]) for r in question["rows"] if r["kind"] == "pictures")
    kind = "screen question wide" if pictures >= MANY_PICTURES else "screen question"
    return (
        f'<section class="{kind}" id="q{qid}" data-id="{qid}" data-to="{esc(question["to"])}"'
        f' data-shows="{esc(question.get("shows", ""))}"{hard} hidden>'
        f"<div class=body><h1 tabindex=-1><b class=number>{number}</b> {inline(question['short'])}</h1>"
        f"{_again(question)}{holds}{_about(question, ' class=about')}{first}{before_choice}"
        f"{_switch(question)}{_options(drawn, question)}{advised}"
        f"<p class=stakes>{stakes}</p>"
        "<p class=now aria-live=polite></p>"
        f"<p class=prompt id='p{qid}' role=status hidden></p>{said}"
        f"<div class=answers>{none if 'none' in kinds else ''}"
        f"{button('more', 'choose', _ATTRIBUTES['more'])}{button('later', 'choose', _ATTRIBUTES['later'], key='N')}"
        f"<form class=own><label for='w{qid}'>{label('words')}</label>"
        f"<textarea class=draft id='w{qid}' rows=1 placeholder=' '></textarea>"
        f"{button('answer', 'usewords').replace('type=button', 'type=submit')}</form>"
        f"</div>{after}"
        f"{details and f'<div class=full><h2>{more}</h2>{details}</div>'}</div>"
        f"<aside class=facts>{_facts(drawn, subject, question)}</aside></section>"
    )


BRIEF = 80  # words


def _again(question: Json) -> str:
    """Of a question that comes back: what is new, beside what they said last."""
    if not question.get("new"):
        return ""
    last = question["said_before"][:1]
    spoken = f"<div class=last><p>{label('before')}</p>{_spoken(last[0])}</div>" if last else ""
    return f"<div class=again><p>{label('whatsnew')} {sentence(question['new'])}</p>{spoken}</div>"


def _is_brief(details: str) -> bool:
    text = re.sub(r"<[^>]+>", " ", details)
    return bool(details) and not re.search(r"<(table|img|audio|pre)\b", details) and len(text.split()) <= BRIEF


def _mark(text: str) -> str:
    """A label is held to one line by the style, and says the rest when pointed at."""
    return f'<span title="{esc(text)}">{inline(text)}</span>'


MOST_OF_A_LABEL = 40  # letters


def _facts(drawn: Json, subject: Json, question: Json) -> str:
    """What one may want to know and never needs to answer. The script adds whether the session still listens."""
    out = ""
    if question["asked_by"]:
        out += f"<h2>{label('asker')}</h2><p class=asker data-who='{esc(question['asked_by'])}'>"
        out += f"{esc(question['asked_by'])} <span class=hears></span></p>"
    named = (drawn["title"], subject["title"], question.get("request", ""))
    # A whole sentence is no label: cut to one line it says nothing.
    marks = dict.fromkeys(text for text in named if text and len(text) <= MOST_OF_A_LABEL)
    out += f"<h2>{label('labels')}</h2><p class=marks>{''.join(_mark(text) for text in marks)}</p>"
    if found := [(n, piece) for n, piece in drawn.get("reading", {}).items() if _rests_on(piece, question["id"])]:
        links = "".join(f"<li><a href='#q{_piece_id(drawn, n)}'>{n}. {inline(p['title'])}</a></li>" for n, p in found)
        out += f"<h2>{label('reading')}</h2><ul>{links}</ul>"
    # Only their own words recall something; the letter or the name of an option does not.
    if (last := subject["last"]) and last["own"]:
        said = f"\u201c{esc(last['said'])}\u201d"
        out += f"<h2>{label('before')}</h2><p>{said} <small>{esc(last['id'])}, {esc(last['on'])}</small></p>"
    for name, entries in (
        ("related", [_related(drawn, other) for other in question["related"]]),
        ("sources", [_source(drawn, question, i) for i in range(len(question["evidence"]))]),
    ):
        out += f"<h2>{label(name)}</h2><ul>{''.join(f'<li>{one}</li>' for one in entries)}</ul>" if entries else ""
    return out


_ATTRIBUTES = {"more": "data-kind=more data-said='show me more'", "later": "data-kind=later data-said='not now'"}


def _advised(advice: Json) -> str:
    return label("unsure" if advice["sure"] == "leaning" else "advised")


def _result(drawn: Json, question: Json) -> str:
    """What a session showed for the answer before: it belongs to the question that comes back."""
    receipt = question.get("receipt") or {}
    if not receipt.get("show"):
        return ""
    at = f"/{quote(drawn['desk'])}/" if drawn.get("desk") else ""
    where = f"{at}result?id={esc(question['id'])}&amp;at={esc(quote(receipt['at']))}"
    if PurePath(receipt["show"]).suffix.lower() in (".png", ".gif", ".jpg", ".webp"):
        image = f'<img data-src="{where}" alt="The result for {esc(question["id"])}">'
        return f'<div class=pic><button type=button class=zoom aria-label="Enlarge the result">{image}</button></div>'
    return f'<p><a class=q target=_blank href="{where}">{label("result")}</a></p>'


def _day(at: str) -> str:
    """The day and the hour of an answer, on the person's own clock."""
    return f"{datetime.fromisoformat(at).astimezone():%Y-%m-%d %H:%M}"


def _spoken(given: Json) -> str:
    said = f"<p class=chose>{esc(given['said'])}</p>" if given["said"] else ""
    return f"{said}<p class=words>{esc(given['words'])}</p>" if given["words"] else said


def _reasons() -> str:
    """One press says both that no option fits and why."""
    return "".join(
        button(
            name,
            "choose",
            f'data-kind=none data-said="none of these ({esc(reason)})" data-why="{esc(reason)}"',
            key="" if i else "0",
        )
        for i, (name, reason) in enumerate(REASONS)
    )


def _explains(drawn: Json, question: Json) -> str:
    """What has to be understood before choosing: read down, then choose."""
    parts = "".join(
        f"<div class=part><h2>{inline(part['title'])}</h2>{paragraphs(part['words'])}"
        f"<div class=drawn>{''.join(picture(drawn, name, question['switch']) for name in part['pictures'])}</div></div>"
        for part in question["explains"]
    )
    return f"<div class=explains>{parts}</div>" if parts else ""


def _switch(question: Json) -> str:
    if not question["switch"]:
        return ""
    buttons = "".join(
        f'<button type=button class=view aria-pressed="{str(i == 0).lower()}" '
        f'data-show="{esc(view)}">{esc(view)}</button>'
        for i, view in enumerate(question["switch"])
    )
    return f"<div class=switch role=group aria-label='Screen size'>Screen: {buttons}</div>"


def _options(drawn: Json, question: Json) -> str:
    """The options as columns. With pictures in them, what is shown beside is one more column with nothing
    to choose; else it stands above."""
    options, switch = question["options"], question["switch"]
    pictured = any(option["picture"] for option in options)
    fuller = _fuller(question)
    cards = "".join(
        f"<article><h2>{inline(option['label'])}</h2>"
        f"{picture(drawn, option['picture'], switch) if pictured else '<span></span>'}"
        f"<p>{fuller.get(option['key'], '')}{sentence(option['differs'])}</p>"
        + button(
            "choose",
            "choose",
            f'data-kind=option data-option="{esc(option["key"])}" data-said="{esc(option["label"])}"{_needs(option)}',
            key=str(i),
            of=esc(option["label"]),
        )
        + "</article>"
        for i, option in enumerate(options, 1)
    )
    shown = question["show"]
    if not pictured:
        above = _shown(drawn, shown, switch)
        beside = ""
    else:
        above = ""
        beside = "".join(
            f"<article class=ref><h2>{inline(_heading(drawn, n, several=len(shown) > 1))}</h2>"
            f"{picture(drawn, n, switch)}<span></span><span></span></article>"
            for n in shown
        )
    above = _compare(drawn, question) + above
    cards, columns = beside + cards, len(options) + (len(shown) if pictured else 0)
    kind = f"options {_shape(drawn, options)}".strip()
    return f"{above}<div class='{kind}' style='--n:{columns}'>{cards}</div>" if cards else above


def _shown(drawn: Json, names: Sequence[str], switch: Sequence[str]) -> str:
    """The pictures and sounds above the choices. Several are numbered, each in a box with its name; sounds
    stand side by side, so that the choices are not pushed far down."""
    if len(names) < 2:
        return "".join(f"<div class=today>{picture(drawn, n, switch, caption=True)}</div>" for n in names)
    units = "".join(
        _unit(
            i,
            _caption(drawn, name),
            f"<div class=today>{picture(drawn, name, switch)}</div>",
        )
        for i, name in enumerate(names, 1)
    )
    found = (drawn["pictures"].get(name, {}).get("views", {}).values() for name in names)
    sounds = all(is_sound(file["file"]) for views in found for file in views)
    return f"<div class='units{' sounds' if sounds else ''}'>{units}</div>"


def _caption(drawn: Json, name: str) -> str:
    """What a picture is called where it is one of several: its caption, else what it says it shows."""
    found = drawn["pictures"].get(name, {})
    return found.get("caption") or found.get("alt", "")


def _heading(drawn: Json, name: str, *, several: bool) -> str:
    """Over a picture that stands beside the options. "Today" over each of several would tell none apart."""
    return drawn["pictures"].get(name, {}).get("heading") or (several and _caption(drawn, name)) or "Today"


def _rows(question: Json) -> list[Json]:
    """The rows of the table that compares the options; not a row of the pictures that their cards show."""
    own = {option["picture"] for option in question["options"]}
    return [row for row in question["rows"] if row["kind"] != "pictures" or not own.issuperset(row["cells"])]


def _fuller(question: Json) -> dict[str, str]:
    """The longer name of an option, for its card, where it says more than the card and the question do. A table
    of the options has the names at its head."""
    if _rows(question):
        return {}
    above = f"{question['short']} {question['about']}"
    return {
        o["key"]: f"<span class=fuller>{sentence(o['name'])}</span> "
        for o in question["options"]
        if not (_only_fills(o["name"], o["label"]) or _repeats(o["name"], f"{above} {o['label']} {o['differs']}"))
    }


def _about(question: Json, kind: str = "") -> str:
    """What is asked, where it says more than the title does."""
    return "" if _repeats(question["about"], question["short"]) else paragraphs(question["about"], kind)


def _needs(option: Json) -> str:
    """What the script has to know of an option that needs words."""
    if not option["say"]:
        return ""
    return f' data-say="{esc(option["say"])}"{" data-opens" if option["opens"] else ""}'


def _compare(drawn: Json, question: Json) -> str:
    """Each compared thing by name, now beside new, small: a click enlarges one."""
    groups = "".join(
        f"<div><h2>{inline(pair['name'])}</h2>"
        f"<div><h3>Now</h3>{picture(drawn, pair['now'], question['switch'])}</div>"
        f"<div><h3>New</h3>{picture(drawn, pair['new'], question['switch'])}</div></div>"
        for pair in question["compare"]
    )
    return f"<div class=compare>{groups}</div>" if groups else ""


def _table(head: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    top = "".join(f"<th scope=col>{inline(cell)}</th>" for cell in head)
    body = "".join("<tr>" + "".join(f"<td>{inline(cell)}</td>" for cell in row) + "</tr>" for row in rows)
    return f"<div class=wide><table><tr>{top}</tr>{body}</table></div>"


def _read_first(table: Json) -> str:
    """A table to be read before writing, as a numbered list: a column that says the same on every row, or
    only counts them, is left out."""
    rows = table["rows"]
    counted = [str(n) for n in range(1, len(rows) + 1)]
    columns = [[row[i] for row in rows] for i in range(len(table["head"]))]
    kept = [i for i, column in enumerate(columns) if len(set(column)) > 1 and column != counted]
    items = "".join("<li>" + ". ".join(inline(row[i]) for i in kept) + "</li>" for row in rows)
    return f"<h3>{inline(table['title'])}</h3><ol class=read>{items}</ol>"


def _details(drawn: Json, question: Json) -> str:
    """What goes beyond the form, and nothing that already stands above it: "" where nothing does."""
    needed = {option["opens"] for option in question["options"] if option["opens"]}
    out = "".join(_read_first(table) for table in question["tables"] if table["title"] in needed)
    out += paragraphs(_new_context(question))
    if rows := _rows(question):
        head = "".join(f"<th scope=col>{inline(option['name'])}</th>" for option in question["options"])
        body = "".join(
            f"<tr><th scope=row>{inline(row['label'])}</th>"
            + "".join(f"<td>{_cell(drawn, row, cell, question['switch'])}</td>" for cell in row["cells"])
            + "</tr>"
            for row in rows
        )
        out += f"<div class=wide><table><tr><td></td>{head}</tr>{body}</table></div>"
    several = len(question["figures"]) > 1
    for name in question["figures"]:
        figure = picture(drawn, name, question["switch"], caption=True)
        # one of several that has no caption is still told from the others
        if several and not drawn["pictures"].get(name, {}).get("caption"):
            figure += f"<p class=cap>{inline(_caption(drawn, name))}</p>"
        out += f"<div class=figure>{figure}</div>"
    for table in (table for table in question["tables"] if table["title"] not in needed):
        out += f"<h3>{inline(table['title'])}</h3>{_table(table['head'], table['rows'])}{paragraphs(table['note'])}"
    return out + _paths(_sounds(drawn, question))


def _sounds(drawn: Json, question: Json) -> list[str]:
    found = (drawn["pictures"][name]["views"].values() for name in question.get("media", ()))
    return [file["file"] for views in found for file in views if is_sound(file["file"])]


def _paths(files: Sequence[str]) -> str:
    """Where each sound lies, for a view of the page that cannot play it: folded away, since few need it."""
    found = "".join(f"<p class=path>Sound file: <code>{esc(file)}</code></p>" for file in files)
    return found and f"<details class=files><summary>Sound files</summary>{found}</details>"


def _unit(number: int, name: str, shown: str, below: str = "", after: str = "") -> str:
    """One piece of several in a box of its own: its number and name on top, then the piece, then what can be
    pressed on it. `number` is 0 for a piece that is alone, `after` a word that stands behind the name."""
    head = f"<b class=number>{number}</b> " if number else ""
    head += f"<b>{inline(name)}</b>" if name else ""
    head += f" <span class=cap>{esc(after)}</span>" if after else ""
    return f"<div class=unit>{f'<p class=name>{head}</p>' if head else ''}{shown}{below}</div>"


def _only_fills(name: str, label: str) -> bool:
    """ "Keep open" for "Keep": one word more, and nothing said with it."""
    said, known = (re.findall(r"[^\W_]+", part.lower()) for part in (name, label))
    return said[: len(known)] == known and len(said) <= len(known) + 1


def _repeats(text: str, above: str) -> bool:
    said, known = (set(re.findall(r"[^\W_]{2,}", part.lower())) for part in (text, above))
    return len(said & known) >= REPEATS * len(said)


def _new_context(question: Json) -> str:
    """Without the person's words that `take` noted there, where they stand as said before."""
    said = [re.sub(r"\s+", " ", one["words"]).strip() for one in question["said_before"]]
    parts = re.split(r"\n\s*\n", question["context"])
    return "\n\n".join(p for p in parts if not any(words and words in re.sub(r"\s+", " ", p) for words in said))


def _source(drawn: Json, question: Json, index: int) -> str:
    """What stands behind a question: a page opens over it, and one on another project's page is a way there."""
    text, ref = question["evidence"][index]["label"], question["evidence"][index]["ref"]
    if question["evidence"][index].get("file"):
        at = f"/{quote(drawn['desk'])}/" if drawn.get("desk") else ""
        return (
            f'<a class=source target=_blank href="{at}source?id={esc(question["id"])}&amp;n={index}" '
            f'title="{esc(ref)}">{esc(PurePath(ref).name if text == ref else text)}</a>'
        )
    if ELSEWHERE_RE.fullmatch(ref):
        return f'<a href="{esc(ref)}">{esc(text)}</a>'
    return f"<code>{esc(ref)}</code>" if text == ref else f"{esc(text)}: <code>{esc(ref)}</code>"


def _related(drawn: Json, other: Json) -> str:
    """Another question: a way to it where it stands on this page, else what it is called."""
    number, why = esc(other["id"]), f" ({inline(other['why'])})" if other["why"] else ""
    if found := drawn["questions"].get(other["id"]):
        return f"<a href='#q{esc(uid(drawn, other['id']))}'>{number}. {inline(found['short'])}</a>{why}"
    return f"{number}. {inline(other['title'])}{why}"


def _cell(drawn: Json, row: Json, cell: str, switch: Sequence[str]) -> str:
    if row["kind"] == "pictures" and cell and not cell.startswith("="):
        return picture(drawn, cell, switch, caption=True)
    return inline(cell.removeprefix("=") if row["kind"] == "pictures" else cell)


# ---------------------------------------------------------------- a page behind a question


def document(text: str, pictures: Mapping[str, str] = NO_PICTURES) -> str:
    """A Markdown page to read: headings, lists, tables and code. All of it is text, never a part of our page.
    `pictures`: the address of each picture that it may show, by the name the page gives it."""
    text = re.sub(r"\A---\n.*?\n---\n", "", text.replace("\r\n", "\n"), flags=re.DOTALL)
    out = ""
    for i, part in enumerate(re.split(r"^```[^\n]*\n(.*?)^```[^\S\n]*$", text, flags=re.DOTALL | re.MULTILINE)):
        if i % 2:
            out += f"<pre>{esc(part)}</pre>"
            continue
        for block in re.split(r"\n\s*\n|(?=^#{1,6} )|(?<=^)(?<=\n)(?=#{1,6} )", part, flags=re.MULTILINE):
            out += _block(block.strip("\n"), pictures)
    return out


PICTURE_ALONE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)[^)]*\)")


def _block(block: str, pictures: Mapping[str, str] = NO_PICTURES) -> str:
    head, _, rest = block.partition("\n")
    if found := re.match(r"(#{1,6}) +(.*)", head):
        level = min(len(found[1]) + 1, 4)
        return f"<h{level}>{inline(found[2])}</h{level}>{_block(rest, pictures) if rest.strip() else ''}"
    lines = block.split("\n")
    if block and all(PICTURE_ALONE_RE.fullmatch(line.strip()) for line in lines):
        shown = (PICTURE_ALONE_RE.fullmatch(line.strip()) for line in lines)
        return "".join(
            f'<figure><img src="{pictures[found[2]]}" alt="{esc(found[1])}"></figure>'
            for found in shown
            if found and found[2] in pictures
        )
    if len(lines) > 1 and lines[0].lstrip().startswith("|") and re.fullmatch(r"[\s|:-]+", lines[1]):
        rows = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in (lines[0], *lines[2:])]
        return _table(rows[0], rows[1:])
    return paragraphs(block)


# ---------------------------------------------------------------- a piece of reading

SURE_WORDS = {"sure": "Sure", "leaning": "Fairly sure", "guess": "A guess"}


def _piece_id(drawn: Json, number: str) -> str:
    return esc(uid(drawn, f"r-{number}"))


def _rests_on(piece: Json, decision: str) -> bool:
    return any(one["id"] == decision for one in piece["decisions"])


def _linked(drawn: Json, piece: Json) -> str:
    """The decisions and plans that rest on a piece; a decision that is on the page is a way to it."""
    out = []
    for one in piece["decisions"]:
        number, title = esc(one["id"]), inline(one["title"])
        if found := drawn["questions"].get(one["id"]):
            out.append(f"<a href='#q{esc(uid(drawn, one['id']))}'>{number}. {inline(found['short'])}</a>")
        else:
            out.append(f"Decision {number}{f': {title}' if title else ''}")
    out += [f"<code>{esc(name)}</code>" for name in piece["plans"]]
    return f"<h2>{label('related')}</h2><ul>{''.join(f'<li>{one}</li>' for one in out)}</ul>" if out else ""


def _piece_screen(drawn: Json, number: str, piece: Json) -> str:
    if piece.get("is_note"):
        return _note_screen(drawn, number, piece)
    pid = _piece_id(drawn, number)
    facts = [drawn["title"], *piece["labels"], piece["day"], piece["asked_by"], SURE_WORDS.get(piece["sure"], "")]
    marks = "".join(_mark(text) for text in dict.fromkeys(facts) if text)
    pictures = _piece_units(drawn, piece)
    desk = f"/{quote(drawn['desk'])}/" if drawn.get("desk") else ""
    whole = (
        f'<p><a class="source whole-page" target=_blank href="{desk}source?id=r-{esc(number)}" '
        f'title="{esc(piece["page"]["ref"])}">{sign("page")} {LABELS["page"].word}</a></p>'
        if piece["page"]
        else ""
    )
    text = f"<div class=full>{document(piece['text'])}</div>" if piece["text"] else ""
    mark = f"<p class=acts>{button('markread', 'markread')}</p>"
    about = paragraphs(piece["note"], " class=about")
    linking = "".join(
        f"<option value={esc(other)}>{esc(other)}. {esc(found['title'])}</option>"
        for other, found in drawn["reading"].items()
        if other != number
    )
    linking = linking and (
        f"<form class=link><label for='l{pid}'>{label('linkto')}</label><select id='l{pid}'>"
        f"<option value=''>Choose a piece</option>{linking}</select>"
        f"{button('linkto', 'dolink').replace('type=button', 'type=submit')}</form>"
    )
    out = (
        f"<section class='screen piece' id='q{pid}' data-id='{pid}' hidden><div class=body>"
        f"<h1 tabindex=-1><b class=number>Reading {esc(number)}</b> {inline(piece['title'])}</h1>"
        f"<p class=marks>{marks}</p>{about}"
        f"{f'<div class=today>{pictures}</div>' if pictures else ''}{whole}{mark}{_linked(drawn, piece)}"
        f"<div class=links></div>{linking}<div class=prompts></div>"
        f"{_ask(pid)}"
        f"{text}{mark if text else ''}</div></section>"
    )
    # A wikilink to a piece that is on the page is a way to it.
    return re.sub(
        r"<a class=wiki data-piece=(\d+)>",
        lambda m: f"<a class=wiki href='#q{_piece_id(drawn, m[1])}'>" if m[1] in drawn["reading"] else m[0],
        out,
    )


def _piece_units(drawn: Json, piece: Json) -> str:
    """Each picture and sound of a piece under its name, numbered where there are several, with what the person
    said of it."""
    refs = piece["pictures"]
    names = [drawn["pictures"][ref]["alt"] for ref in refs]
    # its place in the file, which a picture that is gone does not move
    numbers = [int(ref.rsplit("/", 1)[1]) + 1 for ref in refs]
    verdicts = _verdicts(piece.get("in_file", ()), names)
    several = len(refs) > 1
    # names that a session numbered itself, "2 Seed roll", are not numbered twice
    numbered = several and all(re.match(rf"{n}\b", name) for n, name in zip(numbers, names, strict=True))
    out = ""
    for ref, number, name in zip(refs, numbers, names, strict=True):
        verdict = verdicts.get(name, "")
        said = re.sub(rf"^{number}\b[.):]?\s*", "", name) if numbered else name
        if said == picture_name(piece["title"]):  # a record of an older version: the title says nothing here
            said = ""
        shown = picture(drawn, ref)
        place = number if several else 0
        out += _unit(place, said, shown, after=verdict) if place or said or verdict else shown
    return f"<div class=units>{out}</div>" if several else out


def _verdicts(said: Sequence[Json], names: Sequence[str]) -> dict[str, str]:
    """Which parts the person accepted and which not, by name, from their words in a piece's file. The last word
    on a part counts. A name holds commas itself, so a line is read name by name."""
    known = sorted(filter(None, names), key=len, reverse=True)
    found: dict[str, str] = {}
    for one in said:
        # as one line, since a formatter may have wrapped it
        parts = re.split(r"\b(Accept|Rework|Not marked): ", " ".join(one["words"].split()))
        for word, line in zip(parts[1::2], parts[2::2], strict=True):
            named = _read_names(picture_name(line), known)
            if word != "Not marked":
                found |= dict.fromkeys(named, word)
    return found


def _read_names(line: str, known: Sequence[str]) -> list[str]:
    """The names that a line begins with, one after another."""
    found: list[str] = []
    while name := next((n for n in known if re.match(rf"{re.escape(n)}(?=, | |$)", line)), ""):
        found.append(name)
        line = line[len(name) + 2 :]
    return found


def _ask(pid: str) -> str:
    """What can be sent on something to read: "tell me more", or words."""
    return (
        f"<div class=answers>{button('more', 'choose', _ATTRIBUTES['more'])}"
        f"<form class=own><label for='w{pid}'>{label('prompt')}</label>"
        f"<textarea class=draft id='w{pid}' rows=2 placeholder=' '></textarea>"
        f"{button('sendwords', 'answer').replace('type=button', 'type=submit')}</form></div>"
    )


def _note_screen(drawn: Json, number: str, piece: Json) -> str:
    """A note: its `## In short` is what is read, and the rest of it opens below."""
    pid = _piece_id(drawn, number)
    shown = {ref: address(drawn, name, "") for ref, name in piece["shown_pictures"].items()}
    facts = [piece["name"], *piece["labels"], piece["day"]]
    marks = "".join(_mark(text) for text in dict.fromkeys(facts) if text)
    mark = f"<p class=acts>{button('markread', 'markread')}</p>"
    rest = piece["text"] and (
        f"<details class=rest><summary>The whole note</summary>"
        f"<div class=full>{document(piece['text'], shown)}</div>{mark}</details>"
    )
    out = (
        f"<section class='screen piece note' id='q{pid}' data-id='{pid}' hidden><div class=body>"
        f"<h1 tabindex=-1>{inline(piece['title'])}</h1><p class=marks>{marks}</p>"
        f"<div class=short>{document(piece['note'], shown)}</div>{mark}"
        f"<div class=links></div><div class=prompts></div>{_ask(pid)}{rest}</div></section>"
    )
    return re.sub(
        r"<a class=wiki data-note=([\w.-]+)>",
        lambda m: f"<a class=wiki href='#q{_piece_id(drawn, m[1])}'>",
        out,
    )


def _piece_item(drawn: Json, repo: str, number: str, piece: Json) -> Json:
    name = piece.get("name") or f"reading {number}"
    found = [name, *piece.get("aliases", ()), piece["title"], piece["note"], repo, *piece["labels"]]
    found += [piece["day"], piece["asked_by"], piece["text"]]
    return {
        "id": uid(drawn, f"r-{number}"),
        "short": piece["title"],
        "sign": "unread" if piece["unread"] else "reading",
        "piece": True,
        "unread": piece["unread"],
        "mark": piece["mark"],
        "find": " ".join(found).casefold(),
        "labels": {
            "repo": repo,
            "feature": piece["labels"][0] if piece["labels"] else "",
            "session": piece["asked_by"],
            "day": piece["day"],
        },
    }


# ---------------------------------------------------------------- the whole page


def _repo(drawn: Json) -> str:
    return f"{SIGNS['office']} {drawn['title']}" if drawn.get("first") else str(drawn["title"])


def items(drawn: Json) -> list[Json]:
    """What the script lists of one desk: a line for each item, and the labels it can be grouped by."""
    out: list[Json] = []
    repo = _repo(drawn)
    for subject in drawn["subjects"]:
        for number in (*subject["questions"], *subject["later"]):
            if question := drawn["questions"].get(number):
                labels = {
                    "repo": repo,
                    "feature": question["topic"] if subject["topic"] == "singles" else subject["title"],
                    "request": question.get("request", ""),
                    "session": question["asked_by"],
                    "day": question.get("asked", ""),
                }
                out.append(
                    {
                        "id": uid(drawn, number),
                        "short": question["short"],
                        "sign": f"row-{_held(question)}",
                        "kind": _held(question),
                        "blocks": bool(question["holds_up"]),
                        "labels": labels,
                    }
                )
    out += (
        {
            "id": uid(drawn, sight["id"]),
            "short": sight["title"],
            "sign": f"row-{_kind(sight)}",
            "kind": _kind(sight),
            "find": " ".join([sight["title"], sight["note"], sight.get("text") or "", repo]).casefold(),
            "sight": True,
            "labels": {"repo": repo, "feature": sight["topic"], "session": sight["by"], "day": sight["at"][:10]},
        }
        for sight in drawn["sights"]
        if not _kept_as_a_piece(drawn, sight)
    )
    out += (_piece_item(drawn, repo, number, piece) for number, piece in drawn.get("reading", {}).items())
    return out


def _held(question: Json) -> str:
    """As its sender says it. The page moves it to "start" where the session that asked has ended."""
    return "stopped" if question["holds_up"] else "start"


def _kept_as_a_piece(drawn: Json, sight: Json) -> bool:
    """What was only to read and is on the page as a piece of reading now is listed once."""
    piece = sight.get("piece")
    return bool(piece) and _kind(sight) == "read" and PurePath(piece).stem in drawn.get("reading", {})


def _kind(sight: Json) -> str:
    """What a shown thing asks of them: to accept or rework it ("keep" in the code), or only to read it."""
    return "read" if sight.get("stands") == "to-read" else "keep"


def _sight(drawn: Json, sight: Json) -> str:
    sid = esc(uid(drawn, sight["id"]))
    source = f"{'/' + quote(drawn['desk']) + '/' if drawn.get('desk') else ''}sight?id={esc(sight['id'])}"
    parts = sight.get("parts") or ()
    marked = decidable(parts, sight.get("compared") or ())
    yes, no = _stands_of(sight).buttons
    # What the person reads back once pressed, where the page's own word for it would not say which version stays.
    said = {kind: f"data-said='{esc(CHOSE[kind])}'" if yes == "keep" else "" for kind in ("fine", "wrong")}
    pictures = ""
    several = len(sight["files"]) > 1
    for i, file in enumerate(sight["files"]):
        shown = (
            f'<div class=sound>{button("hear", "hear")}<audio controls preload=metadata src="{source}&amp;n={i}" '
            f'aria-label="{esc(sight["title"])}"></audio></div>'
            if is_sound(file)
            else '<figure><button type=button class=zoom aria-label="Enlarge">'
            f'<img loading=lazy src="{source}&amp;n={i}" alt="{esc(sight["title"])}"></button></figure>'
        )
        below = _marks(i + 1, parts[i]) if i + 1 in marked else ""
        pictures += _unit(i + 1 if several else 0, parts[i] if parts else "", shown, below)
    # One piece: a press is the answer. Several: marks, and one button that sends what stands above it.
    if marked:
        stays = "stays" if sight.get("stands") in ("in-use", "not-yet") else "not marked"
        ends = _will("sendpieces", f" data-stays='{stays}'", "submit")
    else:
        ends = (
            f"<p class=acts>{button(yes, 'fine', said['fine'])}{button(no, 'bad', said['wrong'])}"
            f"{button('sendwords', 'submit').replace('type=button', 'type=submit')}</p>"
        )
    return (
        f"<section class='screen sight' id='q{sid}' data-id='{sid}' hidden><div class=body>"
        f"<h1 tabindex=-1>{label('reading' if _kind(sight) == 'read' else 'row-keep')} {inline(sight['title'])}</h1>"
        f"{_stands(sight)}{paragraphs(sight['note'])}"
        f"{pictures and f'<div class=pic>{pictures}</div>'}{_paths([f for f in sight['files'] if is_sound(f)])}"
        f"{document(sight.get('text') or '')}"
        f"{_said_on(sight)}<p class=now aria-live=polite></p>"
        f"<form class=tell><label for='w{sid}'>{label('reply')}</label>"
        f"<textarea class=draft id='w{sid}' rows=3></textarea><p class=prompt hidden></p>"
        f"{ends}</form></div></section>"
    )


def _stands_of(sight: Json) -> Stands:
    return STANDS.get(sight.get("stands", ""), STANDS[""])


def _stands(sight: Json) -> str:
    """Where the shown thing is, and what silence and each answer do, before anything else of it."""
    found = _stands_of(sight)
    state = found.state.format(where=(sight.get("where") or "").rstrip(". "))
    yes, no = (LABELS[name].word for name in found.buttons)
    answers = (("No answer", found.silence), (yes, found.yes), (no, found.no))
    then = " ".join(f"<b>{name}:</b> {esc(what)}" for name, what in answers)
    return f"<div class=stands><p><b>{inline(state)}</b></p><p>{then}</p></div>"


def _marks(number: int, name: str) -> str:
    """Accept and Rework for one part of a shown thing, where there is something to tell apart."""
    marks = "".join(
        button(word, "mark", f"data-mark={mark} aria-pressed=false", of=esc(name))
        for word, mark in (("keep", "+"), ("change", "-"))
    )
    return f"<p class=part data-part={number} data-name='{esc(name)}'>{marks}</p>"


def _will(name: str, attributes: str = "", kind: str = "button") -> str:
    """The end of a form where presses only pick: what will be sent, a line for each item, and the one button
    that sends it."""
    pressed = button(name, f"{name} sends").replace("type=button", f"type={kind}")
    return (
        f"<div class=will{attributes}><p class=head></p><ul></ul>"
        f"<p class=acts>{pressed}<span class=differs></span></p></div>"
    )


def _said_on(sight: Json) -> str:
    """What the person said on a shown thing before, under it, and the name of the file that keeps it."""
    said = "".join(f"<p><small>{esc(_day(one['at']))}</small></p>{_spoken(one)}" for one in sight.get("said", ()))
    if not said:
        return ""
    piece = sight.get("piece")
    kept = f"<p class=kept>Kept as <b>reading {esc(PurePath(piece).stem)}</b></p>" if piece else ""
    return f"<div class=before><p>{label('before')}</p>{said}{kept}</div>"


def together(drawn: Json) -> list[Json]:
    """The screens of several questions that one desk has, of like ones and of rounds: the key of each, and
    what stands on it."""
    like = [
        {
            "key": f"g{uid(drawn, subject['topic'])}",
            "title": subject["title"],
            "ids": [uid(drawn, number) for number in subject["together"]],
        }
        for subject in drawn["subjects"]
        if subject.get("together")  # not in a file that was written before there were such screens
    ]
    rounds = [
        {
            "key": f"g{uid(drawn, one['key'])}",
            "title": one["title"],
            "ids": [uid(drawn, number) for number in one["questions"]],
            "round": True,
        }
        for one in drawn.get("rounds", ())
    ]
    return like + rounds


def _way(attributes: str, text: str, then: str, shown: str = "") -> str:
    """One answer to a line of a round, its picture above it and what a press on it sets going under it."""
    pressed = f"<button type=button class=give aria-pressed=false {attributes}>{text}</button>"
    return f"<div class=way>{shown}{pressed}<small>{then}</small></div>"


def _round_line(drawn: Json, number: str) -> str:
    """One question of a round: all that it takes to answer it, and nothing picked."""
    question = drawn["questions"][number]
    line, advice = esc(uid(drawn, number)), question["advice"]
    chosen = next((option for option in question["options"] if option["key"] == advice["option"]), None)
    if chosen:
        advised = f"{_advised(advice)} <b>{inline(chosen['label'])}.</b> {sentence(advice['why'])}"
    else:
        advised = f"{label('taste')} {sentence(advice['why'])}"
    ways = "".join(
        _way(
            f'data-kind=option data-option="{esc(option["key"])}" data-said="{esc(option["label"])}"{_needs(option)}',
            inline(option["label"]),
            sentence(option["differs"]),
            picture(drawn, option["picture"], question["switch"]) if option["picture"] else "",
        )
        for option in question["options"]
    )
    # The answers in one row, and what is no answer in a row of its own below them.
    other = _way(_ATTRIBUTES["later"], f"{sign('later')} {LABELS['later'].word}", "It comes back when it has changed.")
    other += _way(_ATTRIBUTES["more"], f"{sign('more')} {LABELS['more'].word}", "An agent finds out more first.")
    looks = ("show", "compare", "figures", "explains", "switch", "tables")
    more = any(question[name] for name in looks) or bool(_rows(question))
    pictured = any(option["picture"] for option in question["options"])
    shape = f" pictured {_shape(drawn, question['options'])}".rstrip() if pictured else ""
    seen = f"<p><a class=whole href='#q{line}'>There is more to look at: open it.</a></p>" if more else ""
    how, why = question["undo"]["how"], question["undo"]["why"]
    hard = f"<p class=holds>{label('undone')} {sentence(UNDO_WORDS.get(how, how))} {sentence(why)}</p>"
    marks = [esc(text) for text in (drawn["title"], question["topic"]) if text]
    marks += [f"Page: {_source(drawn, question, i)}" for i in range(len(question["evidence"]))]
    marks.append(
        f"<a class=whole href='#q{line}' title='{esc(LABELS['whole'].full)}'>{LABELS['whole'].word} by itself</a>"
        " (also: an option is missing, or it is put wrong)"
    )
    grave = f' data-hard="{esc(why)}"' if how == "hard" else ""
    return (
        f'<li data-line="{line}" data-to="{esc(question["to"])}" data-short="{esc(question["short"])}"{grave}>'
        f"<h2><b class=number>{esc(number)}</b> {inline(question['short'])}</h2>"
        f"{_about(question)}{paragraphs(question['context'])}{seen}"
        f"<p class=advice>{advised}</p>{hard if how == 'hard' else ''}"
        f"<div class='ways{shape}' role=group aria-label='Answer to {esc(number)}'>{ways}</div>"
        f"<div class=ways role=group aria-label='Or, on {esc(number)}'>{other}</div>"
        f"<textarea class=draft rows=1 aria-label='Your words on {esc(number)}' "
        f"placeholder='{LABELS['words'].word}: alone, or with a choice'></textarea>"
        "<p class=prompt role=status hidden></p>"
        f"<p class=stakes>{label('otherwise')} {sentence(question['otherwise'])}</p>"
        f"<p class=marks>{' &middot; '.join(marks)}</p></li>"
    )


def _round_screen(drawn: Json, one: Json) -> str:
    """A few questions on one page, and one Send for those that are answered."""
    key = esc(f"g{uid(drawn, one['key'])}")
    lines = "".join(_round_line(drawn, number) for number in one["questions"])
    return (
        f'<section class="screen together round" id="{key}" data-group="{key}" hidden><div class=body>'
        f"<h1 tabindex=-1>{inline(one['title'])}</h1>"
        "<p class=about><span class=count></span> Nothing is picked for you. Send takes what you have answered, "
        f"and the rest stays.</p><ul class=round-items>{lines}</ul>"
        f"{_will('sendround')}</div></section>"
    )


def _together_screen(drawn: Json, subject: Json) -> str:
    """Like questions of a subject, a line each: the question, why its advice, and its options to press."""
    lines = ""
    for number in subject["together"]:
        question = drawn["questions"][number]
        line, advice = esc(uid(drawn, number)), question["advice"]
        holds = "".join(f"<p class=holds>{label('blocks')} {sentence(held)}</p>" for held in question["holds_up"])
        unsure = f"{label('unsure')} " if advice["sure"] == "leaning" else ""
        picks = "".join(
            f'<button type=button class=pick data-option="{esc(option["key"])}" data-said="{esc(option["label"])}" '
            f'aria-pressed="{str(option["key"] == advice["option"]).lower()}" title="{esc(option["differs"])}">'
            f"{sign('advised') if option['key'] == advice['option'] else ''}{inline(option['label'])}"
            f"{'<span class=sr> advised</span>' if option['key'] == advice['option'] else ''}</button>"
            for option in question["options"]
        )
        lines += (
            f'<li data-line="{line}" data-advised="{esc(advice["option"])}" data-short="{esc(question["short"])}">'
            f"<b class=number>{esc(number)}</b>"
            f"<div><b>{inline(question['short'])}</b>"
            f"<p>{unsure}{sentence(advice['why'])}</p>{holds}</div>"
            f"<div class=picks role=group aria-label='Answer to {esc(number)}'>{picks}</div>"
            f"<a class=whole href='#q{line}' title='{esc(LABELS['whole'].full)}'>{LABELS['whole'].word}"
            f"<span class=sr> {esc(number)}</span></a></li>"
        )
    key = esc(f"g{uid(drawn, subject['topic'])}")
    return (
        f'<section class="screen together" id="{key}" data-group="{key}" hidden><div class=body>'
        f"<h1 tabindex=-1>{inline(subject['title'])}</h1>"
        "<p class=about><span class=count></span> The advised answer is picked on each line; press another "
        f"to change it.</p><ul class=alike>{lines}</ul>"
        f"{_will('sendall')}</div></section>"
    )


PLACES = ("inbox", "outbox", "later", "archive", "reading")
AXES = {"repo": "Repo", "feature": "Feature", "request": "Request", "session": "Session", "day": "Day"}


def _top() -> str:
    tabs = "".join(
        f"<button type=button class=place data-place={name} title='{esc(LABELS[name].full)}'>"
        f"{sign(name)} {LABELS[name].word} <b></b></button>"
        for name in PLACES
    )
    axes = "".join(f"<option value={name}>{word}</option>" for name, word in AXES.items())
    group = f"<label class=axis>{label('group')}<select id=axis>{axes}</select></label>"
    return f"<header id=top><b class=brand>Crowley</b><nav class=places aria-label=Places>{tabs}</nav>{group}</header>"


MAIN = (
    f"<p>{button('back', 'tolist')}</p><p class=away role=status hidden></p>"
    f"<p id=went hidden><span class=said role=status></span><span class=voice id=aside></span>"
    f"{button('undo', 'undo', key='U')}</p>"
)
OTHERS = (
    "<section class=screen id=entry hidden><div class=body><ul id=after></ul></div></section>"
    f"<section class=screen id=news hidden><div class=body><h1 tabindex=-1>{sign('news')} Since you left</h1>"
    "<p class=when></p><div class=times></div>"
    f"<p>{button('seen', 'seen')}</p></div></section>"
    f"<section class=screen id=finished hidden><div class=body><h1 tabindex=-1>{sign('finished')} Finished plans</h1>"
    f"<p class=when></p><p>{button('accept', 'accept')}</p>"
    "<div class=times></div></div></section>"
    "<section class=screen id=empty hidden><div class=body><h1 tabindex=-1></h1>"
    "<p id=coming hidden></p></div></section>"
)


def _document(title: str, body: str) -> str:
    return (
        "<!doctype html><html lang=en><head><meta charset=utf-8>"
        "<meta name=viewport content='width=device-width,initial-scale=1'>"
        f"<meta name=color-scheme content=dark><title>{esc(title)}</title>"
        f"<link rel=stylesheet href=/desk.css></head><body>{body}"
        "<script src=/desk_logic.js></script><script src=/desk.js></script></body></html>"
    )


def alone(title: str, body: str) -> str:
    """A page behind a question by itself, for a tab of its own; the script takes its article out."""
    return (
        "<!doctype html><html lang=en><head><meta charset=utf-8><meta name=color-scheme content=dark>"
        f"<title>{esc(title)}</title><link rel=stylesheet href=/desk.css></head><body class=alone>"
        f"<article>{body}</article></body></html>"
    )


def _data(name: str, data: object) -> str:
    """Something for the script to read, and nothing that runs."""
    text = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    return f"<script type=application/json id={name}>{text}</script>"


def page(desks: Sequence[Json], here: str = "", status: Json | None = None) -> str:
    """The whole page over these desks. `here` is the desk whose address was opened: an old address names a
    question by its number alone. `status` is what the listener would say now: with it the first list is right,
    where one drawn before the first answer came showed what had long been answered."""
    screens, listed, alike, unready = "", [], [], []
    for drawn in sorted(desks, key=lambda one: (not one.get("first"), str(one["title"]).casefold())):
        listed += items(drawn)
        alike += together(drawn)
        for subject in drawn["subjects"]:
            screens += _together_screen(drawn, subject) if subject.get("together") else ""
            numbers = [n for n in (*subject["questions"], *subject["later"]) if n in drawn["questions"]]
            screens += "".join(question_screen(drawn, subject, drawn["questions"][number]) for number in numbers)
        screens += "".join(_round_screen(drawn, one) for one in drawn.get("rounds", ()))
        screens += "".join(_sight(drawn, sight) for sight in drawn["sights"])
        screens += "".join(_piece_screen(drawn, n, piece) for n, piece in drawn.get("reading", {}).items())
        if drawn["not_shown"]:
            unready.append(f"{drawn['title']}: {drawn['not_shown']} not ready to be asked yet")
    data = _data("words", for_script()) + _data("voice", desk_voice.lines()) + _data("items", listed)
    data += _data("here", here) + _data("status", status) + _data("together", alike)
    data += _data("repos", {drawn.get("desk", ""): _repo(drawn) for drawn in desks})
    foot = f"<p class=other>{esc('; '.join(unready))}</p>" if unready else ""
    greets = "<p class=voice id=greets hidden></p>"
    find = LABELS["find"]
    search = f"<input type=search id=find aria-label='{esc(find.full)}' placeholder='{find.word}' hidden>"
    return _document(
        "Crowley",
        f"{_top()}<div class=cols><nav id=list aria-label=Items>{greets}{button('new', 'fresh', 'hidden')}"
        f"{search}<div id=rows></div>{foot}</nav><main>{MAIN}{screens}{OTHERS}</main></div>"
        f"<dialog id=big>{button('close', 'close')}<img alt=''></dialog>"
        f"<dialog id=behind>{button('close', 'close')}<article></article></dialog>{data}",
    )


def project_page(drawn: Json) -> str:
    """The page of one project alone."""
    return page([drawn], drawn.get("desk", ""))
