"""A/B: the installed full plan-conveyor against the slim variant, same scenarios, same model.

Run inside WSL: python3 ab_run.py <slim variant dir> <runs>
Swaps ~/.agents/skills/plan-conveyor between arms (the full one is backed up first and restored at
the end), runs every scenario of eval_pilot.py per arm, and appends one JSON line per run to ~/ab.jsonl.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

installed = Path.home() / ".agents" / "skills" / "plan-conveyor"
arms_dir = Path.home() / "arms"
slim_src, runs = Path(sys.argv[1]), sys.argv[2]
full = arms_dir / "full"
if not full.exists():
    shutil.copytree(installed, full)
slim = arms_dir / "slim"
if slim.exists():
    shutil.rmtree(slim)
shutil.copytree(slim_src, slim)

try:
    with (Path.home() / "ab.jsonl").open("a") as out:
        for arm in ("full", "slim"):
            shutil.rmtree(installed)
            shutil.copytree(arms_dir / arm, installed)
            env = {**os.environ, "EVAL_ARM": arm}
            done = subprocess.run(
                [
                    sys.executable,
                    str(Path.home() / "eval_pilot.py"),
                    "retire",
                    "gate",
                    "filing",
                    "search",
                    "--runs",
                    runs,
                ],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            out.write(done.stdout)
            out.flush()
            if done.returncode:
                print(done.stderr[-2000:])
finally:
    shutil.rmtree(installed)
    shutil.copytree(full, installed)
    print("restored the full skill")
