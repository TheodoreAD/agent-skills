# ruff: noqa: E501 - a measuring script, kept as it ran
"""Turns that brought nothing, what subagents start with, skills by weight, and the largest outputs. Reads an extract of events.py.

usage: overhead.py <extract folder>
"""

import re
import statistics as st
import sys
from collections import Counter, defaultdict
from pathlib import Path

import events as e

short, every, total = defaultdict(lambda: [0, 0.0]), defaultdict(lambda: [0, 0.0]), 0.0
starts, agent_cost, agent_base, agent_models = [], 0.0, 0.0, Counter()
skills, outputs, big = defaultdict(lambda: [0, 0]), [], defaultdict(lambda: [0, 0])
size_cost = defaultdict(float)
for _, agent, got in e.load(Path(sys.argv[1])):
    replies = [g for g in got if g["k"] == "reply"]
    if agent:
        if replies:
            starts.append(replies[0]["size"] / 1000)
            price = replies[0]["$"]
            for g in replies:
                rate = next(p for k, p in e.h.PRICE.items() if k in g["model"])
                agent_cost += sum(g["$"])
                agent_base += min(g["size"], replies[0]["size"]) * rate[2] / 1e6
                agent_models[next(k for k in e.h.PRICE if k in g["model"])] += sum(g["$"])
            agent_base += replies[0]["$"][1]
        continue
    calls = {g["id"]: g for g in got if g["k"] == "call"}
    for g in replies:
        total += sum(g["$"])
        size_cost["above 400k" if g["size"] > 400000 else "300 to 400k" if g["size"] > 300000 else "up to 300k"] += sum(
            g["$"]
        )
    for i, g in enumerate(got):
        if g["k"] == "in" and g["text"].startswith("Base directory for this skill"):
            name = re.split(r"[\\/]", g["text"].split("\n")[0].strip())[-1]
            skills[name][0] += 1
            skills[name][1] = max(g["n"], skills[name][1])
        if g["k"] == "result" and g["n"] > 12000:
            call = calls.get(g["id"], {"tool": "?", "arg": ""})
            word = re.sub(r"\s+", " ", call["arg"])[:60] if call["tool"] in ("PowerShell", "Bash") else ""
            outputs.append((g["n"], call["tool"], word))
            big[call["tool"]][0] += 1
            big[call["tool"]][1] += g["n"]
        if g["k"] != "in" or g.get("queued") or g["who"] not in ("peer", "task-notification", "human"):
            continue
        turn = got[i + 1 :]
        end = next(
            (j for j, x in enumerate(turn) if x["k"] == "in" and not x.get("queued") and x["who"] != "meta"), len(turn)
        )
        turn = turn[:end]
        spent = sum(sum(x["$"]) for x in turn if x["k"] == "reply")
        who = "Herdr's notice" if g["text"].startswith("<hc>") else g["who"]
        every[who][0] += 1
        every[who][1] += spent
        changed = any(
            x["k"] == "call"
            and (
                x["tool"] in ("Edit", "Write", "SendMessage", "Agent", "Task")
                or re.search(r"commit|push|sessions\.py (start|close|settle|ask)|deliver", x["arg"])
            )
            for x in turn
        )
        if not changed and sum(x["k"] == "reply" for x in turn) <= 3:
            short[who][0] += 1
            short[who][1] += spent
print(
    "turns of three replies at most that wrote, sent and started nothing: times, $, share of the main sessions; all turns of that kind"
)
for who, (n, dollars) in short.items():
    print(f"  {who}: {n}, ${dollars:.0f}, {dollars / total:.1%}; all {every[who][0]}, ${every[who][1]:.0f}")
print(
    f"\nsubagents: {len(starts)}, first size {st.median(starts):.0f}k (median), ${agent_cost:.0f}, of which their start and carrying it ${agent_base:.0f}; by model",
    {k: round(v) for k, v in agent_models.items()},
)
print("\nwhat replies cost by the size of the context:", {k: f"{v / total:.0%}" for k, v in size_cost.items()})
print("\nskills loaded in main sessions: times, thousand characters")
for name, (n, size) in sorted(skills.items(), key=lambda s: -s[1][0] * s[1][1])[:9]:
    print(f"  {name}: {n}, {size / 1000:.0f}")
print("\nresults over 12,000 characters, by tool: times, million characters")
for tool, (n, size) in sorted(big.items(), key=lambda b: -b[1][1])[:7]:
    print(f"  {tool}: {n}, {size / 1e6:.1f}")
