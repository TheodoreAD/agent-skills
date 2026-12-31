# ruff: noqa: E501, RUF001 - a drawing script, kept as it ran
# pyrefly: ignore-errors
"""Draws the sketches of "a few plans at a time" in Crowley's own style, from desk.css. Items are real, from public
repos; what came of them and the counts are examples.  python mock.py <desk.css> <folder>"""

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

css, out = Path(sys.argv[1]).read_text(encoding="utf-8"), Path(sys.argv[2])

MORE_CSS = """
html{font-size:15px} body{min-height:0} #list{height:auto;position:static}
.few{max-width:78rem} .item{border-top:1px solid var(--line);padding:.9rem 0 1rem;display:grid;
grid-template-columns:2.6rem minmax(0,1fr) 25rem;gap:.2rem 1.2rem}
.item h2{margin:0;font-size:1.1rem} .item p{margin:.3rem 0} .item .q{color:var(--quiet)}
.item .chips{font-size:.86rem;color:var(--quiet);margin-top:.45rem}
.chip{border:1px solid var(--line);border-radius:99px;padding:0 .6em;margin-right:.35em;white-space:nowrap}
.can{display:grid;gap:.45rem;align-content:start} .can .two{display:grid;grid-template-columns:1fr 1fr;gap:.45rem}
.can button{min-height:2.5rem} .can .means,.next button{justify-content:start} .can .means{display:grid;justify-items:start;text-align:left;gap:0;padding:.4rem .8rem;align-content:start}
.can .means small{margin:0;font-size:.86rem;line-height:1.3} .on{background:#17273a;border-color:var(--accent)}
.field{border:2px solid var(--line);border-radius:8px;padding:.45rem .8rem;color:var(--quiet);background:var(--card)}
.field.typed{color:var(--ink);border-color:var(--accent)} .foot{color:var(--quiet);font-size:.86rem;margin-top:1.6rem}
.end{display:flex;gap:1rem;align-items:center;border-top:2px solid var(--line);padding-top:.9rem}
.back{font-size:.92rem;color:var(--quiet)} .back b{color:var(--ink);border-bottom:2px solid var(--accent)}
.next{display:grid;grid-template-columns:repeat(3,1fr);gap:.8rem;margin:.6rem 0}
.next button{display:grid;justify-items:start;text-align:left;gap:.1rem;padding:.7rem .9rem;align-content:start}
.new{border-left:4px solid var(--accent);padding-left:.8rem;margin:.4rem 0} table{margin:.5rem 0}
.lines li{grid-template-columns:7rem minmax(0,1fr) auto} .one{max-width:60rem}
"""


def label(sign, word):
    return f"<span class=label><span class=sign>{sign}</span> {word}</span>"


STAR, UNSURE = label("⭐", "Advised"), label("🤔", "Unsure")


def frame(rows, main, inbox, outbox, later):
    places = [
        ("📥", "Inbox", inbox, True),
        ("📤", "Outbox", outbox, False),
        ("🕒", "Later", later, False),
        ("📦", "Archive", "", False),
        ("📖", "Reading", "11", False),
    ]
    tabs = "".join(
        f'<button class=place aria-pressed="{str(on).lower()}"><span class=sign>{s}</span> {w} <b>{n}</b></button>'
        for s, w, n, on in places
    )
    left = "".join(
        f"<h2>{t}</h2>"
        if not s
        else f"<a class=row {'aria-current=true' if on else ''}><span>{s}</span><span>{t}<small>{sub}</small></span></a>"
        for s, t, sub, on in rows
    )
    return (
        f"<header id=top><b class=brand>Crowley</b><nav class=places>{tabs}</nav>"
        f"<label class=axis>{label('🔖', 'Group')}<select><option>Label</option></select></label></header>"
        f"<div class=cols><nav id=list>{left}</nav><main>{main}"
        "<p class=foot>Sketch. The plans are real; what came of them and the numbers are examples.</p></main></div>"
    )


def option(name, means, on=False, star=False):
    return f'<button class="means {"on" if on else ""}"><b>{"⭐ " if star else ""}{name}</b><small>{means}</small></button>'


def item(number, title, about, advice, chips, options, words="", later=False, more=False, back="", new=""):
    typed = f'<div class="field typed">{words}</div>' if words else "<div class=field>✏️ Your own words</div>"
    chips = "".join(f"<span class=chip>{c}</span>" for c in chips)
    return (
        f"<div class=item><b class=number>{number}</b><div><h2>{title}</h2>{new}<p>{about}</p><p class=q>{advice}</p>"
        f"<p class=chips>{chips} <a>📄 Page</a></p></div><div class=can><div class=two>{options}</div><div class=two>"
        f'<button class="{"on" if later else ""}">🕒 Later</button><button class="{"on" if more else ""}">➕ More</button>'
        f"</div>{back}{typed}</div></div>"
    )


NOTES = (
    "71",
    "Group the steps of one feature in release notes?",
    "A first release listed 277 changes, and 230 of them were steps of one feature. Now each step has a line.",
    f"{STAR} Yes: a reader wants the feature, not its steps.",
    ["release notes", "agent-skills"],
)
KINDS = (
    "72",
    "Drop the plan for more kinds of pull request?",
    "pr-scribe knows seven kinds, such as feature, release and hotfix. This plan holds four more ideas, and says itself: add none until one is missed.",
    f"{STAR} Yes: nothing is lost, a missed kind makes a new plan.",
    ["pull requests", "agent-skills"],
)
RATING = (
    "73",
    "Ask Socket about the red rating of one skill?",
    "People who install session-harvest are shown “Critical”. Socket's own page calls the same finding low.",
    f"{UNSURE} Yes: it is the one thing not tried. Such requests often stay unanswered.",
    ["skills for others", "agent-skills"],
)
STUBS = (
    "74",
    "Still want a skill for writing type stubs?",
    "The lessons from invoke-stubs would become a skill. It was to wait until that repo has settled.",
    f"{UNSURE} Yes: the lessons were dear, and there is only one such package so far.",
    ["skills for others", "invoke-stubs"],
)
COPILOT = (
    "75",
    "How shall Copilot do a whole job here?",
    "On Windows its sandbox cannot start git, so it can edit but not commit. Codex did the same job to the end.",
    f"{UNSURE} Linux: nothing on this PC is opened up. You would sign in once.",
    ["other agents", "agent-skills"],
)

yes_no = {
    "71": (option("Yes", "It is built in release-herald", True, True), option("No", "The plan is dropped")),
    "72": (option("Yes", "The plan is retired", True, True), option("No", "It stays, unasked")),
    "73": (option("Yes", "You get a draft to read first", star=True), option("No", "The rating stays")),
    "74": (option("Yes", "It waits for that repo", star=True), option("No", "The plan is dropped")),
    "75": (option("Linux", "Tried in WSL", star=True), option("This PC", "Its sandbox gets one more folder")),
}


def opts(number):
    return "".join(yes_no[number])


ROW = ("⛔", "Skills that others use", "5 plans, about 3 minutes")

LIST = [
    ("🌅", "Since you left", "", 0),
    ("", "⛔ Decide: work stopped", "", 0),
    ("⛔", "61 May an added machine type here?", "", 0),
    ("", "⛔ Decide: your answer", "", 0),
    (*ROW, 0),
    ("", "🆗 Decide: keep or change?", "", 0),
    ("🆗", "4 plans cleared away", "already done by something else", 0),
    ("🆗", "Releases from a second checkout", "repo-tasks", 0),
    ("🆗", "A needless warning is gone", "pr-scribe", 0),
    ("", "📖 Only to read", "", 0),
    ("📖", "Three ways to keep old sessions", "", 0),
]


def rows(on, drop=(), change=None):
    """The list with one row open; `change` gives a row another small line."""
    return [(s, t, (change or {}).get(t, sub), t == on) for s, t, sub, _ in LIST if t not in drop]


def line(kind, tag, title, text, button):
    return (
        f"<li class={kind}><span class=tag>{tag}</span><div><b>{title}</b><p>{text}</p></div>"
        f"<button>{button}</button></li>"
    )


sitting = frame(
    rows("Since you left"),
    "<section id=news><h1>🌅 Since you left</h1><p class=when>You left yesterday at 23:40. "
    "683 plans were open, 677 are now.</p><div class=times><h2>What you had answered</h2><ul class=lines>"
    + line(
        "kind-state-done", "✅ Answer", "Should new work in repo-tasks aim at develop?", "Yes. It does now.", "📄 Look"
    )
    + "</ul><h2>⛔ Decide: your answer</h2><ul class=lines>"
    + line(
        "kind-waits",
        "⛔ Decide",
        "Skills that others use: 5 plans, about 3 minutes",
        "Nothing happens to them until you say. No others come until you ask for more.",
        "📄 Open",
    )
    + "</ul><h2>🆗 Decide: keep or change?</h2><ul class=lines>"
    + line(
        "kind-carried",
        "🆗 Keep?",
        "4 plans cleared away, already done by something else",
        "They stay away if you say nothing.",
        "📄 Open",
    )
    + line(
        "kind-carried",
        "🆗 Keep?",
        "2 plans carried out, since nothing waited",
        "They stay as they are if you say nothing.",
        "📄 Open",
    )
    + "</ul></div></section>",
    7,
    4,
    6,
)

GONE = [
    ("The closing check timed out after a merge", "The check now reads only the session's own changes.", "73efbfd"),
    ("Plans were taken in without a check for private names", "They are checked now.", "37ef798"),
    ("A placeholder that was safe to skip was reported", "It no longer is.", "ede68ed"),
    ("Use one type checker, and fix what it finds", "Done as planned.", "4e729c5"),
]
keep = frame(
    rows("4 plans cleared away"),
    "<section class=few><h1>🆗 4 plans cleared away</h1><div class=new><p><b>Already done: each names the change that did it.</b></p>"
    "<p><b>No answer:</b> they stay away. <b>Keep:</b> the same, and this leaves your Inbox. <b>Change:</b> that plan comes back.</p></div>"
    + "".join(
        f"<div class=item><b class=number>{i}</b><div><h2>{t}</h2><p>{x}</p><p class=chips><span class=chip>agent-skills</span> "
        f"<span class=chip>{c}</span> <a>📄 Page</a></p></div><div class=can><div class=two><button>👍 Keep</button><button>🔁 Change</button></div></div></div>"
        for i, (t, x, c) in enumerate(GONE, 1)
    )
    + "<div class=item><span></span><div class=field>✏️ Your own words</div><div class=can><button class=on>👍 Keep all 4</button></div></div></section>",
    7,
    4,
    6,
)

HEAD = (
    "<h1>⛔ Skills that others use</h1><p class=about>5 plans. Answer those you like, in any order; "
    "the others stay here.</p>"
)
few = frame(
    rows("Skills that others use"),
    f"<section class=few>{HEAD}"
    + item(*NOTES, opts("71"), words="yes, but keep the full list under a fold")
    + item(*KINDS, opts("72"))
    + item(*RATING, opts("73"), later=True, words="after the next release")
    + item(*STUBS, opts("74"))
    + item(
        *COPILOT,
        opts("75"),
        more=True,
        words="what could it read then that it can't now?",
        back="<div class=back>Comes back: <b>alone</b> &nbsp;·&nbsp; with others</div>",
    )
    + "<p class=end><button class=sendall>✉️ Send 4</button><span class=differs>74 stays here, unanswered</span></p></section>",
    3,
    4,
    6,
)

one = frame(
    [
        ("🌅", "Since you left", "", False),
        ("⛔", "Skills that others use", "1 of 5", False),
        ("👉", "71 Group the steps of one feature", "", True),
        ("⛔", "72 Drop more kinds of pull request", "", False),
        ("⛔", "73 Ask Socket about the rating", "", False),
        ("⛔", "74 A skill for type stubs", "", False),
        ("⛔", "75 How shall Copilot do a job", "", False),
    ],
    "<section class=one><p class=about>⛔ Skills that others use, 1 of 5</p><h1><span class=number>71</span> Group the steps of one feature in release notes?</h1>"
    f"<p>{NOTES[2]}</p><p class=advice>{NOTES[3]}</p><div class=options style='--n:2'>"
    "<article><h2>⭐ Yes</h2><p>It is built in release-herald</p><button>👉 Choose</button></article>"
    "<article><h2>No</h2><p>The plan is dropped</p><button>👉 Choose</button></article></div>"
    "<div class=answers><button>🕒 Later</button><button>➕ More</button></div>"
    "<div class='field typed' style='min-height:6rem'>yes, but keep the full list under a fold</div>"
    "<p><button>✉️ Send</button></p><p class=about>Sending opens the next one.</p>"
    f"<p class=chips>{''.join(f'<span class=chip>{c}</span>' for c in NOTES[4])} <a>📄 Page</a></p></section>",
    3,
    4,
    6,
)


def went(state, title, text, extra=""):
    return f"<li><span class=tag>{state}</span><div><b>{title}</b><p>{text}</p></div>{extra}</li>"


after = frame(
    rows("Skills that others use", change={"Skills that others use": "1 left"}),
    "<section class=few>"
    "<h1>What became of your 4 answers</h1><p class=about>A few minutes after you sent them.</p><div class=times><ul class=lines>"
    + went(
        "🔨 Doing",
        "71 Release notes by feature",
        "A session in agent-skills builds it. Understood: grouped, and the full list under a fold.",
    )
    + went("✅ Done", "72 More kinds of pull request", "The plan is retired.", "<button>↩️ Undo</button>")
    + went("🕒 Later", "73 The red rating", "It comes back after the next release.")
    + went(
        "➕ More",
        "75 Copilot's whole job",
        "A session looks up what it could read. It comes back alone, with your words on top.",
    )
    + "</ul></div><h2>A few more?</h2><p class=about>Only if you like. Nothing comes by itself.</p><div class=next>"
    "<button><b>Release and test speed</b><small>4 plans, repo-tasks</small></button>"
    "<button><b>What Herdr shows</b><small>5 plans, herdr-tsukimori</small></button>"
    "<button><b>One of each</b><small>5 plans that share nothing</small></button></div>"
    "<p><button>✏️ Something else: name it</button></p>"
    "<p class=about>677 plans are open: 40 can be done without you, 60 look finished, 25 need a word of yours. The rest wait for something, and say for what.</p></section>",
    1,
    7,
    7,
)

more = frame(
    [
        LIST[0],
        LIST[3],
        ("⛔", "75 How shall Copilot do a job", "back with more details", True),
        ("⛔", "Skills that others use", "1 left", False),
        *LIST[5:],
    ],
    "<section class=few><h1><span class=number>75</span> How shall Copilot do a whole job here?</h1>"
    "<div class=new><p><b>🔵 New: what each way opens up, below.</b></p><p class=q>💬 You asked: “what could it read then that it can't now?”</p></div>"
    f"<p>{COPILOT[2]}</p>"
    "<table><tr><th></th><th>⭐ Linux</th><th>This PC</th><th>Leave it</th></tr>"
    "<tr><th>What it can read more</th><td>nothing on this PC</td><td>the folder that holds your programs</td><td>nothing</td></tr>"
    "<tr><th>What it can change more</th><td>only the Linux copy</td><td>perhaps those programs too</td><td>nothing</td></tr>"
    "<tr><th>What you do</th><td>sign in once</td><td>nothing</td><td>nothing</td></tr>"
    "<tr><th>What is not known</th><td colspan=2>whether it is enough for a whole job</td><td></td></tr></table>"
    f"<p class=advice>{COPILOT[3]}</p>"
    "<div class=answers><button>⭐ Linux</button><button>This PC</button><button>Leave it</button><button>🕒 Later</button><button>➕ More</button></div>"
    "<div class=field>✏️ Your own words</div><p><button>✉️ Send</button></p></section>",
    2,
    4,
    7,
)

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1500, "height": 700}, color_scheme="dark")
    for name, body in {
        "1-sitting-down": sitting,
        "1b-keep-or-change": keep,
        "2-five-at-once": few,
        "2b-one-by-one": one,
        "3-after-sending": after,
        "4-more-details": more,
    }.items():
        page.set_content(f"<!doctype html><meta charset=utf-8><style>{css}{MORE_CSS}</style>{body}")
        page.screenshot(path=out / f"{name}.png", full_page=True)
    browser.close()
