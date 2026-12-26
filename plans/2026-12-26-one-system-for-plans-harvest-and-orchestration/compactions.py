# ruff: noqa: E501 - a measuring script, kept as it ran
"""Which compaction limit is cheapest, what a compaction leaves the next time, and how old the plan was. Reads an extract of events.py.

usage: compactions.py <extract folder>
"""

import json
import re
import statistics as st
import sys
from collections import defaultdict
from datetime import datetime
from itertools import pairwise
from pathlib import Path

import events as e

PLAN = re.compile(r"[\\/]plans[\\/]|plans\.py\"?'? +(commit|set-status|resolve|note)|handover", re.IGNORECASE)
COMMIT = re.compile(r"git\b[^|;&]*\bcommit\b|plans\.py\S* +commit", re.IGNORECASE)
names = {r.stem: json.loads(r.read_text(encoding="utf-8")).get("name") for r in e.h.RECORDS.glob("*.json")}


def minutes(a, b):
    return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds() / 60


grown, left, extra, usual, rows, chains = (
    defaultdict(list),
    defaultdict(list),
    defaultdict(list),
    defaultdict(list),
    [],
    {},
)
for sid, agent, got in e.load(Path(sys.argv[1])):
    if agent:
        continue
    replies = [g for g in got if g["k"] == "reply"]
    if len(replies) < 10:
        continue
    kind = next(k for k in e.h.PRICE if k in replies[-1]["model"])
    steps, last, since, chain = [], 0, None, []
    for g in got:
        if g["k"] == "compact":
            since, last = 0, 0
            continue
        if g["k"] != "reply":
            continue
        if since is None:
            step = max(0, g["size"] - last)
        elif since == 0:
            step = 0
            chain.append(g["size"] // 1000)
        else:
            step = max(0, g["size"] - last)
        if since is not None:
            (extra if 0 < since <= 15 else usual)[kind].append(step)
            since += 1
        else:
            usual[kind].append(step)
        steps.append((step, g["$"][3], since is not None and 0 < since <= 16))
        last = g["size"]
    grown[kind].append(steps)
    cuts = [i for i, g in enumerate(got) if g["k"] == "compact"]
    for n, i in enumerate(cuts):
        after = next((x["size"] for x in got[i:] if x["k"] == "reply"), None)
        if after and got[i]["pre"]:
            left[kind, round(got[i]["pre"], -5)].append(after)
        begin = cuts[n - 1] if n else 0
        span = got[begin:i]
        saved = max(
            (
                j
                for j, x in enumerate(span)
                if x["k"] == "call"
                and PLAN.search(x["arg"])
                and (x["tool"] in ("Edit", "Write") or COMMIT.search(x["arg"]) or "plans.py" in x["arg"])
            ),
            default=None,
        )
        tail = span[saved + 1 :] if saved is not None else span
        rows.append(
            (
                names.get(sid, sid[:8]),
                kind,
                (got[i]["pre"] or 0) // 1000,
                minutes(span[saved]["at"], got[i]["at"]) if saved is not None else None,
                sum(x["k"] == "reply" for x in tail),
                sum(x["k"] == "in" and x["who"] == "human" and not x["text"].startswith("<hc>") for x in tail),
                sum(x["k"] == "in" and x["who"] == "peer" for x in tail),
                sum(x["k"] == "call" and x["tool"] in ("Edit", "Write") for x in tail),
            )
        )
    if len(chain) > 2:
        chains[names.get(sid, sid[:8])] = chain

print("left after a compaction (first reply, median thousand tokens; n)")
for key, sizes in sorted(left.items()):
    print("  ", *key, round(st.median(sizes) / 1000), len(sizes))
for kind in ("opus", "sonnet"):
    print(
        f"{kind}: growth a reply, mean: {st.mean(extra[kind]):.0f} in the 15 after a compaction, {st.mean(usual[kind]):.0f} otherwise"
    )

print(
    "\nreplay: limit | $ | compactions; growth right after a real compaction is counted as usual growth, and the surplus is charged to each cut"
)
for kind in ("opus", "sonnet"):
    price = e.h.PRICE[kind]
    normal = st.mean(usual[kind])
    surplus = max(0, st.mean(extra[kind]) - normal) * 15
    low = st.median([s for (k, _), v in left.items() if k == kind for s in v])
    base = None
    for limit in (200, 250, 300, 367, 467, 567, 767):
        # what stays: measured, some 0.17 tokens more for each token of a higher limit on Opus
        stays = low + (0.17 * (limit - 450) * 1000 if kind == "opus" else 0)
        for again in (0, surplus, 40000):
            total, cuts = 0.0, 0
            for steps in grown[kind]:
                size = 0
                for step, out, young in steps:
                    grow = min(step, normal) if young else step
                    if size + grow > limit * 1000 and size > stays:
                        total += (
                            size * price[2] + 8000 * price[3] + (stays - 18000) * price[1] + again * price[1]
                        ) / 1e6
                        size, cuts = stays + again, cuts + 1
                    total += (size * price[2] + grow * price[1]) / 1e6 + out
                    size += grow
            if again == 0:
                line = (
                    f"  {kind} {limit}k (left {stays / 1000:.0f}k), {cuts} cuts: ${total:.0f} with nothing read again"
                )
            else:
                line += f"; ${total:.0f} with {again / 1000:.0f}k"
        print(line)

print("\nfirst size after each compaction, one session a line")
for name, chain in sorted(chains.items(), key=lambda c: -len(c[1])):
    print("  ", name, chain)
deltas = [b - a for c in chains.values() for a, b in pairwise(c)]
print(
    f"   from one to the next: median {st.median(deltas):+.0f}k over {len(deltas)} steps; last against first, median {st.median(c[-1] - c[0] for c in chains.values()):+.0f}k"
)

print("\nthe plan at the moment of a compaction: since the last write to one")
known = [r for r in rows if r[3] is not None]
print(f"   {len(rows)} compactions; no plan written since the one before (or the start): {len(rows) - len(known)}")
for title, some in (("all", known), ("the user's long driver", [r for r in known if r[0] == "dfdd6449"])):
    ages = sorted(r[3] for r in some)
    print(
        f"   {title}: n={len(some)}, minutes median {st.median(ages):.0f}, nine in ten within {ages[int(len(ages) * 0.9)]:.0f}; replies {st.median(r[4] for r in some):.0f}; with words of the user in between {sum(r[5] > 0 for r in some)}, with edits {sum(r[7] > 0 for r in some)}, clean of both {sum(not r[5] and not r[7] for r in some)}"
    )
for r in rows:
    if r[0] in ("dfdd6449", "main-2"):
        print(
            "     ",
            r[0],
            f"{r[2]}k",
            "none" if r[3] is None else f"{r[3]:.0f} min",
            "replies",
            r[4],
            "user",
            r[5],
            "peers",
            r[6],
            "edits",
            r[7],
        )

print("\nreplies left before an automatic compaction near 367k, from a share of the setting of 400k")
for share in (0.75, 0.80, 0.85, 0.90):
    rest = []
    for _, agent, got in e.load(Path(sys.argv[1])):
        run = []
        for g in [] if agent else got:
            if g["k"] == "reply":
                run.append(g["size"])
            elif g["k"] == "compact":
                if g["pre"] and g["why"] == "auto" and 330000 < g["pre"] < 420000:
                    rest.append(sum(s >= share * 400000 for s in run))
                run = []
    rest.sort()
    print(
        f"   {share:.0%}: n={len(rest)}, median {st.median(rest)}, one in ten {rest[len(rest) // 10]} or fewer, none {rest.count(0)}"
    )
