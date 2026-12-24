"""Acceptance rows of Sprint 2: R-09, R-09 attempts, R-10, R-11 candidate, R-12 (standard library only)."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from acc_common import CHECKS, Tally, check  # noqa: E402
from helpers import (BAD, CHECKER_FILE, GOOD, REPO_ROOT, MacRepo, Repo, checker, clean_env,  # noqa: E402
                     wheelhouse)

SKILL = REPO_ROOT / "skills" / "verify" / "SKILL.md"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "code-check.yml"


def _tests(names):
    import test_sprint2
    suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(n, test_sprint2) for n in names)
    result = unittest.TextTestRunner(stream=sys.stdout, verbosity=1).run(suite)
    return result.wasSuccessful()


@check("R-09", None)
def r09():
    ok = _tests(["ChangedTests"])
    print("NOT COVERED: exit 4 of changed; it belongs to E-01 to E-04, which are not built")
    print("NOT COVERED: an exit 0 with a WARNING line is not read as the check being off; changed prints no such "
          "line without the journal of E-01, and the wrapper of OD-10 that reads it is not built")
    return ok


@check("R-09", "attempts")
def r09_attempts():
    return _tests(["ChangedTests.test_attempts", "ChangedTests.test_a_run_without_session_leaves_the_attempts_untouched"])


def _grep_count(pattern, text):
    return len([line for line in text.split("\n") if re.search(pattern, line)])


def _matches(body):
    """The pattern of the skill for a Ruff configuration in `pyproject.toml`, applied as grep -E does."""
    pattern = re.search(r"xargs -0 grep -lE '([^']+)'", SKILL.read_text(encoding="utf-8")).group(1)
    done = subprocess.run(["grep", "-cE", pattern], input=body.encode(), capture_output=True)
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
    t.expect("the detection commands of the skill take only the three names", _tests(["SkillConfigTests"]))
    return t.ok


def _push_from_the_mac(checker_text):
    """Push a commit that changes the checker through the installed hook. Returns (exit code, output)."""
    mac = MacRepo()
    try:
        mac.install()
        mac.git("checkout", "-q", "-b", "topic")
        mac.commit({"scripts/codecheck.py": checker_text}, "a checker that fails its self-test")
        return mac.push("origin", "topic")
    finally:
        mac.cleanup()


def _steps():
    """{first word of the step name: (text of the step, its run block)} of the workflow."""
    steps = {}
    for part in WORKFLOW.read_text(encoding="utf-8").split("      - name: ")[1:]:
        block = part.split("        run: |\n", 1)[1]
        steps[part.split()[0]] = (part, "\n".join(line[10:] for line in block.split("\n")))
    return steps


def _job(repo, steps, **event):
    """Run the three run blocks as the runner does (`bash -e`). Without `event`: a push of HEAD to a new branch."""
    temp = tempfile.mkdtemp(prefix="codecheck-job-")
    try:
        env = clean_env({"HOME": temp, "RUNNER_TEMP": temp, "GITHUB_ENV": os.path.join(temp, "env"),
                         "PIP_NO_INDEX": "1", "PIP_FIND_LINKS": wheelhouse(), "PIP_DISABLE_PIP_VERSION_CHECK": "1",
                         "EVENT": "push", "REF": "refs/heads/topic", "BEFORE": "0" * 40,
                         "AFTER": repo.git("rev-parse", "HEAD"), "DEFAULT": "main", "PR_BASE": ""})
        env.update(event)
        logs, codes = {}, {}
        for name in ("Choose", "Judge", "Candidate"):
            done = subprocess.run(["bash", "-e", "-c", steps[name][1]], cwd=repo.root, env=env, capture_output=True)
            logs[name] = (done.stdout + done.stderr).decode("utf-8", "replace")
            codes[name] = done.returncode
            if name == "Choose" and done.returncode == 0:
                with open(env["GITHUB_ENV"]) as handle:
                    env.update(dict(line.strip().split("=", 1) for line in handle if "=" in line))
        return codes, logs
    finally:
        shutil.rmtree(temp, ignore_errors=True)


@check("R-11", "candidate")
def r11_candidate():
    t, steps, repo = Tally(), _steps(), Repo()
    try:
        t.expect("the candidate step runs always()", "\n        if: always()\n" in steps["Candidate"][0])
        t.expect("the judge step has no continue-on-error", "continue-on-error" not in steps["Judge"][0])
        repo.git("update-ref", "refs/remotes/origin/main", repo.p0)
        text = CHECKER_FILE.read_text(encoding="utf-8")
        clean = 'CLEAN = "def f(a):\\n    return a + 1\\n"'
        assert clean in text
        repo.git("checkout", "-q", "-b", "both", repo.p0)
        broken = repo.commit_files({"a.py": BAD, "scripts/codecheck.py": text.replace(clean, 'CLEAN = "print(nope)"')},
                                   "breakage and a checker that fails its self-test")
        codes, logs = _job(repo, steps)
        judge, candidate = logs["Judge"], logs["Candidate"]
        t.expect("the judge blocks and prints C and the checked SHA",
                 codes["Judge"] == 1 and "BLOCKED" in judge and repo.p0 in judge and broken in judge, judge)
        line = "CANDIDATE FAIL %s ruff %s" % (broken, checker.RUFF_VERSION)
        t.expect("the candidate fails in the same job, with the SHA and its Ruff version",
                 codes["Candidate"] != 0 and line in candidate and "SELFTEST FAILED" in candidate, candidate)
        passing = "import unittest\n\n\nclass T(unittest.TestCase):\n    def test(self):\n        pass\n"
        failing = passing.replace("pass\n", "self.fail()\n")
        for label, files, verdict in (
                ("a change of other files runs no candidate", {"b.py": GOOD}, "SKIP"),
                ("a change of the checker runs self-test and tests",
                 {"scripts/codecheck.py": text + "# x\n", "tests/codecheck/test_x.py": passing}, "PASS"),
                ("a failing test of the candidate fails it", {"tests/codecheck/test_x.py": failing}, "FAIL"),
                ("a change of the launcher runs it", {"scripts/codecheck_launch.py": "# x\n"}, "FAIL"),
                ("a change of the reader runs it", {"scripts/tooling_core/objects.py": "# x\n"}, "FAIL"),
                ("a change of the workflow runs it", {".github/workflows/code-check.yml": "# x\n"}, "FAIL")):
            repo.git("checkout", "-q", "-B", "topic", repo.p0)
            repo.commit_files(files, label)
            codes, logs = _job(repo, steps)
            t.expect(label, ("CANDIDATE %s " % verdict) in logs["Candidate"]
                     and (codes["Candidate"] == 0) == (verdict != "FAIL"), logs["Candidate"])
        repo.git("checkout", "-q", "-B", "topic", repo.p0)
        changed = repo.commit_files({"scripts/codecheck_launch.py": "# x\n"}, "checker change")
        for label, event in (
                ("a pull request selects from its base", {"EVENT": "pull_request", "PR_BASE": repo.p0}),
                ("a push to the default branch selects from the previous head",
                 {"REF": "refs/heads/main", "BEFORE": repo.p0}),
                ("a push to an existing branch selects from its previous head", {"BEFORE": repo.p0})):
            _codes, logs = _job(repo, steps, **event)
            t.expect(label, "CANDIDATE FAIL %s " % changed in logs["Candidate"], logs["Candidate"])
        later = repo.commit_files({"c.py": GOOD}, "later")
        _codes, logs = _job(repo, steps, BEFORE=changed)
        t.expect("a change before the previous head is not selected", "CANDIDATE SKIP %s" % later in logs["Candidate"],
                 logs["Candidate"])
        repo.git("checkout", "-q", "-B", "side", repo.p0)
        repo.commit_files({"scripts/codecheck.py": text + "# side\n"}, "side change")
        repo.git("checkout", "-q", "-B", "topic", repo.p0)
        repo.commit_files({"d.py": GOOD}, "other work")
        repo.git("merge", "-q", "--no-ff", "-s", "ours", "-m", "drop the side change", "side")
        _codes, logs = _job(repo, steps)
        t.expect("a checker change on a side branch that the merge dropped runs the candidate",
                 "CANDIDATE SKIP" not in logs["Candidate"] and "CANDIDATE " in logs["Candidate"], logs["Candidate"])
        for path in ("tests/tooling/test_objects.py", "tests/tooling/tooling_helpers.py"):
            repo.git("checkout", "-q", "-B", "topic", repo.p0)
            repo.commit_files({path: passing}, "reader test")
            _codes, logs = _job(repo, steps)
            t.expect("a change of the reader's tests runs the candidate (%s)" % os.path.basename(path),
                     "CANDIDATE SKIP" not in logs["Candidate"] and "CANDIDATE " in logs["Candidate"],
                     logs["Candidate"])
        code, output = _push_from_the_mac(text.replace(clean, 'CLEAN = "print(nope)"'))
        t.expect("a push from the Mac runs no candidate", code == 0 and "CODE CHECK PASS" in output
                 and "SELFTEST" not in output, output)
    finally:
        repo.cleanup()
    return t.ok


for _key in (("R-09", None), ("R-09", "attempts"), ("R-10", None), ("R-11", "candidate")):
    assert CHECKS[_key] is not None


def case_rows(text):
    """The rows of the case file that have a kind: six cells each."""
    rows = []
    for line in text.split("\n"):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.strip().startswith("|") and len(cells) >= 3 and cells[2].lower() in ("missed breakage", "false block"):
            rows.append(cells)
    return rows


@check("R-12")
def r12(copy=None):
    t = Tally()
    if not t.expect("the path of the disposable copy is given", copy):
        return False
    done = subprocess.run(["git", "-C", copy, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                          capture_output=True, env=clean_env())
    path = os.path.join(copy, "docs", "code-check-cases.md")
    if not t.expect("the copy is a repository with a case file",
                    done.returncode == 0 and os.path.isfile(path)):
        return False
    log = os.path.join(done.stdout.decode().strip(), "codecheck", "runs.jsonl")
    blocked = []
    if os.path.isfile(log):
        with open(log, encoding="utf-8") as handle:
            blocked = [row["run"] for row in map(json.loads, handle) if row.get("verdict") == "BLOCKED"]
    with open(path, encoding="utf-8") as handle:
        rows = case_rows(handle.read())
    filled = [r for r in rows if len(r) == 6 and all(r)]
    t.expect("every case row has all six columns filled", rows and len(filled) == len(rows), rows)
    t.expect("a missed breakage row", any(r[2].lower() == "missed breakage" for r in filled))
    t.expect("a false block row that starts with the run ID of a BLOCKED line",
             any(r[2].lower() == "false block" and any(r[0].startswith(i) for i in blocked) for r in filled),
             blocked)
    return t.ok
