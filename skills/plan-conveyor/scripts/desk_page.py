"""The desk's pages as HTML, drawn from `screens.json` alone: the start page with every project, and a
project's page with a screen for each question. Only drawing: which questions may be shown, what may be
answered and how long a text may be is settled in `desk.py`. The script is `desk.js`, the style `desk.css`.
"""

from __future__ import annotations

import html
import re
from collections.abc import Sequence
from pathlib import PurePath
from typing import Any
from urllib.parse import quote

from decisions import ELSEWHERE_RE

ADVICE = {"sure": "Advice, sure", "leaning": "Advice, not sure"}
UNDO_WORDS = {"easy": "easily", "some work": "with some work", "hard": "hardly"}
# What is wrong with all the options, as a person sees it and as the agent reads it.
REASONS = (
    ("An option is missing", "an option is missing"),
    ("It starts from something wrong", "the question is wrong"),
    ("I need more to go on", "more has to be known first"),
)
PICTURE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")

Json = dict[str, Any]


def esc(text: str) -> str:
    return html.escape(text)


def inline(text: str) -> str:
    """**Bold**, `code`, and a link shown as its words. Everything else is text."""
    out = esc(PICTURE_RE.sub("", text))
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


def address(name: str, view: str, kind: str = "") -> str:
    """Where the listener gives a picture out: by its name in `screens.json`, never by a path. `kind` is
    "moving" or "small" for another file of the same picture."""
    of = f"&amp;kind={kind}" if kind else ""
    return f"picture?name={quote(name, safe='')}&amp;view={quote(view, safe='')}{of}"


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
            out += f'<audio{attrs} controls preload=metadata data-src="{address(name, view)}" '
            out += f'aria-label="{esc(found["alt"])}"></audio>'
            continue
        size = f' width="{file["width"]}" height="{file["height"]}"' if "width" in file else ""
        moves = f' data-moving="{address(name, view, "moving")}"' if file.get("moving") else ""
        play = "<button type=button class=play>Play</button>" if moves else ""
        image = f'<img data-src="{address(name, view)}"{moves} alt="{esc(found["alt"])}"{size}'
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


def question_screen(drawn: Json, subject: Json, question: Json, position: int, total: int) -> str:
    qid = esc(question["id"])
    kinds = question["may"]
    advice = question["advice"]
    options = question["options"]
    chosen = next((option for option in options if option["key"] == advice["option"]), None)
    holds = "".join(f"<p class=holds>{sentence(held)}</p>" for held in question["holds_up"])
    stakes = f"<b>If you say nothing:</b> {sentence(question['otherwise'])}"
    if question["undo"]["how"]:
        how = UNDO_WORDS.get(question["undo"]["how"], question["undo"]["how"])
        stakes += f" <b>Can be changed later:</b> {esc(how)}. {sentence(question['undo']['why'])}"
    advised = ""
    if chosen:
        sure = ADVICE.get(advice["sure"], "Advice")
        advised = f"<p class=advice><b>{sure}:</b> {inline(chosen['label'])}. {sentence(advice['why'])}</p>"
    elif options:
        advised = f"<p class=advice><b>Your taste.</b> {sentence(advice['why'])}</p>"
    before = question.get("said_before")
    said = f"<div class=before><p>What you said before:</p>{_spoken(before)}</div>" if before else ""
    none = (
        "<div class=why role=group aria-label='None of these, because'>"
        f"<span><kbd>0</kbd> None of these:</span>{_reasons()}</div>"
    )
    return (
        f'<section class="screen question" id="q{qid}" data-id="{qid}" data-to="{esc(question["to"])}" '
        f'data-set="{esc(subject["topic"])}" hidden>'
        "<nav class=where><a href='#'>All</a>"
        f"<span>{inline(subject['title'])}, {position} of {total}</span>"
        "<span><button type=button class=prev aria-label='Previous question'>&larr;</button> "
        "<button type=button class=next aria-label='Next question'>&rarr;</button></span></nav>"
        f"<h1 tabindex=-1><small>{qid}</small> {inline(question['short'])}</h1>"
        f"{holds}{paragraphs(question['about'], ' class=about')}{_explains(drawn, question)}"
        f"{_switch(question)}{_options(drawn, question)}{advised}"
        f"<p class=stakes>{stakes}</p>"
        "<p class=now aria-live=polite></p>"
        "<p class=back hidden><button type=button class=withdraw>Take it back</button></p>"
        f"<p class=prompt id='p{qid}' role=status hidden></p>{said}"
        f"<div class=answers>{none if 'none' in kinds else ''}"
        "<button type=button class=choose data-kind=later data-said='not now'><kbd>N</kbd> Not now</button>"
        "<button type=button class=choose data-kind=more data-said='show me more'>Ask for more</button>"
        "<button type=button class=details aria-expanded=false><kbd>M</kbd> Details</button>"
        f"<form class=own><label for='w{qid}'>Your words</label>"
        f"<textarea class=draft id='w{qid}' rows=8 aria-describedby='h{qid}'></textarea>"
        f"<button>Use my words</button><span class=hint id='h{qid}'>"
        "Words you type go with the option you choose. Ctrl+Enter sends them alone.</span></form>"
        "</div>"
        f"<div class=full hidden>{_details(drawn, question)}</div>"
        "</section>"
    )


def _spoken(given: Json) -> str:
    said = f"<p class=chose>{esc(given['said'])}</p>" if given["said"] else ""
    return f"{said}<p class=words>{esc(given['words'])}</p>" if given["words"] else said


def _reasons() -> str:
    """One press says both that no option fits and why."""
    return "".join(
        f'<button type=button class=choose data-kind=none data-said="none of these ({esc(reason)})" '
        f'data-why="{esc(reason)}">{esc(label)}</button>'
        for label, reason in REASONS
    )


def _explains(drawn: Json, question: Json) -> str:
    """What has to be understood before choosing: read down, then choose."""
    parts = "".join(
        f"<div class=part><h2>{inline(part['title'])}</h2>{paragraphs(part['words'])}"
        f"<div class=drawn>{''.join(picture(drawn, name, question['switch']) for name in part['pictures'])}</div></div>"
        for part in question["explains"]
    )
    return f"<div class=explains>{parts}</div><h2 class=pick>{inline(question['short'])}</h2>" if parts else ""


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
    cards = "".join(
        f"<article><h2>{inline(option['label'])}</h2>"
        f"{picture(drawn, option['picture'], switch) if pictured else '<span></span>'}"
        f"<p>{sentence(option['differs'])}</p>"
        f'<button type=button class=choose data-kind=option data-option="{esc(option["key"])}" '
        f'data-said="{esc(option["label"])}"{_needs(option)}>'
        f"<kbd>{i}</kbd> Choose<span class=sr>: {esc(option['label'])}</span></button></article>"
        for i, option in enumerate(options, 1)
    )
    shown = question["show"]
    if not pictured:
        above = "".join(f"<div class=today>{picture(drawn, n, switch, caption=True)}</div>" for n in shown)
        beside = ""
    else:
        above = ""
        beside = "".join(
            f"<article class=ref><h2>{inline(drawn['pictures'].get(n, {}).get('heading') or 'Today')}</h2>"
            f"{picture(drawn, n, switch)}<span></span><span></span></article>"
            for n in shown
        )
    above = _compare(drawn, question) + above
    cards, columns = beside + cards, len(options) + (len(shown) if pictured else 0)
    return f"{above}<div class=options style='--n:{columns}'>{cards}</div>" if cards else above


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
    needed = {option["opens"] for option in question["options"] if option["opens"]}
    out = "".join(_read_first(table) for table in question["tables"] if table["title"] in needed)
    out += f"<p><b>{inline(question['title'])}</b></p>{paragraphs(question['context'])}"
    if question["rows"]:
        head = "".join(f"<th scope=col>{inline(option['name'])}</th>" for option in question["options"])
        body = "".join(
            f"<tr><th scope=row>{inline(row['label'])}</th>"
            + "".join(f"<td>{_cell(drawn, row, cell)}</td>" for cell in row["cells"])
            + "</tr>"
            for row in question["rows"]
        )
        out += f"<div class=wide><table><tr><td></td>{head}</tr>{body}</table></div>"
    elif question["options"]:
        out += "<ul>" + "".join(f"<li>{inline(option['name'])}</li>" for option in question["options"]) + "</ul>"
    out += "".join(f"<div class=figure>{picture(drawn, name, caption=True)}</div>" for name in question["figures"])
    for table in (table for table in question["tables"] if table["title"] not in needed):
        out += f"<h3>{inline(table['title'])}</h3>{_table(table['head'], table['rows'])}{paragraphs(table['note'])}"
    if question["evidence"]:
        links = "".join(f"<li>{_source(e['label'], e['ref'])}</li>" for e in question["evidence"])
        out += f"<p><b>Behind it:</b></p><ul>{links}</ul>"
    if question["related"]:
        links = "".join(f"<li>{_related(drawn, other)}</li>" for other in question["related"])
        out += f"<p><b>Related:</b></p><ul>{links}</ul>"
    if question["asked_by"]:
        out += f"<p>Asked by {esc(question['asked_by'])}.</p>"
    return out


def _source(label: str, ref: str) -> str:
    """What stands behind a question; one on another project's page is a way there."""
    if ELSEWHERE_RE.fullmatch(ref):
        return f'<a href="{esc(ref)}">{esc(label)}</a>'
    return f"{esc(label)}: <code>{esc(ref)}</code>"


def _related(drawn: Json, other: Json) -> str:
    """Another question: a way to it where it stands on this page, else what it is called."""
    number, why = esc(other["id"]), f" ({inline(other['why'])})" if other["why"] else ""
    if found := drawn["questions"].get(other["id"]):
        return f"<a href='#q{number}'>{number}. {inline(found['short'])}</a>{why}"
    return f"{number}. {inline(other['title'])}{why}"


def _cell(drawn: Json, row: Json, cell: str) -> str:
    if row["kind"] == "pictures" and cell and not cell.startswith("="):
        return picture(drawn, cell, caption=True)
    return inline(cell.removeprefix("=") if row["kind"] == "pictures" else cell)


# ---------------------------------------------------------------- a project's first screen


def _entry(drawn: Json, question: Json, *, topic: bool = False) -> str:
    qid = esc(question["id"])
    about = f"<small>{esc(question['topic'])}:</small> " if topic and question["topic"] else ""
    if question["heap"] == "yes":
        advice = question["advice"]
        said = next((o["label"] for o in question["options"] if o["key"] == advice["option"]), "")
        return (
            f"<li class=yes data-id='{qid}'><a href='#q{qid}'><small>{qid}</small> {about}{sentence(question['will'])} "
            f"<span class=sure>{ADVICE.get(advice['sure'], 'Advice')}</span></a>"
            f'<span class=acts><button type=button class=yesone data-option="{esc(advice["option"])}" '
            f'data-said="{esc(said)}">Yes<span class=sr> to {qid}</span></button>'
            f"<button type=button class=leave aria-pressed=false>Leave out<span class=sr> {qid}</span></button>"
            "</span></li>"
        )
    held = "".join(f"<span class=holds>{sentence(held)}</span>" for held in question["holds_up"])
    return (
        f"<li data-id='{qid}'><a href='#q{qid}'>{_thumb(drawn, question)}"
        f"<span><small>{qid}</small> {about}{inline(question['short'])}{held}</span></a></li>"
    )


def _thumb(drawn: Json, question: Json) -> str:
    if question["heap"] != "eye":
        return ""
    compared = [pair["new"] for pair in question["compare"]]
    explained = [name for part in question["explains"] for name in part["pictures"]]
    named = [*compared, *(option["picture"] for option in question["options"]), *question["show"], *explained]
    for name in named:
        found = drawn["pictures"].get(name)
        if found and not is_sound(next(iter(found["views"].values()))["file"]):
            kind = "small" if found.get("small") else ""
            return f'<img class=thumb loading=lazy src="{address(name, next(iter(found["views"])), kind)}" alt="">'
    return ""


def _subject(drawn: Json, subject: Json) -> str:
    asked = [drawn["questions"][number] for number in subject["questions"]]
    last = subject["last"]
    back = ""
    if last:
        said = f"\u201c{esc(last['said'])}\u201d" if last["own"] else inline(last["said"])
        back = f"<p class=last>You said last: {said} <small>{esc(last['id'])}, {esc(last['on'])}</small></p>"
    entries = "".join(_entry(drawn, question, topic=subject["topic"] == "singles") for question in asked)
    several = sum(question["heap"] == "yes" for question in asked) > 1
    everything = "<button type=button class=yesall>Yes to all the probably yes</button>" if several else ""
    return (
        f'<section class=heap data-topic="{esc(subject["topic"])}">'
        f"<h2>{inline(subject['title'])} <span class=count></span>"
        "<button type=button class=putoff>Not now</button></h2>"
        f"{paragraphs(subject['intro'])}{back}<ul>{entries}</ul>"
        f"{everything}</section>"
    )


def _sight(sight: Json) -> str:
    sid = esc(sight["id"])
    pictures = "".join(
        f'<audio controls preload=metadata src="sight?id={sid}&amp;n={i}" aria-label="{esc(sight["title"])}"></audio>'
        if is_sound(file)
        else '<figure><button type=button class=zoom aria-label="Enlarge">'
        f'<img loading=lazy src="sight?id={sid}&amp;n={i}" alt="{esc(sight["title"])}"></button></figure>'
        for i, file in enumerate(sight["files"])
    )
    return (
        f"<li class=sight data-id='{sid}'><h3>{inline(sight['title'])}</h3>{paragraphs(sight['note'])}"
        f"<div class=pic>{pictures}</div><p class=acts><button type=button class=fine>Fine</button>"
        "<button type=button class=bad aria-expanded=false>Something is wrong</button></p>"
        f"<form class='tell bad-words' hidden><label for='w{sid}'>What is wrong?</label>"
        f"<textarea class=draft id='w{sid}' rows=4></textarea><button>Send</button></form></li>"
    )


def _home(drawn: Json) -> str:
    subjects = "".join(_subject(drawn, subject) for subject in drawn["subjects"] if subject["questions"])
    sights = "".join(_sight(sight) for sight in drawn["sights"])
    later = "".join(
        f"<li><a href='#q{esc(n)}'>{esc(n)}. {inline(drawn['questions'][n]['short'])}</a></li>"
        for subject in drawn["subjects"]
        for n in subject["later"]
        if n in drawn["questions"]
    )
    unready = (
        f"<p class=other>{drawn['not_shown']} more are not ready to be asked here yet.</p>"
        if drawn["not_shown"]
        else ""
    )
    return (
        "<section class=screen id=home>"
        f"<nav class=where><b>Crowley</b>{'' if drawn['private'] else '<a href=/>All projects</a>'}"
        f"<span>{esc(drawn['title'])}</span></nav>"
        "<h1 tabindex=-1><span id=waiting></span></h1><p><button type=button class=start>Start</button></p>"
        "<p id=coming hidden></p><p class=since hidden><a href='#now'></a></p><p class=away role=status hidden></p>"
        "<p id=changed hidden></p>"
        f"{subjects}"
        f"<section class=sights{'' if sights else ' hidden'}>"
        f"<h2>To look at, when you like</h2><ul>{sights}</ul></section>"
        "<details id=answered><summary></summary><ul></ul></details>"
        f"<details id=putoff{'' if later else ' hidden'}><summary>Put off</summary><ul>{later}</ul></details>"
        f"{unready}</section>"
    )


CHECK = (
    "<section class=screen id=check hidden><nav class=where><a href='#'>All</a></nav>"
    "<h1 tabindex=-1>Check your answers</h1><p class=away role=status hidden></p><ul id=answers></ul>"
    "<div class=bysending hidden><p><button type=button class=done>Done, send them</button></p>"
    "<p>They stay on this computer, for the sessions of this project.</p></div>"
    "<p class=allsent hidden>Sent. <a href='#now'>See what happens now</a></p>"
    "<div class=bycopy hidden><label for=message>The message</label><textarea id=message readonly rows=10></textarea>"
    "<p><button type=button class=copy>Copy the message</button></p><p>Paste it into the chat.</p></div></section>"
)
NOW = (
    "<section class=screen id=now hidden><nav class=where><a href='#'>All</a></nav><div id=onward></div>"
    "<h1 tabindex=-1 aria-live=polite></h1><p class=counts></p>"
    "<p><button type=button class=toask hidden>Show the question</button></p>"
    "<p class=away role=status hidden></p><ul id=after></ul></section>"
)
BAR = (
    "<footer id=bar><span id=count></span><span class=said role=status></span>"
    "<button type=button class=undo><kbd>U</kbd> Undo</button><button type=button class=fresh hidden></button>"
    "<a class=tonow href='#now' hidden></a><a class=tocheck href='#check'>Check</a>"
    "<button type=button class='done bysending' hidden>Done</button></footer>"
    "<dialog id=big><button type=button class=close>Close</button><img alt=''></dialog>"
)


def _document(title: str, body: str, *, script: bool) -> str:
    return (
        "<!doctype html><html lang=en><head><meta charset=utf-8>"
        "<meta name=viewport content='width=device-width,initial-scale=1'>"
        f"<meta name=color-scheme content=dark><title>{esc(title)}</title>"
        f"<link rel=stylesheet href=/desk.css></head><body>{body}"
        f"{'<script src=/desk.js></script>' if script else ''}</body></html>"
    )


def project_page(drawn: Json) -> str:
    """The whole page of one project, from what `screens.json` holds."""
    questions = drawn["questions"]
    screens = ""
    for subject in drawn["subjects"]:
        numbers = [n for n in (*subject["questions"], *subject["later"]) if n in questions]
        screens += "".join(
            question_screen(drawn, subject, questions[number], i, len(numbers)) for i, number in enumerate(numbers, 1)
        )
    return _document(
        f"Crowley: {drawn['title']}", f"<main>{_home(drawn)}{screens}{CHECK}{NOW}</main>{BAR}", script=True
    )


def start_page(desks: Sequence[tuple[str, Json]]) -> str:
    """Every project with what waits in it: its folder's name, and its `waiting.json`."""
    entries = "".join(
        f"<li><a href='/{quote(name)}/'><span><b>{esc(waiting['title'])}</b> {_waits(waiting)}</span></a></li>"
        for name, waiting in sorted(desks, key=_urgency)
    )
    shown = f"<ul>{entries}</ul>" if entries else "<p>No project has put anything here yet.</p>"
    top = "<nav class=where><b>Crowley</b></nav><h1>What waits for you</h1>"
    body = f"<main><section class='screen heap' id=home>{top}{shown}</section></main>"
    return _document("Crowley", body, script=False)


def _urgency(desk: tuple[str, Json]) -> tuple[bool, bool, bool, str]:
    subjects = desk[1]["subjects"]
    held, asked = (any(subject[name] for subject in subjects) for name in ("blocking", "questions"))
    return not desk[1].get("first"), not held, not asked, str(desk[1]["title"]).casefold()


def _waits(waiting: Json) -> str:
    count = sum(subject["questions"] for subject in waiting["subjects"])
    minutes = sum(subject["minutes"] for subject in waiting["subjects"])
    held = sum(subject["blocking"] for subject in waiting["subjects"])
    parts = [f"{count} question{'' if count == 1 else 's'}, about {minutes} min" if count else "nothing waits"]
    parts += [f"{waiting['to_see']} to look at"] if waiting["to_see"] else []
    stands = f"<span class=holds>{held} hold{'s' if held == 1 else ''} work up</span>" if held else ""
    return f"{'; '.join(parts)}{stands}"
