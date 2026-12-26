# ruff: noqa: B007, E501, RUF007 - a measuring script, kept as it ran
"""What a driver's handover costs both sides, and what a compaction leaves by its limit. Reads an extract of events.py.

usage: handover_cost.py <extract folder>
Old side: every reply after the last write of the handover file began. New side: the replies until the first
one after the last worker answered or five minutes, whichever is first. Workers: the turn that the message
of the new driver set off, when it woke them; a message that arrived while they worked is counted, not priced.
"""

import json
import re
import statistics as st
import sys
from datetime import datetime
from pathlib import Path

import events as e

DRIVERS = ["main-2", "main-3", "main-4", "main-5", "main-6"]
names = {r.stem: json.loads(r.read_text(encoding="utf-8")).get("name") for r in e.h.RECORDS.glob("*.json")}
every = [(sid, names.get(sid, sid[:8]), got) for sid, agent, got in e.load(Path(sys.argv[1])) if not agent]
of = {name: got for _, name, got in every if name in DRIVERS}


def when(stamp):
    return datetime.fromisoformat(stamp).timestamp()


def bill(got):
    return sum(sum(g["$"]) for g in got if g["k"] == "reply")


print(
    "new driver | old: from handing over to its end | new: first five minutes | workers woken, $ | told at work | answers: nothing / something"
)
for old, new in zip(DRIVERS, DRIVERS[1:], strict=False):
    born = when(of[new][0]["at"])
    # the old driver's turn that ended in the handover: from the last inbound message before it
    turn = max((i for i, g in enumerate(of[old]) if g["k"] == "in" and when(g["at"]) < born), default=0)
    writes = [
        i
        for i, g in enumerate(of[old])
        if g["k"] == "call" and i >= turn and "handover" in g["arg"] and when(g["at"]) <= born
    ]
    tail = of[old][writes[0] if writes else turn :]
    # what the user asked of the old one afterwards is no handover cost, but there it is priced too: it should not have come
    early = [g for g in of[new] if when(g["at"]) < born + 300]
    woken, dollars, at_work, empty, full = 0, 0.0, 0, 0, 0
    for _, name, got in every:
        if name in DRIVERS:
            continue
        for i, g in enumerate(got):
            if (
                g["k"] == "in"
                and g["who"] == "peer"
                and g["from"] == new
                and 0 <= when(g["at"]) - born < 300
                and re.search(r"driv", g["text"])
            ):
                if g.get("queued"):
                    at_work += 1
                    continue
                rest = got[i + 1 :]
                end = next((j for j, x in enumerate(rest) if x["k"] == "in" and not x.get("queued")), len(rest))
                woken, dollars = woken + 1, dollars + bill(rest[:end])
    for g in of[new]:
        if g["k"] == "in" and g["who"] == "peer" and g["from"] not in DRIVERS and when(g["at"]) - born < 300:
            if re.search(r"\b(nothing|no:|no\b)", g["text"][:400], re.IGNORECASE):
                empty += 1
            else:
                full += 1
    print(
        f"{old} -> {new} | ${bill(tail):.2f}, {sum(g['k'] == 'reply' for g in tail)} replies | ${bill(early):.2f}, {sum(g['k'] == 'reply' for g in early)} replies | {woken}, ${dollars:.2f} | {at_work} | {empty} / {full}"
    )

print("\ncompactions: session | before | postTokens | first reply after | tenth | kept notes in thousand characters")
rows = []
for sid, name, got in every:
    for i, g in enumerate(got):
        if g["k"] != "compact" or not g["pre"]:
            continue
        after = [x for x in got[i + 1 :] if x["k"] == "reply"][:21]
        if len(after) < 21:
            continue
        cut = next((j for j, x in enumerate(got[i + 1 :]) if x["k"] == "reply"), 0)
        notes = {
            x["what"]: x["n"] // 1000
            for x in got[i + 1 : i + 1 + cut]
            if x["k"] == "note"
            and x["what"] in ("invoked_skills", "instructions", "skill_listing", "compact_file_reference")
        }
        summary = sum(x["n"] for x in got[i + 1 : i + 1 + cut] if x["k"] == "in" and x["who"] == "summary") // 1000
        rows.append(
            (
                name,
                g["pre"] // 1000,
                (g["post"] or 0) // 1000,
                after[0]["size"] // 1000,
                after[10]["size"] // 1000,
                after[20]["size"] // 1000,
                notes,
                summary,
                after[0]["$"],
                "opus" in after[0]["model"],
            )
        )
for low, high in ((250, 420), (420, 520), (520, 700)):
    some = [r for r in rows if low <= r[1] < high]
    if some:
        print(
            f"{low}-{high}k: n={len(some)}, medians: before {st.median(r[1] for r in some):.0f}, post {st.median(r[2] for r in some):.0f}, first {st.median(r[3] for r in some):.0f}, tenth {st.median(r[4] for r in some):.0f}, twentieth {st.median(r[5] for r in some):.0f}, first reply ${st.median(sum(r[8]) for r in some if r[9]):.2f} on Opus, skills put back {st.median(r[6].get('invoked_skills', 0) for r in some):.0f}k characters"
        )
print("the user's long-lived driver:")
for r in rows:
    if r[0].startswith("dfdd6449"):
        print("  ", *r[1:8])
print("\ngrowth per reply, thousand tokens, medians over a session")
for name, got in of.items():
    sizes = [g["size"] / 1000 for g in got if g["k"] == "reply"]
    outs = [g["$"][3] for g in got if g["k"] == "reply"]
    print(
        f"  {name}: {(sizes[-1] - sizes[0]) / len(sizes):.1f} mean over life, {(sizes[10] - sizes[0]) / 10:.1f} in the first ten; output ${st.mean(outs):.3f} a reply"
    )
