"""Acceptance rows of Sprint 2: R-09, R-09 attempts, R-10 (standard library only)."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from acc_common import CHECKS, Tally, check  # noqa: E402
from helpers import REPO_ROOT  # noqa: E402

SKILL = REPO_ROOT / "skills" / "verify" / "SKILL.md"
# The pattern of the skill for a Ruff configuration in `pyproject.toml`, applied by the script as grep -E does.
PATTERN = r"^[[:space:]]*\[tool\.ruff(\]|\.)"


def _tests(names):
    import test_sprint2
    suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(n, test_sprint2) for n in names)
    result = unittest.TextTestRunner(stream=sys.stdout, verbosity=1).run(suite)
    return result.wasSuccessful()


@check("R-09", None)
def r09():
    return _tests(["ChangedTests"])


@check("R-09", "attempts")
def r09_attempts():
    return _tests(["ChangedTests.test_attempts", "ChangedTests.test_a_run_without_session_leaves_the_attempts_untouched"])


def _grep_count(pattern, text):
    return len([line for line in text.split("\n") if re.search(pattern, line)])


def _matches(body):
    done = subprocess.run(["grep", "-cE", PATTERN], input=body.encode(), capture_output=True)
    return done.stdout.decode().strip() != "0"


@check("R-10", None)
def r10():
    t, text = Tally(), SKILL.read_text(encoding="utf-8")
    t.expect("no --fix in the skill", "--fix" not in text)
    t.expect("fix by hand kept", _grep_count(r"(?i)manual fix|by hand", text) >= 1)
    t.expect("one observation paragraph", text.count("one observation") >= 1)
    t.expect("codecheck/run step named", "codecheck/run" in text)
    t.expect("configuration names named", all(n in text for n in ("ruff.toml", "tool.ruff")))
    t.expect("indented [tool.ruff.lint] accepted", _matches("  [tool.ruff.lint]\n"))
    t.expect("[tool.ruff_extra] refused", not _matches("[tool.ruff_extra]\n"))
    t.expect("a file without a section refused", not _matches("[project]\nname = 'x'\n"))
    return t.ok


for _key in (("R-09", None), ("R-09", "attempts"), ("R-10", None)):
    assert CHECKS[_key] is not None
