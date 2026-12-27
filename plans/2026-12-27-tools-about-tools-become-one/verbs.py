# ruff: noqa: E501 - a measuring script, kept as it ran
"""Which subcommands of our scripts are used: verbs.py <script file> ...  Reads the extract only. Counts (runs, sessions)
over the days in the extract, and names the subcommands the script has and nobody ran."""

import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

from extract import CACHE

scripts = {Path(a).name: a for a in sys.argv[1:]}
runs, who, seen = defaultdict(int), defaultdict(set), set()
finds = {n: re.compile(rf"{re.escape(n)}[\"']?\s+(?:--\S+\s+)*([a-z][a-z-]+)") for n in scripts}
var = re.compile(r"\$(\w+)\s*=\s*[\"']?[^\s;\"']*?([\w-]+\.py)")
for file in CACHE.glob("*.json"):
    head, calls = (json.loads(p) for p in file.read_text(encoding="utf-8").splitlines())
    if "toolbox" in (head["cwd"] or ""):
        continue
    for _at, cid, tool, arg in calls:
        if tool not in ("PowerShell", "Bash") or cid in seen:
            continue
        seen.add(cid)
        text = arg
        for name, script in var.findall(arg):  # `$p="…/plans.py"; python3 $p list` is how it is mostly called
            if script in scripts:
                text = re.sub(rf"\$({name})\b[\"']?", script, text)
        for name, find in finds.items():
            for verb in set(find.findall(text)):
                runs[name, verb] += 1
                who[name, verb].add(head["session"])
for name, path in scripts.items():
    shown = subprocess.run(
        [sys.executable, path, "--help"], capture_output=True, text=True, encoding="utf-8", timeout=30, check=False
    ).stdout
    has = set(re.search(r"\{([a-z,\-()0-9 ]+)\}", shown.replace("\n", ""))[1].replace(" ", "").split(","))
    rows = sorted(((runs[name, v], len(who[name, v]), v) for v in has), reverse=True)
    print(f"{name}: {len(has)} commands; " + ", ".join(f"{v} {r}/{s}" for r, s, v in rows))
