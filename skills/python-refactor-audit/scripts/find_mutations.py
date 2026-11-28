"""Every attribute assignment in a module, so 'is this record ever mutated' is a measurement.

python3 find_mutations.py <module.py> [<module.py> ...]
"""

import argparse
import ast
import io
import signal
import sys
from pathlib import Path


def mutations(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: list[str] = []
    for node in ast.walk(tree):
        targets: list[ast.expr] = []
        if isinstance(node, ast.Assign):
            targets = list(node.targets)
        elif isinstance(node, ast.AugAssign | ast.AnnAssign):
            targets = [node.target]
        # The target's own line: the statement's line in every ordinary case (only a target
        # parenthesised across lines differs, and then the target's line is the more precise one),
        # and an `ast.expr` always carries one, where a bare `ast.AST` from `walk` may not.
        found += [f"{t.lineno}: {ast.unparse(t)} = ..." for t in targets if isinstance(t, ast.Attribute)]
    return found


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("module", type=Path, nargs="+", help="the module(s) to list attribute assignments in")
    modules = ap.parse_args().module
    for path in modules:
        if len(modules) > 1:
            print(f"\n=== {path}")
        for line in mutations(path):
            print(line)


if __name__ == "__main__":
    # UTF-8 out whatever the console's code page: on Windows a pipe defaults to cp1252, and the
    # first `→` or `┐` printed raised UnicodeEncodeError (measured 2026-11-29). Inside the guard
    # because the setting is process-wide and the tests load this module by path.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="replace")
    # A cut pipe is the reader's decision, not this script's error: die on SIGPIPE (exit 141)
    # rather than print a BrokenPipeError traceback that reads as a crash. Inside the guard because
    # the disposition is process-wide and the tests load this module by path.
    if hasattr(signal, "SIGPIPE"):  # absent on Windows
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    main()
