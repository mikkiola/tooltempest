"""Tests of the code check checker and launcher (Sprint 1, item a).

These tests were written before the code (WR-6): whether the check blocks, passes or reports NOT CHECKED
is the central risk, so each verdict has a test that would fail if the check silently passed.
"""
from __future__ import annotations

import hashlib
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
from helpers import (BAD, GOOD, REPO_ROOT, READER_FILE, CodecheckTestCase, Repo, checker, launcher,  # noqa: E402
                     reader, ruff_envs)

# The blocking rules, listed independently of the checker. A change of the list must change this literal.
EXPECTED_RULES = (
    "F633", "F701", "F702", "F704", "F706", "F707", "F821", "F822", "F823",
    "PLE0100", "PLE0115", "PLE0117", "PLE0118", "PLE0241", "PLE0302", "PLE0303", "PLE0304", "PLE0305",
    "PLE0308", "PLE0309", "PLE0643", "PLE1132", "PLE1142", "PLE1300", "PLE1307", "PLE1507", "PLE1700",
    "PLE2514",
)
EXPECTED_RUFF = "0.17.7"
ZERO = "0" * 40


class RuleListTests(CodecheckTestCase):
    def test_rule_list_and_version_are_the_expected_literals(self):
        self.assertEqual(tuple(sorted(EXPECTED_RULES)), checker.BLOCKING_RULES)
        self.assertEqual(EXPECTED_RUFF, checker.RUFF_VERSION)
        self.assertEqual(set(EXPECTED_RULES), set(checker.PLANTED))

    def test_reader_constant_equals_the_reader_file(self):
        self.assertEqual(hashlib.sha256(READER_FILE.read_bytes()).hexdigest(), launcher.READER_SHA256)

    def test_selftest_passes_with_ruff(self):
        ruff = checker.locate_ruff(ruff_envs())
        out = io.StringIO()
        self.assertEqual([], checker.selftest(ruff, out), out.getvalue())

    def test_selftest_detects_a_ruff_that_blocks_nothing(self):
        out = io.StringIO()
        original = checker.run_ruff
        checker.run_ruff = lambda *a, **k: []
        try:
            failures = checker.selftest("unused", out)
        finally:
            checker.run_ruff = original
        self.assertTrue(failures)


class PushTests(CodecheckTestCase):
    def setUp(self):
        self.repo = Repo()
        self.addCleanup(self.repo.cleanup)
        self.repo.git("checkout", "-q", "-b", "feat")

    def check(self, *commits_after, before=None, **kw):
        after = self.repo.git("rev-parse", "HEAD")
        entry = self.repo.push("refs/heads/feat", before or ZERO, after)
        return self.repo.run_checker(refs=[entry], default_head=self.repo.p0, **kw)

    def test_breakage_in_a_pushed_commit_blocks_and_names_it(self):
        sha = self.repo.commit_files({"a/b.py": "x = 1\n" + BAD})
        result, out = self.check()
        self.assertVerdict(result, "BLOCKED")
        self.assertIn(sha[:12], out)
        self.assertIn("a/b.py:2 F821", out)
        self.assertEqual(1, result["files"])

    def test_clean_push_passes_and_counts_files(self):
        self.repo.commit_files({"a.py": GOOD, "b.pyi": "x: int\n", "c.txt": BAD})
        result, _ = self.check()
        self.assertVerdict(result, "PASS")
        self.assertEqual(2, result["files"])

    def test_a_fix_in_the_last_commit_does_not_hide_the_earlier_breakage(self):
        self.repo.commit_files({"a.py": BAD})
        self.repo.commit_files({"a.py": GOOD})
        result, _ = self.check()
        self.assertVerdict(result, "BLOCKED")

    def test_work_tree_and_index_are_not_read(self):
        self.repo.commit_files({"a.py": GOOD})
        self.repo.write("a.py", BAD)           # modified work tree
        self.repo.stage("b.py", BAD)           # staged, not committed
        result, _ = self.check()
        self.assertVerdict(result, "PASS")

    def test_suppression_comments_and_committed_config_are_ignored(self):
        self.repo.commit_files({
            "a.py": "print(nope)  # noqa\n",
            "b.py": "# ruff: noqa\nprint(nope)\n",
            "ruff.toml": "[lint]\nignore = [\"F821\"]\n",
            "pyproject.toml": "[tool.ruff.lint]\nignore = [\"F821\"]\n",
        })
        result, out = self.check()
        self.assertVerdict(result, "BLOCKED")
        self.assertIn("a.py:1 F821", out)
        self.assertIn("b.py:2 F821", out)

    def test_style_findings_do_not_block(self):
        self.repo.commit_files({"a.py": "import os\nx=1\n"})
        result, _ = self.check()
        self.assertVerdict(result, "PASS")

    def test_syntax_error_blocks(self):
        self.repo.commit_files({"a.py": "def f(:\n"})
        result, out = self.check()
        self.assertVerdict(result, "BLOCKED")
        self.assertIn("invalid-syntax", out)

    def test_symlink_named_py_is_not_a_python_file(self):
        self.repo.write("target.txt", BAD)
        os.symlink("target.txt", os.path.join(self.repo.root, "link.py"))
        self.repo.git("add", "--", "target.txt", "link.py")
        self.repo.commit("link")
        result, _ = self.check()
        self.assertVerdict(result, "PASS")
        self.assertEqual(0, result["files"])

    def test_deleted_ref_adds_nothing(self):
        result, _ = self.repo.run_checker(refs=[self.repo.push("refs/heads/feat", self.repo.p0, ZERO)],
                                          default_head=self.repo.p0)
        self.assertVerdict(result, "PASS")
        self.assertEqual(0, result["files"])

    def test_previous_head_not_held_is_not_checked_and_named(self):
        self.repo.commit_files({"a.py": GOOD})
        missing = "1" * 40
        entry = self.repo.push("refs/heads/feat", missing, self.repo.git("rev-parse", "HEAD"))
        result, _ = self.repo.run_checker(refs=[entry], default_head=self.repo.p0)
        self.assertVerdict(result, "NOT CHECKED", missing)
        self.assertIn("git fetch origin", result["reason"])

    def test_previous_head_not_held_on_github_does_not_suggest_fetch(self):
        self.repo.commit_files({"a.py": GOOD})
        missing = "1" * 40
        entry = self.repo.push("refs/heads/feat", missing, self.repo.git("rev-parse", "HEAD"))
        result, _ = self.repo.run_checker(refs=[entry], default_head=self.repo.p0, environment="github")
        self.assertVerdict(result, "NOT CHECKED", missing)
        self.assertNotIn("git fetch", result["reason"])

    def test_unknown_default_branch_is_not_checked_with_the_fix(self):
        self.repo.commit_files({"a.py": GOOD})
        entry = self.repo.push("refs/heads/feat", ZERO, self.repo.git("rev-parse", "HEAD"))
        result, _ = self.repo.run_checker(refs=[entry], default_head=None)
        self.assertVerdict(result, "NOT CHECKED", "git remote set-head origin -a")

    def test_push_to_default_with_null_previous_head_is_not_checked(self):
        entry = self.repo.push("refs/heads/main", ZERO, self.repo.p0, default=True)
        result, _ = self.repo.run_checker(refs=[entry])
        self.assertVerdict(result, "NOT CHECKED")

    def test_default_branch_push_excludes_only_the_previous_head(self):
        self.repo.git("checkout", "-q", "main")
        self.repo.commit_files({"a.py": BAD})
        entry = self.repo.push("refs/heads/main", self.repo.p0, self.repo.git("rev-parse", "HEAD"), True)
        result, _ = self.repo.run_checker(refs=[entry])
        self.assertVerdict(result, "BLOCKED")

    def test_missing_ruff_is_not_checked_when_there_is_something_to_check(self):
        self.repo.commit_files({"a.py": GOOD})
        result, _ = self.check(ruff_envs="/nonexistent/envs")
        self.assertVerdict(result, "NOT CHECKED", "Ruff")

    def test_empty_selection_passes_without_looking_for_ruff(self):
        self.repo.commit_files({"a.txt": "x\n"})
        result, _ = self.check(ruff_envs="/nonexistent/envs")
        self.assertVerdict(result, "PASS")
        self.assertEqual(0, result["files"])

    def test_wrong_ruff_version_is_not_checked(self):
        import tempfile
        with tempfile.TemporaryDirectory() as envs:
            bindir = os.path.join(envs, checker.RUFF_VERSION, "bin")
            os.makedirs(bindir)
            fake = os.path.join(bindir, "ruff")
            with open(fake, "w") as handle:
                handle.write("#!/bin/sh\necho 'ruff 0.0.1'\n")
            os.chmod(fake, 0o755)
            self.repo.commit_files({"a.py": GOOD})
            result, _ = self.check(ruff_envs=envs)
        self.assertVerdict(result, "NOT CHECKED", "0.0.1")

    def test_ruff_that_exits_zero_with_no_output_is_not_checked(self):
        import tempfile
        with tempfile.TemporaryDirectory() as envs:
            bindir = os.path.join(envs, checker.RUFF_VERSION, "bin")
            os.makedirs(bindir)
            fake = os.path.join(bindir, "ruff")
            with open(fake, "w") as handle:
                handle.write("#!/bin/sh\n[ \"$1\" = --version ] && { echo 'ruff %s'; exit 0; }\ncat >/dev/null\nexit 0\n"
                             % checker.RUFF_VERSION)
            os.chmod(fake, 0o755)
            self.repo.commit_files({"a.py": BAD})
            result, out = self.check(ruff_envs=envs)
        self.assertVerdict(result, "NOT CHECKED", "not readable")

    def test_missing_previous_head_hint_names_the_exact_ref(self):
        self.repo.commit_files({"a.py": GOOD})
        missing = "1" * 40
        entry = self.repo.push("refs/heads/feat", missing, self.repo.git("rev-parse", "HEAD"))
        result, _ = self.repo.run_checker(refs=[entry], default_head=self.repo.p0)
        self.assertIn("git fetch origin refs/heads/feat", result["reason"])

    def test_deleting_a_ref_whose_previous_head_the_clone_lacks_is_not_checked(self):
        # SPEC "Selection": a previous head that the clone lacks is NOT CHECKED for every ref, a deleted one included.
        entry = self.repo.push("refs/heads/feat", "1" * 40, "0" * 40)
        result, _ = self.repo.run_checker(refs=[entry], default_head=self.repo.p0)
        self.assertEqual("NOT CHECKED", result["verdict"])
        self.assertIn("git fetch origin refs/heads/feat", result["reason"])

    def test_deleting_a_ref_whose_previous_head_the_clone_holds_passes(self):
        # R-07: a deletion adds no commit.
        entry = self.repo.push("refs/heads/feat", self.repo.p0, "0" * 40)
        result, _ = self.repo.run_checker(refs=[entry], default_head=self.repo.p0)
        self.assertEqual("PASS", result["verdict"])

    def test_the_fetch_advice_quotes_a_ref_with_a_quote_character(self):
        import shlex
        self.repo.commit_files({"a.py": GOOD})
        ref = "refs/heads/owner's-fix"
        entry = self.repo.push(ref, "1" * 40, self.repo.git("rev-parse", "HEAD"))
        result, _ = self.repo.run_checker(refs=[entry], default_head=self.repo.p0)
        self.assertIn("git fetch origin " + shlex.quote(ref), result["reason"])

    def test_deleting_a_tag_that_points_to_a_blob_passes_when_the_object_is_held(self):
        self.repo.commit_files({"a.py": GOOD})
        blob = self.repo.git("rev-parse", "HEAD:a.py")
        entry = self.repo.push("refs/tags/t", blob, "0" * 40)
        result, _ = self.repo.run_checker(refs=[entry], default_head=self.repo.p0)
        self.assertEqual("PASS", result["verdict"])

    def test_non_utf8_content_is_not_checked(self):
        self.repo.commit_files({"a.py": b"x = '\xe9'\n"})
        result, _ = self.check()
        self.assertVerdict(result, "NOT CHECKED", "a.py")

    def test_shallow_clone_is_not_checked(self):
        self.repo.commit_files({"a.py": GOOD})
        original = checker._shallow
        checker._shallow = lambda *a: True
        try:
            result, _ = self.check()
        finally:
            checker._shallow = original
        self.assertVerdict(result, "NOT CHECKED", "shallow")

    def test_any_exception_in_the_checker_is_not_checked(self):
        self.repo.commit_files({"a.py": GOOD})
        original = checker.check_commits
        checker.check_commits = lambda *a, **k: 1 / 0
        try:
            result, _ = self.check()
        finally:
            checker.check_commits = original
        self.assertVerdict(result, "NOT CHECKED", "ZeroDivisionError")

    def test_installed_launcher_that_differs_from_c_is_not_checked(self):
        self.repo.commit_files({"a.py": GOOD})
        after = self.repo.git("rev-parse", "HEAD")
        installed = {"launcher": "0" * 64, "reader": hashlib.sha256(READER_FILE.read_bytes()).hexdigest()}
        result, _ = self.repo.run_checker(refs=[self.repo.push("refs/heads/feat", ZERO, after)],
                                          default_head=self.repo.p0, installed=installed)
        self.assertVerdict(result, "NOT CHECKED", "launcher")

    def test_root_commit_checks_every_file(self):
        files = checker.files_of_commit(checker_store(self.repo), reader, self.repo.p0)
        self.assertIn(b"scripts/codecheck.py", [path for path, _ in files])


def checker_store(repo):
    return reader.ObjectStore(repo.root)


class PullRequestTests(CodecheckTestCase):
    def setUp(self):
        self.repo = Repo()
        self.addCleanup(self.repo.cleanup)

    def pr(self, base, head, **kw):
        return self.repo.run_checker(kind="pr", base=base, head=head, **kw)

    def head(self):
        return self.repo.git("rev-parse", "HEAD")

    def test_breakage_between_base_and_head_blocks_and_names_commit(self):
        self.repo.git("checkout", "-q", "-b", "feat")
        sha = self.repo.commit_files({"a.py": BAD})
        result, out = self.pr(self.repo.p0, self.head())
        self.assertVerdict(result, "BLOCKED")
        self.assertIn(sha[:12], out)

    def test_breakage_the_base_already_holds_is_not_selected(self):
        self.repo.git("checkout", "-q", "-b", "feat")
        self.repo.commit_files({"a.py": BAD})
        base = self.head()
        self.repo.commit_files({"b.py": GOOD})
        result, _ = self.pr(base, self.head())
        self.assertVerdict(result, "PASS")
        self.assertEqual(1, result["files"])

    def test_breakage_gained_on_default_after_the_fork_is_not_selected(self):
        self.repo.git("checkout", "-q", "-b", "feat")
        self.repo.commit_files({"f.py": GOOD})
        feat = self.head()
        self.repo.git("checkout", "-q", "main")
        self.repo.commit_files({"m.py": BAD})
        main = self.head()
        result, _ = self.pr(main, feat)
        self.assertVerdict(result, "PASS")

    def test_merge_commit_second_parent_breakage_is_found(self):
        self.repo.git("checkout", "-q", "-b", "side")
        self.repo.commit_files({"s.py": BAD})
        self.repo.git("checkout", "-q", "main")
        self.repo.commit_files({"m.py": GOOD})
        self.repo.git("merge", "-q", "--no-ff", "-m", "merge", "side")
        result, out = self.pr(self.repo.p0, self.head())
        self.assertVerdict(result, "BLOCKED")
        self.assertIn("s.py", out)

    def test_empty_range_passes_through_the_checker(self):
        result, _ = self.pr(self.repo.p0, self.repo.p0)
        self.assertVerdict(result, "PASS")
        self.assertEqual(0, result["files"])

    def test_shallow_clone_is_not_checked_for_a_pull_request(self):
        original = checker._shallow
        checker._shallow = lambda *a: True
        try:
            result, _ = self.pr(self.repo.p0, self.repo.p0)
        finally:
            checker._shallow = original
        self.assertVerdict(result, "NOT CHECKED", "shallow")

    def test_missing_base_or_head_is_not_checked_and_named(self):
        missing = "2" * 40
        result, _ = self.pr(missing, self.repo.p0)
        self.assertVerdict(result, "NOT CHECKED", missing)
        result, _ = self.pr(self.repo.p0, missing)
        self.assertVerdict(result, "NOT CHECKED", missing)


class LauncherTests(CodecheckTestCase):
    def setUp(self):
        self.repo = Repo()
        self.addCleanup(self.repo.cleanup)
        self.repo.git("checkout", "-q", "-b", "feat")

    def test_a_checker_answer_that_is_not_a_known_verdict_is_not_checked(self):
        class Fake:
            def __init__(self, result):
                self.result = result

            def run(self, reader, request, out):
                return self.result
        good = {"verdict": "PASS", "files": 0, "findings": 0, "seconds": 0.0}
        answers = ({"verdict": "ERROR", "files": 0, "findings": 0}, {"verdict": None, "files": 0, "findings": 0},
                   {"files": 0, "findings": 0}, {"verdict": "PASS"}, "PASS", None,
                   {"verdict": "pass", "files": 0, "findings": 0})
        original = launcher.load_checker
        try:
            for answer in answers:
                launcher.load_checker = lambda reader, store, commit, a=answer: Fake(a)
                result = launcher.run_checker(self.repo.root, self.repo.p0, {"kind": "pr"}, io.StringIO())
                self.assertEqual("NOT CHECKED", result["verdict"], answer)
                self.assertEqual(2, launcher.report(result, io.StringIO()), answer)
            launcher.load_checker = lambda reader, store, commit: Fake(good)
            result = launcher.run_checker(self.repo.root, self.repo.p0, {"kind": "pr"}, io.StringIO())
            self.assertEqual("PASS", result["verdict"])
        finally:
            launcher.load_checker = original

    def test_ci_pull_request_exit_codes(self):
        self.repo.commit_files({"a.py": GOOD})
        code, out = self.repo.ci("--base", self.repo.p0, "--head", self.repo.git("rev-parse", "HEAD"))
        self.assertEqual((0, True), (code, "CODE CHECK PASS" in out), out)
        self.repo.commit_files({"b.py": BAD})
        code, out = self.repo.ci("--base", self.repo.p0, "--head", self.repo.git("rev-parse", "HEAD"))
        self.assertEqual((1, True), (code, "CODE CHECK BLOCKED" in out), out)
        self.assertIn("b.py:1 F821", out)

    def test_ci_push_non_default_ref_excludes_the_default_head(self):
        self.repo.commit_files({"a.py": BAD})
        code, out = self.repo.ci("--ref", "refs/heads/feat", "--before", ZERO,
                                 "--after", self.repo.git("rev-parse", "HEAD"), "--default-branch", "main")
        self.assertEqual(1, code, out)

    def test_ci_without_ruff_is_not_checked(self):
        self.repo.commit_files({"a.py": GOOD})
        code, out = self.repo.ci("--base", self.repo.p0, "--head", self.repo.git("rev-parse", "HEAD"),
                                 envs=False)
        self.assertEqual(2, code, out)
        self.assertIn("NOT CHECKED", out)

    def test_ci_with_a_checker_commit_that_holds_no_checker_is_not_checked(self):
        import subprocess
        empty_tree = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
        empty = self.repo.git("commit-tree", empty_tree, "-m", "empty")
        proc = subprocess.run([sys.executable, "-B", os.path.join(self.repo.runner, "codecheck_launch.py"),
                               "ci", "--repo", self.repo.root, "--checker", empty,
                               "--base", self.repo.p0, "--head", self.repo.p0, "--ruff-envs", ruff_envs()],
                              capture_output=True, text=True)
        self.assertEqual(2, proc.returncode, proc.stdout)

    def test_a_reader_copy_that_differs_from_the_constant_stops_the_check(self):
        with open(os.path.join(self.repo.runner, "objects.py"), "ab") as handle:
            handle.write(b"\n# tampered\n")
        code, out = self.repo.ci("--base", self.repo.p0, "--head", self.repo.p0)
        self.assertEqual(2, code, out)
        self.assertIn("reader", out)

    def test_a_launcher_that_differs_from_the_blob_at_c_is_not_checked(self):
        with open(os.path.join(self.repo.runner, "codecheck_launch.py"), "ab") as handle:
            handle.write(b"\n# changed after install\n")
        code, out = self.repo.ci("--base", self.repo.p0, "--head", self.repo.p0)
        self.assertEqual(2, code, out)
        self.assertIn("launcher", out)

    def test_ci_usage_errors_exit_64(self):
        code, _ = self.repo.ci()
        self.assertEqual(64, code)


class TreeCommandTests(CodecheckTestCase):
    def test_tree_exits_zero_on_this_repository(self):
        import subprocess
        env = dict(os.environ, CODECHECK_RUFF_ENVS=ruff_envs(), PYTHONDONTWRITEBYTECODE="1")
        proc = subprocess.run([sys.executable, "-B", str(REPO_ROOT / "scripts" / "codecheck.py"), "tree"],
                              capture_output=True, text=True, cwd=str(REPO_ROOT), env=env)
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn("PASS", proc.stdout)

    def test_selftest_command_exits_zero(self):
        import subprocess
        env = dict(os.environ, CODECHECK_RUFF_ENVS=ruff_envs(), PYTHONDONTWRITEBYTECODE="1")
        proc = subprocess.run([sys.executable, "-B", str(REPO_ROOT / "scripts" / "codecheck.py"), "selftest"],
                              capture_output=True, text=True, cwd=str(REPO_ROOT), env=env)
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
