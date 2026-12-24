#!/usr/bin/env python3
"""Acceptance rows of the code check SPEC (standard library only).

Usage: python3 -B tests/codecheck/acceptance.py ID [NAME]
       python3 -B tests/codecheck/acceptance.py R-12 COPY

Each row builds a disposable repository, runs the real launcher (`ci`) or hook against it, and prints what it
saw. A row with no NAME runs every sub-check of the ID. A sub-check that is not built yet fails; it never
skips. Exit 0 means every selected check passed. The rows do not touch this repository or any consumer.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from acc_common import CHECKS, check  # noqa: E402,F401
import acc_rows_a  # noqa: E402,F401
import acc_rows_b  # noqa: E402,F401
import acc_rows_c  # noqa: E402,F401


def run(row_id, name):
    keys = sorted((k for k in CHECKS if k[0] == row_id and (name is None or k[1] == name)),
                  key=lambda k: k[1] or "")
    if not keys:
        print("unknown row or sub-check: %s %s" % (row_id, name or ""))
        return False
    passed = True
    for key in keys:
        print(" ".join(part for part in key if part))
        func = CHECKS[key]
        if func is None:
            print("  FAIL not built")
            passed = False
        else:
            passed &= bool(func())
    return passed


def main(argv):
    if not argv or len(argv) > 2:
        print("usage: acceptance.py ID [NAME], or acceptance.py R-12 COPY")
        return 64
    name = argv[1] if len(argv) == 2 else None
    if argv[0] == "R-12":   # the argument is the disposable copy that holds the two decided cases
        print("R-12")
        ok = CHECKS[("R-12", None)](name)
    else:
        ok = run(argv[0], name)
    print("ACCEPTANCE %s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
