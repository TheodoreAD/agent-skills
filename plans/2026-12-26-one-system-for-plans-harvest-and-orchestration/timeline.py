"""One session as a list of turns: what came in, what it did, what it cost. Reads an extract of events.py.

usage: timeline.py <extract folder> <name or start of the id> [from HH:MM] [to HH:MM] [--long]
"""

import json
import sys
from pathlib import Path

import events as e

long = "--long" in sys.argv
args = [a for a in sys.argv[1:] if a != "--long"]
wide = 900 if long else 170
names = {r.stem: json.loads(r.read_text(encoding="utf-8")).get("name") for r in e.h.RECORDS.glob("*.json")}
start, end = (args[2] if len(args) > 2 else ""), (args[3] if len(args) > 3 else "99")
for sid, agent, got in e.load(Path(args[0])):
    if agent or not (names.get(sid) == args[1] or sid.startswith(args[1])):
        continue
    spent = n = 0
    print(f"== {names.get(sid)} {sid} {got[0]['at']} to {got[-1]['at']}")
    for g in got:
        at = g["at"][11:16]
        if g["k"] == "reply":
            n += 1
            spent += sum(g["$"])
            size = g["size"] // 1000
        if not start <= at <= end:
            continue
        if g["k"] == "in" and g["who"] != "meta":
            print(f"{at} [{n} replies, ${spent:.2f}] <- {g['who']} {g['from'] or ''} ({g['n']}): {g['text'][:wide]!r}")
        elif g["k"] == "compact":
            print(f"{at} COMPACTION {g['pre']} -> {g['post']}")
        elif g["k"] == "said":
            print(f"{at}   says ({g['n']}): {g['text'][:wide]!r}")
        elif g["k"] == "call":
            print(f"{at}   {size}k {g['tool']}: {(g['arg'] + ' ' + g['msg'])[:wide]!r}")
