"""Fail unless this machine's processes and listening sockets can be read. The Windows CI leg runs it: the
unit suite only proves the parsers against documented output, and this is the one place the two Windows
commands execute for real.
"""

# The script is loaded by path, so it is Any by construction, as in the unit tests.
# pyright: reportAny=false

import importlib.util
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "skills" / "session-harvest" / "scripts" / "harvest.py"


def main() -> int:
    spec = importlib.util.spec_from_file_location("harvest", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    harvest = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = harvest
    spec.loader.exec_module(harvest)
    table = harvest.process_table(harvest.LiveRunner())
    sockets = harvest.sockets(harvest.LiveRunner(), table)
    if not table:
        print("processes: the listing is empty", file=sys.stderr)
    if not sockets.get("available"):
        print(f"sockets: unavailable, {sockets.get('why', 'no reason given')}", file=sys.stderr)
    if not table or not sockets.get("available"):
        return 1
    print(f"{len(table)} processes, {len(sockets['listeners'])} listeners, {len(sockets['exposed'])} exposed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
