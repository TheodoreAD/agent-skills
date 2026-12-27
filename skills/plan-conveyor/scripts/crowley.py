#!/usr/bin/env python3
"""Crowley: the page where a person answers what their sessions ask, and the commands behind it.

He is named after the demon of the crossroads, since that is where one decides. The commands are those of
`desk.py`, the module that holds them, which was the command's name until 2026-12-27 and still runs:

    crowley.py open            # the page, in the browser
    crowley.py wait 427        # a session waits for its own question; ends with the answer
    crowley.py --help          # the others
"""

import io
import sys

import desk

if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(desk.main())
