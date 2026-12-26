# ruff: noqa: C901 - a measuring script, kept as it ran
"""What fills the contexts and what carrying it costs, and what set the work off. Reads an extract of events.py.

usage: carried.py <extract folder>
What a reply adds to the context is shared out over what arrived since the reply before it, by length. Each
share then costs its writing once and its reading at every later reply, until a compaction. Dollars are list
prices, a measure of shares.
"""

import re
import sys
from collections import defaultdict
from pathlib import Path

import events as e
import how_full as h

NOT_SHOWN = ""


def kind_of(event, calls):
    if event["k"] == "in":
        if event["text"].startswith("Base directory for this skill"):
            return "skill: " + re.split(r"[\\/]", event["text"].split("\n")[0].strip())[-1]
        return {
            "human": "the user",
            "peer": "a session's message",
            "task-notification": "a background command's notice",
            "summary": "compaction summary",
        }.get(event["who"], "other text")
    if event["k"] == "note":
        return {
            "instructions": "rules: global and repo",
            "skill_listing": "skill list",
            "invoked_skills": "skills, put back after a compaction",
            "prompt_snapshot": NOT_SHOWN,
            "deferred_tools_record": NOT_SHOWN,
        }.get(event["what"], "note: " + event["what"])
    call = calls.get(event["id"], {"tool": "?", "arg": ""})
    tool, arg = call["tool"], call["arg"].replace("\\", "/")
    if event["pics"]:
        return "pictures"
    if tool == "Read":
        if "/plans/" in arg:
            return "read: plans"
        if "/skills/" in arg:
            return "read: skill files"
        return "read: transcripts and task output" if "/.claude/" in arg or "/tasks/" in arg else "read: other files"
    if tool in ("PowerShell", "Bash"):
        for name in (
            "sessions.py",
            "plans.py",
            "harvest.py",
            "closing.py",
            "checkpoint.py",
            "decisions.py",
            "pr_scribe",
        ):
            if name in arg:
                return "shell: " + name
        return "shell: git" if re.match(r"\s*git\b", arg) else "shell: other"
    return "tool: " + (
        "SendMessage"
        if tool == "SendMessage"
        else "Grep, Glob"
        if tool in ("Grep", "Glob")
        else "Agent"
        if tool in ("Agent", "Task")
        else "Edit, Write"
        if tool in ("Edit", "Write")
        else "other"
    )


def main():
    cost, agents, total = defaultdict(float), 0.0, defaultdict(float)
    cause = defaultdict(lambda: [0, 0, 0.0])
    for _, agent, got in e.load(Path(sys.argv[1])):
        if agent:
            agents += sum(sum(g["$"]) for g in got if g["k"] == "reply")
            continue
        calls = {g["id"]: g for g in got if g["k"] == "call"}
        held, waiting, last, why = defaultdict(float), [], 0, "other"
        for g in got:
            if g["k"] in ("in", "note", "result"):
                name = kind_of(g, calls)
                if name:
                    waiting.append((name, 6000 if g.get("pics") else g["n"]))
                if g["k"] == "in" and g["who"] in ("human", "peer", "task-notification"):
                    # what arrives while it works is one more thing to answer, but not what set the turn off
                    cause[g["who"] + (", while at work" if g.get("queued") else "")][0] += 1
                    if not g.get("queued"):
                        why = g["who"]
            elif g["k"] == "compact":
                held, waiting, last = defaultdict(float), [], 0
            elif g["k"] == "reply":
                price = next(p for k, p in h.PRICE.items() if k in g["model"])
                for part, name in zip(g["$"], ("input", "write", "read", "output"), strict=True):
                    total[name] += part
                cause[why][1] += 1
                cause[why][2] += sum(g["$"])
                grown = max(0, g["size"] - last)
                if last == 0:
                    chars = sum(n for _, n in waiting)
                    base = max(0, grown - chars / 3.7)
                    held["base: system prompt and tools"] += min(base, 32000)
                    if base > 32000:
                        held["kept or summarized over a compaction"] += base - 32000
                    grown -= base
                parts = waiting or [("own words and calls", 1)]
                chars = sum(n for _, n in parts) or 1
                for name, n in parts:
                    held[name] += grown * n / chars
                for name, tokens in held.items():
                    cost[name] += tokens * price[2] / 1e6
                for name, n in parts:
                    cost[name] += grown * n / chars * price[1] / 1e6
                held["own words and calls"] += g["out"]
                cost["own words and calls"] += g["$"][3]
                last, waiting = g["size"] + g["out"], []
    main_total = sum(total.values())
    print(
        f"main sessions ${main_total:.0f}:",
        ", ".join(f"{k} {v / main_total:.0%}" for k, v in total.items()),
        f"; subagents ${agents:.0f}",
    )
    print("\nwhat was carried, $ and share of the main sessions")
    for name, dollars in sorted(cost.items(), key=lambda c: -c[1]):
        if dollars / main_total > 0.004:
            print(f"  {dollars:7.0f}  {dollars / main_total:5.1%}  {name}")
    print(f"  {sum(cost.values()):7.0f}  {sum(cost.values()) / main_total:5.1%}  sum, against the bill")
    print("\nwhat set the work off: times, replies, $, share")
    for name, (times, replies, dollars) in sorted(cause.items(), key=lambda c: -c[1][2]):
        print(f"  {times:5} {replies:6} {dollars:7.0f} {dollars / main_total:5.1%}  {name}")


main()
