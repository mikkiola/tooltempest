"""Acceptance rows R-01, R-02, R-03, R-04 (pair, before), R-06, R-07 (standard library only)."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from acc_common import (BAD, GOOD, ZERO, Repo, Tally, check, checker, checker_without_rule, head,  # noqa: E402
                        installed_mac, ref_state)
from helpers import CHECKER_FILE  # noqa: E402


@check("R-01")
def r01():
    t, repo = Tally(), Repo()
    try:
        repo.git("checkout", "-q", "-b", "feat")
        files = {"planted/%s.py" % code: src for code, src in checker.PLANTED.items()}
        files["planted/syntax.py"] = "def f(:\n"
        sha = repo.commit_files(files, "planted")
        code, out = repo.ci("--base", repo.p0, "--head", sha)
        t.expect("the run is BLOCKED", code == 1, out)
        for rule in checker.BLOCKING_RULES:
            t.expect("rule %s blocks its example under its own code" % rule,
                     "planted/%s.py" % rule in out and ("planted/%s.py:" % rule) in out and " %s " % rule in out)
        t.expect("a syntax error blocks", "planted/syntax.py" in out and "invalid-syntax" in out)
        t.expect("the output prints the rule list and the Ruff version",
                 "ruff %s" % checker.RUFF_VERSION in out and "PLE2514" in out, out)
        repo.git("checkout", "-q", "-b", "ok", repo.p0)
        good = {"ok/clean.py": GOOD, "ok/style.py": "import os\nx=1\n"}
        good.update({"ok/work_%s.py" % c: s for c, s in checker.WORKING_EXAMPLES.items()})
        sha = repo.commit_files(good, "working")
        code, out = repo.ci("--base", repo.p0, "--head", sha)
        t.expect("clean, style-only and the six working examples go out", code == 0, out)
        repo.git("checkout", "-q", "-b", "rr", repo.p0)
        sha = repo.commit_files({"rr.py": "class C:\n    def __rrshift__(self, o):\n        return 1\n"
                                          "import sys\nprint >> C()\n"}, "f633")
        code, out = repo.ci("--base", repo.p0, "--head", sha)
        t.expect("an F633 example with a custom __rrshift__ is blocked (OD-13)", code == 1 and "F633" in out, out)
    finally:
        repo.cleanup()
    return t.ok


@check("R-02")
def r02():
    t, repo = Tally(), Repo()
    try:
        repo.git("checkout", "-q", "-b", "feat")
        repo.commit_files({"a.py": BAD}, "break")
        repo.commit_files({"a.py": GOOD}, "fix")
        code, out = repo.ci("--base", repo.p0, "--head", head(repo))
        t.expect("breakage in an intermediate commit is rejected", code == 1 and "a.py" in out, out)
        repo.git("checkout", "-q", "-b", "second", repo.p0)
        repo.commit_files({"b.py": BAD}, "second branch")
        code, out = repo.ci("--base", repo.p0, "--head", head(repo))
        t.expect("breakage in a second branch is rejected", code == 1, out)
        repo.git("checkout", "-q", "-b", "side", repo.p0)
        repo.commit_files({"s.py": BAD}, "side")
        repo.git("checkout", "-q", "-b", "m", repo.p0)
        repo.commit_files({"x.py": GOOD}, "x")
        repo.git("merge", "-q", "--no-ff", "-m", "merge", "side")
        code, out = repo.ci("--base", repo.p0, "--head", head(repo))
        t.expect("breakage that a merge takes from its second parent is rejected", code == 1 and "s.py" in out, out)
        repo.git("checkout", "-q", "-b", "clean", repo.p0)
        sha = repo.commit_files({"c.py": GOOD}, "clean")
        repo.write("c.py", BAD)
        repo.stage("d.py", BAD)
        code, out = repo.ci("--base", repo.p0, "--head", sha)
        t.expect("edits on disk and in the index do not change the verdict", code == 0, out)
    finally:
        repo.cleanup()
    return t.ok


@check("R-03")
def r03():
    t, mac = Tally(), installed_mac()
    try:
        mac.git("checkout", "-q", "-b", "x")
        sha = mac.commit({"pkg/a.py": GOOD + BAD}, "broken")
        code, out = mac.push("origin", "x")
        run_id = mac.runs()[-1]["run"]
        t.expect("the rejection names run ID, commit, file, line and rule",
                 code != 0 and run_id in out and sha[:12] in out and "pkg/a.py:3" in out and "F821" in out, out)
        t.expect("the remote ref does not move", mac.remote_ref("refs/heads/x") is None)
        mac.commit({"pkg/a.py": GOOD}, "fixed")
        mac.git("reset", "-q", "--hard", "HEAD")
        code, out = mac.push("origin", "x", "--force")
        runs = mac.runs()
        t.expect("each run adds a line with run ID, date, verdict, files and seconds",
                 len(runs) == 2 and all(set(r) == {"run", "date", "verdict", "files", "seconds"} for r in runs), runs)
        # trial from planted lines
        import json
        path = os.path.join(mac.common, "codecheck", "runs.jsonl")
        with open(path, "w") as handle:
            for rid, verdict in (("P1", "BLOCKED"), ("P2", "BLOCKED"), ("P3", "NOT CHECKED"), ("P4", "PASS")):
                handle.write(json.dumps({"run": rid, "date": "d", "verdict": verdict, "files": 1,
                                         "seconds": 0.1}) + "\n")
        cases = os.path.join(mac.tmp, "cases.md")
        with open(cases, "w") as handle:
            handle.write("| Case | Date | Kind | Cause | Owner decision | Reason |\n|---|---|---|---|---|---|\n"
                         "| P2 wrongly blocked | d | false block | F633 | keep | r |\n")
        proc = mac.run([sys.executable, "-B", "scripts/codecheck_launch.py", "trial", "--cases", cases])
        t.expect("trial counts one confirmed finding, one false block and one NOT CHECKED run",
                 "confirmed findings 1; false blocks 1; NOT CHECKED 1" in proc.stdout.decode(), proc.stdout)
    finally:
        mac.cleanup()
    # the install step stops: core.hooksPath, and a foreign hook
    from helpers import MacRepo
    for label in ("hooksPath", "foreign hook"):
        mac = MacRepo()
        try:
            hook = os.path.join(mac.common, "hooks", "pre-push")
            if label == "hooksPath":
                mac.git("config", "core.hooksPath", "/nonexistent-hooks")
            else:
                with open(hook, "w") as handle:
                    handle.write("#!/bin/sh\n# mine\nexit 0\n")
                os.chmod(hook, 0o755)
            before = open(hook).read() if os.path.exists(hook) else None
            code, out = mac.install(check=False)
            wrote = [n for n in ("run", "objects.py") if os.path.exists(os.path.join(mac.common, "codecheck", n))]
            hook_after = open(hook).read() if os.path.exists(hook) else None
            t.expect("install stops with %s, writes nothing and leaves the hook as it was" % label,
                     code != 0 and not wrote and before == hook_after, out)
        finally:
            mac.cleanup()
    return t.ok


@check("R-04", "pair")
def r04_pair():
    t = Tally()
    from helpers import MacRepo
    old = checker_without_rule(CHECKER_FILE.read_text(), "PLE0643")
    files = MacRepo.published_files()
    files["scripts/codecheck.py"] = old
    mac = MacRepo(files)
    try:
        code, out = mac.install(check=False)
        t.expect("the fixture P0 installs", code == 0, out)
        d0 = mac.p0
        mac.git("checkout", "-q", "-b", "stage")
        d1 = mac.commit({"scripts/codecheck.py": CHECKER_FILE.read_bytes()}, "D1: the checker blocks PLE0643")
        mac.git("checkout", "-q", "-b", "x")
        xsha = mac.commit({"x.py": "print([1, 2, 3][5])\n"}, "X: only the new rule blocks it")
        mac.git("branch", "-f", "main", d1)
        proc = mac.run(["git", "push", "origin", "main", "x"], check=False)
        out = (proc.stdout + proc.stderr).decode()
        t.expect("one push updates the default branch to D1 and the branch X (Mac verdict: judged by C = D0)",
                 proc.returncode == 0 and d0[:12] in out and "CODE CHECK PASS" in out, out)
        t.expect("the remote holds both refs", mac.remote_ref("refs/heads/main") == d1
                 and mac.remote_ref("refs/heads/x") == xsha)
        ci = mac.run([sys.executable, "-B", "scripts/codecheck_launch.py", "ci", "--repo", mac.work, "--checker", d1,
                      "--ruff-envs", os.path.join(mac.common, "codecheck", "ruff"), "--ref", "refs/heads/x",
                      "--before", ZERO, "--after", xsha, "--default-branch", "main"], check=False)
        cout = (ci.stdout + ci.stderr).decode()
        t.expect("the ci entry point judges X with C = D1 and blocks it", ci.returncode == 1 and d1[:12] in cout, cout)
        ci2 = mac.run([sys.executable, "-B", "scripts/codecheck_launch.py", "ci", "--repo", mac.work, "--checker", d0,
                       "--ruff-envs", os.path.join(mac.common, "codecheck", "ruff"), "--ref", "refs/heads/main",
                       "--before", d0, "--after", d1, "--default-branch", "main"], check=False)
        t.expect("for the default branch it prints C = D0", d0[:12] in (ci2.stdout + ci2.stderr).decode()
                 and ci2.returncode == 0, ci2.stdout)
        print("  info X verdicts: Mac PASS with C=%s; ci BLOCKED with C=%s (no equality required, OD-15)"
              % (d0[:12], d1[:12]))
    finally:
        mac.cleanup()
    return t.ok


@check("R-04", "before")
def r04_before():
    t = Tally()
    from helpers import MacRepo
    a = installed_mac()
    try:
        a.git("checkout", "-q", "-b", "x")
        t1 = a.commit({"a.py": GOOD}, "t1")
        code, out = a.push("origin", "x")
        t.expect("A pushes X", code == 0, out)
        b_dir = os.path.join(a.tmp, "b")
        a.run(["git", "clone", "-q", "--no-local", "--single-branch", a.remote, b_dir], cwd=a.tmp)
        held_a = a.run(["git", "cat-file", "-e", t1], check=False).returncode
        held_b = a.run(["git", "-C", b_dir, "cat-file", "-e", t1], check=False).returncode
        t.expect("A holds T1 and B does not", (held_a, held_b) == (0, 1), (held_a, held_b))
        # forced push of X from A: gets a verdict
        a.git("reset", "-q", "--hard", "main")
        a.commit({"a.py": GOOD, "b.py": GOOD}, "t2")
        code, out = a.push("origin", "x", "--force")
        t.expect("a forced push of X from A gets a verdict", "CODE CHECK PASS" in out and code == 0, out)
        a.git("push", "-q", "--force", "origin", "%s:refs/heads/x" % t1, check=False)
        # B: install, then the same forced push
        a_work = a.work
        b = MacRepo.__new__(MacRepo)
        b.__dict__.update(a.__dict__)
        b.work, b.common = b_dir, os.path.join(b_dir, ".git")
        b.run(["git", "config", "commit.gpgsign", "false"], cwd=b_dir)
        b.run(["git", "config", "user.email", "t@example.invalid"], cwd=b_dir)
        b.run(["git", "config", "user.name", "t"], cwd=b_dir)
        shutil_copy_scripts(a_work, b_dir)
        code, out = b.install(check=False)
        t.expect("B installs", code == 0, out)
        b.run(["git", "checkout", "-q", "-b", "mine"], cwd=b_dir)
        b.commit({"c.py": GOOD}, "mine")
        before = ref_state(b)
        proc = b.run(["git", "push", "--force", "origin", "mine:x"], check=False, cwd=b_dir)
        out = (proc.stdout + proc.stderr).decode()
        t.expect("the same push from B ends NOT CHECKED with the object name and `git fetch origin`",
                 proc.returncode != 0 and "NOT CHECKED" in out and t1 in out and "git fetch origin" in out, out)
        t.expect("the remote ref did not move", a.remote_ref("refs/heads/x") == t1)
        t.expect("no local ref changed", ref_state(b)[0] == before[0])
        t.expect("the text prints the exact fetch for the ref", "git fetch origin refs/heads/x" in out, out)
        b.run(["git", "fetch", "-q", "origin"], cwd=b_dir)
        held_plain = b.run(["git", "cat-file", "-e", t1], check=False, cwd=b_dir).returncode
        t.expect("in a single-branch clone a plain `git fetch origin` does not bring the old tip (known limit)",
                 held_plain == 1, held_plain)
        b.run(["git", "fetch", "-q", "origin", "refs/heads/x"], cwd=b_dir)
        proc = b.run(["git", "push", "--force", "origin", "mine:x"], check=False, cwd=b_dir)
        t.expect("after `git fetch origin` the push gets the same verdict as from A",
                 proc.returncode == 0 and b"CODE CHECK PASS" in proc.stderr + proc.stdout,
                 (proc.stdout + proc.stderr).decode())
        proc = b.run(["git", "push", "origin", "mine:newbranch"], check=False, cwd=b_dir)
        t.expect("a new branch (null object name) from B excludes nothing and gets a verdict",
                 proc.returncode == 0 and b"CODE CHECK PASS" in proc.stderr + proc.stdout)
        b.run(["git", "update-ref", "-d", "refs/remotes/origin/x"], cwd=b_dir, check=False)
        b.run(["git", "gc", "-q", "--prune=now"], cwd=b_dir, check=False)
        ci = b.run([sys.executable, "-B", os.path.join(b_dir, "scripts", "codecheck_launch.py"), "ci", "--repo", b_dir,
                    "--checker", head_of(b, "main"), "--ruff-envs", os.path.join(b.common, "codecheck", "ruff"),
                    "--ref", "refs/heads/y", "--before", "5" * 40, "--after", head_of(b, "mine"),
                    "--default-branch", "main"], check=False, cwd=b_dir)
        cout = (ci.stdout + ci.stderr).decode()
        t.expect("ci given a previous head that its clone does not hold ends NOT CHECKED with the name, no fetch",
                 ci.returncode == 2 and "5" * 40 in cout and "git fetch" not in cout, cout)
    finally:
        a.cleanup()
    return t.ok


def head_of(mac, ref):
    return mac.run(["git", "rev-parse", ref], cwd=mac.work).stdout.decode().strip()


def shutil_copy_scripts(src, dst):
    """The clone B holds the published files already; nothing to copy. Kept explicit for the reader."""
    for rel in ("scripts/codecheck.py", "scripts/codecheck_launch.py", "scripts/tooling_core/objects.py"):
        with open(os.path.join(src, rel), "rb") as one, open(os.path.join(dst, rel), "rb") as two:
            assert one.read() == two.read(), rel


@check("R-06")
def r06():
    t, repo = Tally(), Repo()
    try:
        repo.git("checkout", "-q", "-b", "feat")
        sha = repo.commit_files({"a.py": "print(nope)  # noqa\n", "b.py": "# ruff: noqa\nprint(nope)\n"}, "suppressed")
        code, out = repo.ci("--base", repo.p0, "--head", sha)
        t.expect("breakage with a suppression comment is rejected", code == 1 and "a.py" in out and "b.py" in out, out)
        repo.git("checkout", "-q", "-b", "cfg", repo.p0)
        sha = repo.commit_files({"c.py": BAD, "ruff.toml": "[lint]\nignore = [\"F821\"]\n",
                                 "pyproject.toml": "[tool.ruff.lint]\nignore = [\"F821\"]\n"}, "config")
        code, out = repo.ci("--base", repo.p0, "--head", sha)
        t.expect("breakage with a local configuration is rejected", code == 1 and "c.py" in out, out)
    finally:
        repo.cleanup()
    return t.ok


@check("R-04", "pr")
def r04_pr():
    t, repo = Tally(), Repo()
    try:
        repo.git("checkout", "-q", "-b", "feat")
        broken = repo.commit_files({"a.py": BAD}, "broken")
        code, out = repo.ci("--base", repo.p0, "--head", head(repo))
        t.expect("breakage between base and head blocks and names the commit", code == 1 and broken[:12] in out, out)
        t.expect("the output prints C, the checked SHA and the base SHA",
                 repo.p0[:12] in out and head(repo) in out and ("base %s" % repo.p0) in out, out)
        base = head(repo)
        repo.commit_files({"b.py": GOOD}, "good")
        code, out = repo.ci("--base", base, "--head", head(repo))
        t.expect("breakage that the base already holds is not selected", code == 0, out)
        repo.git("checkout", "-q", "-b", "fork", repo.p0)
        repo.commit_files({"f.py": GOOD}, "fork")
        fork = head(repo)
        repo.git("checkout", "-q", "main")
        repo.commit_files({"m.py": BAD}, "main broke")
        code, out = repo.ci("--base", head(repo), "--head", fork)
        t.expect("breakage that the default branch gained after the fork is not selected", code == 0, out)
        repo.git("checkout", "-q", "-b", "other", repo.p0)
        repo.commit_files({"o.py": BAD}, "other")
        other = head(repo)
        repo.git("checkout", "-q", "-b", "topic", other)
        repo.commit_files({"t.py": BAD}, "topic")
        code, out = repo.ci("--base", other, "--head", head(repo))
        t.expect("a base that is another branch selects only the commits of the head",
                 code == 1 and "t.py" in out and "o.py" not in out, out)
        repo.git("checkout", "-q", "-b", "side", repo.p0)
        repo.commit_files({"s.py": BAD}, "side")
        repo.git("checkout", "-q", "-b", "mergeto", repo.p0)
        repo.commit_files({"x.py": GOOD}, "x")
        repo.git("merge", "-q", "--no-ff", "-m", "merge", "side")
        code, out = repo.ci("--base", repo.p0, "--head", head(repo))
        t.expect("a merge commit is checked and second-parent breakage is found", code == 1 and "s.py" in out, out)
        code, out = repo.ci("--base", repo.p0, "--head", repo.p0)
        t.expect("an empty range passes through the checker of C", code == 0, out)
        missing = "3" * 40
        code, out = repo.ci("--base", missing, "--head", repo.p0)
        t.expect("a missing base object ends NOT CHECKED with its name", code == 2 and missing in out, out)
        code, out = repo.ci("--base", repo.p0, "--head", missing)
        t.expect("a missing head object ends NOT CHECKED with its name", code == 2 and missing in out, out)
    finally:
        repo.cleanup()
    return t.ok
