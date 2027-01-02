"""pytest plugin: which programs the tests start, how often and how long each takes."""

import collections
import subprocess
import time
from pathlib import Path

COUNT: collections.Counter = collections.Counter()
SPENT: collections.Counter = collections.Counter()
_real_init = subprocess.Popen.__init__
_real_wait = subprocess.Popen.wait


def _name(args) -> str:
    words = [str(a) for a in args] if isinstance(args, (list, tuple)) else str(args).split()
    first = Path(words[0]).name.lower().removesuffix(".exe")
    if first == "git":
        rest = [w for i, w in enumerate(words[1:], 1) if not w.startswith("-") and words[i - 1] not in ("-C", "-c")]
        return f"git {rest[0] if rest else ''}"
    if first.startswith("python") and len(words) > 1:
        return f"python {Path(words[1]).name}"
    return first


def _init(self, args, *rest, **options):
    self._counted = (_name(args), time.perf_counter())
    _real_init(self, args, *rest, **options)


def _wait(self, *rest, **options):
    result = _real_wait(self, *rest, **options)
    counted = self.__dict__.pop("_counted", None)
    if counted:
        COUNT[counted[0]] += 1
        SPENT[counted[0]] += time.perf_counter() - counted[1]
    return result


subprocess.Popen.__init__ = _init
subprocess.Popen.wait = _wait


def pytest_terminal_summary(terminalreporter):
    terminalreporter.write_line(f"started {sum(COUNT.values())} programs, {sum(SPENT.values()):.0f} s")
    for name, spent in SPENT.most_common(15):
        terminalreporter.write_line(f"  {spent:7.1f} s {COUNT[name]:6d}  {name}")
