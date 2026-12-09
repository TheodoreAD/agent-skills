"""A/B: plan-conveyor variants, same scenarios, same model, swapped in as the installed skill.

Run inside WSL: python3 ab_run.py <runs> <jobs> <arm>=<skill dir> [<arm>=<skill dir> ...] [-- scenario ...]
The installed ~/.agents/skills/plan-conveyor is backed up once to ~/arms/installed and restored at the
end, whatever happens. Each arm's runs go to eval_pilot.py with EVAL_ARM set, and one JSON line per
run is appended to ~/ab.jsonl.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

installed = Path.home() / ".agents" / "skills" / "plan-conveyor"
backup = Path.home() / "arms" / "installed"
runs, jobs = sys.argv[1], sys.argv[2]
rest = sys.argv[3:]
scenarios = rest[rest.index("--") + 1 :] if "--" in rest else []
arms = dict(a.split("=", 1) for a in (rest[: rest.index("--")] if "--" in rest else rest))
if not backup.exists():
    shutil.copytree(installed, backup)

try:
    with (Path.home() / "ab.jsonl").open("a") as out:
        for arm, source in arms.items():
            shutil.rmtree(installed)
            shutil.copytree(source, installed, ignore=shutil.ignore_patterns("__pycache__"))
            done = subprocess.run(
                [sys.executable, str(Path.home() / "eval_pilot.py"), *scenarios, "--runs", runs, "--jobs", jobs],
                env={**os.environ, "EVAL_ARM": arm},
                capture_output=True,
                text=True,
                check=False,
            )
            out.write(done.stdout)
            out.flush()
            if done.returncode:
                print(f"{arm}: exit {done.returncode}\n{done.stderr[-2000:]}")
finally:
    shutil.rmtree(installed)
    shutil.copytree(backup, installed)
    print("restored the installed skill")
