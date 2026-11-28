"""Count anonymous record shapes in a module: parameters as well as returns.

The pilot measured returns only, which is how a tuple parameter survived the pass unseen.

    python3 count_shapes.py <module.py> [<module.py> ...]
"""

import argparse
import ast
import io
import signal
import sys
from pathlib import Path
from typing import TypeGuard

# Both predicates return a TypeGuard, since True implies the annotation exists: the callers then
# `ast.unparse` it without the type checker reading it as possibly None.


def anon_tuple(node: ast.expr | None) -> TypeGuard[ast.expr]:
    """True for tuple[...] / list[tuple[...]] annotations with more than one distinct element type."""
    if node is None:
        return False
    if isinstance(node, ast.Subscript):
        base = ast.unparse(node.value)
        if base in {"tuple", "Tuple"}:
            inner = node.slice
            if isinstance(inner, ast.Tuple):
                parts = [ast.unparse(e) for e in inner.elts]
                # tuple[str, ...] is a homogeneous collection, not a record
                return "Ellipsis" not in parts and "..." not in parts
            return False
        if base in {"list", "List", "Sequence", "Iterable", "Iterator"}:
            return anon_tuple(node.slice)
    return False


def dict_annotation(node: ast.expr | None) -> TypeGuard[ast.expr]:
    if node is None or not isinstance(node, ast.Subscript):
        return False
    return ast.unparse(node.value) in {"dict", "Dict", "Mapping", "MutableMapping"}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("module", type=Path, nargs="+", help="the module(s) to count shapes in")
    modules = ap.parse_args().module
    for path in modules:
        if len(modules) > 1:
            print(f"\n=== {path}")
        count_one(path)


def count_one(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))

    ret_hits: list[str] = []
    param_hits: list[str] = []
    dict_param_hits: list[str] = []
    dict_field_hits: list[str] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            if anon_tuple(node.returns):
                ret_hits.append(f"{node.name} -> {ast.unparse(node.returns)}")
            args = [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]
            for arg in args:
                if anon_tuple(arg.annotation):
                    param_hits.append(f"{node.name}({arg.arg}: {ast.unparse(arg.annotation)})")
                elif dict_annotation(arg.annotation):
                    dict_param_hits.append(f"{node.name}({arg.arg}: {ast.unparse(arg.annotation)})")
        elif isinstance(node, ast.AnnAssign) and dict_annotation(node.annotation):
            dict_field_hits.append(f"{ast.unparse(node.target)}: {ast.unparse(node.annotation)}")

    for label, hits in (
        ("anonymous tuple RETURNS", ret_hits),
        ("anonymous tuple PARAMETERS", param_hits),
        ("dict parameters", dict_param_hits),
        ("dict fields/annotated assignments", dict_field_hits),
    ):
        print(f"\n{label}: {len(hits)}")
        for hit in hits:
            print(f"  {hit}")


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
