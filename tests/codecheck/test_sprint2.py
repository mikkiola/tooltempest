"""Tests of the pinned checker source and of the `changed` command (Sprint 2).

Disposable repositories only. The pinned-checker tests use a consumer that tracks no script: the scripts sit
in its work tree, and the checker comes from a separate ToolTempest repository named by CODECHECK_SOURCE.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))
from acc_rows_c import r12  # noqa: E402
from helpers import BAD, GOOD, REPO_ROOT, MacRepo, checker, clean_env  # noqa: E402

RUN = os.path.join(".git", "codecheck", "run")
SKILL = REPO_ROOT / "skills" / "verify" / "SKILL.md"


class SourceRepo:
    """A ToolTempest-like repository that holds the checker; it is not a consumer."""

    def __init__(self, env):
        self.path = os.path.realpath(tempfile.mkdtemp(prefix="codecheck-source-"))
        self.env = env
        subprocess.run(["git", "init", "-q", "-b", "main", self.path], check=True, env=env)
        subprocess.run(["git", "-C", self.path, "config", "commit.gpgsign", "false"], check=True, env=env)
        for rel, data in MacRepo.published_files().items():
            target = os.path.join(self.path, rel)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as handle:
                handle.write(data if isinstance(data, bytes) else data.encode())
        subprocess.run(["git", "-C", self.path, "add", "-A"], check=True, env=env)
        subprocess.run(["git", "-C", self.path, "commit", "-q", "-m", "tt"], check=True, env=env)
        self.commit = subprocess.run(["git", "-C", self.path, "rev-parse", "HEAD"], check=True, env=env,
                                     capture_output=True).stdout.decode().strip()

    def cleanup(self):
        import shutil
        shutil.rmtree(self.path, ignore_errors=True)


class PinnedCheckerTests(unittest.TestCase):
    def setUp(self):
        # the consumer tracks a lock and a README only; its scripts are untracked work-tree files
        self.mac = MacRepo({"README": "x\n"})
        self.addCleanup(self.mac.cleanup)
        self.source = SourceRepo(self.mac.env)
        self.addCleanup(self.source.cleanup)
        with open(os.path.join(self.mac.common, "info", "exclude"), "a") as handle:
            handle.write("scripts/\n")                        # the materialized scripts are not tracked
        self.mac.write_files(MacRepo.published_files())
        self.env = {"CODECHECK_SOURCE": self.source.path}

    def lock(self, commit):
        self.mac.commit({".tooltempest.lock": json.dumps({"repository": "x", "commit": commit})}, "lock")
        self.mac.git("-c", "core.hooksPath=/dev/null", "push", "-q", "origin", "main")   # disposable repository
        self.mac.git("remote", "set-head", "origin", "main")

    def install(self):
        proc = self.mac.run([sys.executable, "-B", "scripts/codecheck_launch.py", "install"], check=False,
                            extra_env=self.env)
        return proc.returncode, (proc.stdout + proc.stderr).decode("utf-8", "replace")

    def push_branch(self, name, files):
        self.mac.git("checkout", "-q", "-b", name)
        self.mac.commit(files, name)
        proc = self.mac.run(["git", "push", "origin", name], check=False, extra_env=self.env)
        self.mac.git("checkout", "-q", "main")
        return proc.returncode, (proc.stdout + proc.stderr).decode("utf-8", "replace")

    def test_install_and_hook_use_the_pinned_commit_without_tracked_scripts(self):
        self.lock(self.source.commit)
        self.assertEqual("", self.mac.git("ls-files", "scripts"))
        code, out = self.install()
        self.assertEqual(0, code, out)
        code, out = self.push_branch("good", {"a.py": GOOD})
        self.assertEqual(0, code, out)
        self.assertIn("checker commit " + self.source.commit, out)
        code, out = self.push_branch("bad", {"b.py": BAD})
        self.assertNotEqual(0, code, out)
        self.assertIn("BLOCKED", out)
        self.assertIsNone(self.mac.remote_ref("refs/heads/bad"))

    def test_a_pinned_commit_that_the_source_lacks_is_not_checked(self):
        self.lock("1" * 40)
        code, out = self.install()
        self.assertNotEqual(0, code, out)
        self.lock(self.source.commit)
        self.assertEqual(0, self.install()[0])
        self.lock("1" * 40)
        code, out = self.push_branch("y", {"a.py": GOOD})
        self.assertNotEqual(0, code, out)
        self.assertIn("does not hold the pinned commit", out)
        self.assertIsNone(self.mac.remote_ref("refs/heads/y"))

    def test_a_lock_without_a_full_commit_is_not_checked(self):
        self.lock(self.source.commit)
        self.assertEqual(0, self.install()[0])
        self.lock("main")
        code, out = self.push_branch("z", {"a.py": GOOD})
        self.assertNotEqual(0, code, out)
        self.assertIn("holds no full commit id", out)


class ChangedTests(unittest.TestCase):
    def setUp(self):
        self.mac = MacRepo()
        self.addCleanup(self.mac.cleanup)

    def installed(self):
        code, out = self.mac.install()
        self.assertEqual(0, code, out)

    def changed(self, *extra):
        proc = self.mac.run([sys.executable, "-B", RUN, "changed", *extra], check=False)
        return proc.returncode, (proc.stdout + proc.stderr).decode("utf-8", "replace")

    def base_with(self, files):
        self.mac.commit(files, "base")
        self.mac.git("push", "-q", "origin", "main")
        self.installed()

    def test_clean_work_exits_0(self):
        self.installed()
        self.mac.write_files({"a.py": GOOD})
        code, out = self.changed()
        self.assertEqual(0, code, out)

    def test_new_breakage_in_an_untracked_file_exits_1(self):
        self.installed()
        self.mac.write_files({"a.py": BAD})
        code, out = self.changed()
        self.assertEqual(1, code, out)
        self.assertIn("a.py:1 F821", out)

    def test_an_old_finding_in_a_changed_file_asks_the_owner(self):
        self.base_with({"a.py": BAD + GOOD})
        self.mac.write_files({"a.py": BAD + GOOD + "\nz = 1\n"})
        code, out = self.changed()
        self.assertEqual(3, code, out)
        self.assertIn("ASK THE OWNER a.py:1", out)

    def test_a_copy_of_an_old_broken_line_is_new(self):
        self.base_with({"a.py": BAD + GOOD})
        self.mac.write_files({"a.py": BAD + BAD + GOOD})
        code, out = self.changed()
        self.assertEqual(1, code, out)
        self.assertEqual(1, out.count("BLOCKED work-tree a.py:"), out)   # the copy, wherever the diff puts it

    def test_breakage_that_a_task_commit_holds_and_the_work_tree_lost_asks_the_owner(self):
        self.installed()
        self.mac.commit({"a.py": BAD}, "task")
        self.mac.write_files({"a.py": GOOD})
        code, out = self.changed()
        self.assertEqual(3, code, out)
        self.assertIn("a task commit holds this finding", out)

    def test_one_of_two_same_rule_findings_lost_still_asks_the_owner(self):
        self.installed()
        self.mac.commit({"a.py": BAD + "\n" + BAD}, "task")
        self.mac.write_files({"a.py": BAD + "\n"})      # one F821 is gone, one of the same rule remains
        code, out = self.changed()
        self.assertEqual(1, code, out)                      # the remaining one is new breakage (exit 1)
        self.assertIn("a task commit holds this finding", out)

    def test_the_check_off_prints_it_and_exits_0(self):
        self.installed()
        self.mac.git("config", "codecheck.enabled", "false")
        self.mac.write_files({"a.py": BAD})
        code, out = self.changed()
        self.assertEqual(0, code)
        self.assertEqual("CODE CHECK IS OFF", out.splitlines()[0])

    def test_a_missing_or_changed_hook_gives_not_checked(self):
        self.installed()
        self.mac.write_files({"a.py": GOOD})
        hook = os.path.join(self.mac.common, "hooks", "pre-push")
        with open(hook, "a") as handle:
            handle.write("# edited\n")
        code, out = self.changed()
        self.assertEqual(2, code, out)
        self.assertIn("differs from the managed hook", out)
        os.remove(hook)
        code, out = self.changed()
        self.assertEqual(2, code, out)
        self.assertIn("hook is missing", out)

    def test_core_hooks_path_gives_not_checked(self):
        self.installed()
        self.mac.git("config", "core.hooksPath", ".githooks")
        code, out = self.changed()
        self.assertEqual(2, code, out)
        self.assertIn("core.hooksPath", out)

    def test_a_hook_that_git_ignores_gives_not_checked(self):
        self.installed()
        self.mac.write_files({"a.py": GOOD})
        hook = os.path.join(self.mac.common, "hooks", "pre-push")
        os.chmod(hook, 0o644)                                 # Git ignores a hook that is not executable
        code, out = self.changed()
        self.assertEqual(2, code, out)
        self.assertIn("not executable", out)
        self.installed()                                      # the install step restores the mode
        code, out = self.changed()
        self.assertEqual(0, code, out)

    def test_a_replaced_name_in_a_task_commit_asks_the_owner(self):
        self.installed()
        self.mac.commit({"a.py": "print(first)\n"}, "task")
        self.mac.write_files({"a.py": "print(second)\n"})
        code, out = self.changed()
        self.assertEqual(1, code, out)
        self.assertIn("BLOCKED work-tree a.py:1 F821", out)
        self.assertIn("first", out.split("ASK THE OWNER", 1)[-1], out)

    def test_a_finding_that_two_commits_hold_on_different_lines_is_one(self):
        self.installed()
        self.mac.commit({"a.py": "print(nope)\n"}, "one")
        self.mac.commit({"a.py": "x = 1\nprint(nope)\n"}, "two")
        code, out = self.changed()
        self.assertEqual(1, code, out)
        self.assertNotIn("a task commit holds", out)          # the work tree holds the finding of both commits

    def test_a_rule_that_names_a_line_is_the_same_finding_after_a_move(self):
        self.installed()
        source = "x = 1\ndef f():\n    print(x)\n    global x\n"          # PLE0118 names its line
        self.mac.commit({"a.py": source}, "task")
        self.mac.write_files({"a.py": "y = 2\n" + source})
        code, out = self.changed()
        self.assertEqual(1, code, out)
        self.assertNotIn("a task commit holds", out)

    def test_a_new_undefined_name_on_an_old_broken_line_is_new(self):
        self.base_with({"a.py": "b = 1\nprint(a, b)\n"})
        self.mac.write_files({"a.py": "c = 1\nprint(a, b)\n"})
        code, out = self.changed()
        self.assertEqual(1, code, out)
        self.assertIn("BLOCKED work-tree a.py:2 F821 Undefined name `b`", out)
        self.assertIn("ASK THE OWNER a.py:2 F821 Undefined name `a`", out)

    def test_an_old_finding_after_a_lone_carriage_return_is_old(self):
        base = "a = 1\rb = 2\rprint(nope)\n"                  # Ruff counts three lines here
        self.base_with({"a.py": base})
        self.mac.write_files({"a.py": base + "c = 3\n"})
        code, out = self.changed()
        self.assertEqual(3, code, out)

    def test_an_old_finding_in_a_renamed_file_is_old(self):
        self.base_with({"a.py": BAD + GOOD + "x = 1\ny = 2\nz = 3\n"})
        self.mac.git("mv", "a.py", "b.py")
        with open(os.path.join(self.mac.work, "b.py"), "a") as handle:
            handle.write("w = 4\n")
        code, out = self.changed()
        self.assertEqual(3, code, out)
        self.assertIn("ASK THE OWNER b.py:1", out)

    def publish_around_the_hook(self, files):
        self.mac.commit(files, "published")
        self.mac.git("-c", "core.hooksPath=/dev/null", "push", "-q", "origin", "HEAD:main")   # disposable

    def test_a_commit_finding_that_the_work_tree_still_holds_is_not_called_lost(self):
        self.installed()
        self.mac.git("checkout", "-q", "-b", "task")
        self.mac.commit({"t.py": GOOD}, "task")
        self.mac.git("checkout", "-q", "main")
        self.publish_around_the_hook({"m.py": BAD})          # the default branch holds breakage
        self.mac.git("checkout", "-q", "task")
        self.mac.git("merge", "-q", "--no-ff", "-m", "merge main", "origin/main")
        code, out = self.changed()
        self.assertEqual(3, code, out)                        # the push check blocks the merge commit
        self.assertIn("ASK THE OWNER m.py F821", out)
        self.assertIn("the work tree holds it too", out)
        self.assertNotIn("the work tree does not", out)

    def test_a_task_commit_finding_in_a_file_restored_to_the_base_is_held_not_lost(self):
        self.base_with({"a.py": BAD})
        self.mac.commit({"a.py": BAD + "x = 1\n"}, "task")
        self.mac.write_files({"a.py": BAD})
        code, out = self.changed()
        self.assertEqual(3, code, out)
        self.assertIn("the work tree holds it too", out)

    def test_breakage_in_a_commit_that_another_remote_branch_holds_is_reported(self):
        self.installed()
        self.mac.git("checkout", "-q", "-b", "other")
        self.mac.commit({"a.py": BAD}, "other")
        self.mac.git("-c", "core.hooksPath=/dev/null", "push", "-q", "origin", "other")        # disposable
        self.mac.git("checkout", "-q", "-b", "task")
        self.mac.write_files({"a.py": GOOD})
        code, out = self.changed()
        self.assertEqual(3, code, out)
        self.assertIn("a task commit holds this finding", out)

    def assert_stops_for_an_uncontrolled_count(self, key):
        """The count cannot be kept, so the run asks the Owner at once and says why."""
        code, out = self.changed("--session", key)
        self.assertEqual(3, code, out)
        self.assertIn("ASK THE OWNER: the attempt count cannot be kept", out)
        self.assertIn("stop the automatic fixing", out)
        self.assertIn("BLOCKED work-tree a.py", out)

    def key_path(self, key):
        os.makedirs(self.attempts_dir(), exist_ok=True)
        return checker._attempt_path(self.attempts_dir(), key)

    def test_an_unwritable_attempt_store_asks_the_owner_at_the_first_attempt(self):
        self.installed()
        self.mac.write_files({"a.py": BAD})
        with open(self.attempts_dir(), "w") as handle:        # a file where the directory must be
            handle.write("x")
        self.assert_stops_for_an_uncontrolled_count("k3")

    def test_a_damaged_stored_count_asks_the_owner(self):
        self.installed()
        self.mac.write_files({"a.py": BAD})
        digest = "0" * 64
        for damaged in ("not json", "[]", '{"hash": "h"}', '{"hash": "%s", "count": "3"}' % digest,
                        '{"hash": "%s", "count": -1}' % digest, '{"hash": "%s", "count": 0}' % digest,
                        '{"hash": null, "count": 1}', '{"hash": [], "count": 1}', '{"hash": "h", "count": 1}'):
            with open(self.key_path("k4"), "w") as handle:
                handle.write(damaged)
            self.assert_stops_for_an_uncontrolled_count("k4")

    def test_an_unreadable_stored_count_asks_the_owner(self):
        self.installed()
        self.mac.write_files({"a.py": BAD})
        os.mkdir(self.key_path("k5"))                          # a directory where the count must be
        self.assert_stops_for_an_uncontrolled_count("k5")

    def test_a_count_that_is_read_but_not_stored_is_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual((1, None), checker._count_attempt(directory, "k6", "a" * 64))
            with mock.patch.object(checker.os, "replace", side_effect=OSError("disk full")):
                self.assertEqual((1, None), checker._count_attempt(directory, "k6", "a" * 64))  # nothing to store
                count, error = checker._count_attempt(directory, "k6", "b" * 64)
            self.assertEqual(2, count)
            self.assertIn("disk full", str(error))

    def assert_renamed_once(self, commit_the_rename):
        self.installed()
        self.mac.commit({"a.py": BAD + GOOD}, "task")
        self.mac.git("mv", "a.py", "b.py")
        if commit_the_rename:
            self.mac.git("commit", "-q", "-m", "rename")
        code, out = self.changed()
        self.assertEqual(1, code, out)
        self.assertIn("BLOCKED work-tree b.py:1 F821", out)
        self.assertNotIn("a task commit holds", out)

    def test_a_renamed_file_reports_a_held_finding_once(self):
        self.assert_renamed_once(False)

    def test_a_file_renamed_in_a_task_commit_reports_a_held_finding_once(self):
        self.assert_renamed_once(True)

    def attempts_dir(self):
        return os.path.join(self.mac.common, "codecheck", "attempts")

    def snapshot(self):
        seen = {}
        for base, _dirs, files in os.walk(self.attempts_dir()):
            for name in files:
                with open(os.path.join(base, name), "rb") as handle:
                    seen[name] = handle.read()
        return seen

    def test_attempts(self):
        self.installed()
        key = ["--session", "k1"]
        self.mac.write_files({"a.py": "print(b1)\n"})
        for _ in range(3):                                   # a repeated automatic Stop adds nothing
            code, out = self.changed(*key)
            self.assertEqual(1, code, out)
        self.assertIn("attempt 1 of 4", out)
        self.mac.write_files({"a.py": "print(b2)\n"})
        self.assertIn("attempt 2 of 4", self.changed(*key)[1])
        self.assertIn("attempt 2 of 4", self.changed(*key)[1])   # the same bytes again adds nothing
        self.mac.write_files({"a.py": "print(b3)\n"})
        code, out = self.changed(*key)
        self.assertEqual((1, True), (code, "attempt 3 of 4" in out), out)
        self.mac.write_files({"a.py": "print(b4)\n"})
        code, out = self.changed(*key)                        # the fourth counted run asks the Owner
        self.assertEqual(3, code, out)
        self.mac.write_files({"a.py": "print(b2)\n"})            # a return to older bytes is a new attempt
        code, out = self.changed(*key)
        self.assertEqual((3, True), (code, "attempt 5 of 4" in out), out)
        self.mac.write_files({"a.py": GOOD})
        self.assertEqual(0, self.changed(*key)[0])               # a clean run resets the count
        self.mac.write_files({"a.py": "print(b1)\n"})
        self.assertIn("attempt 1 of 4", self.changed(*key)[1])

    def test_a_run_without_session_leaves_the_attempts_untouched(self):
        self.installed()
        self.mac.write_files({"a.py": "print(b1)\n"})
        self.changed("--session", "k2")
        before = self.snapshot()
        self.assertEqual(1, self.changed()[0])
        self.mac.write_files({"a.py": GOOD})
        self.assertEqual(0, self.changed()[0])
        self.assertEqual(before, self.snapshot())


class CaseRowTests(unittest.TestCase):
    """The acceptance row of R-12 passes only on two filled cases, the false block on a BLOCKED run."""

    HEAD = "| Case | Date | Kind | Cause | Owner decision | Reason |\n|---|---|---|---|---|---|\n"
    MISSED = "| wrong argument count | 2026-12-25 | missed breakage | no rule | keep | example |\n"
    FALSE = "| %s name made by globals() | 2026-12-25 | false block | F821 | keep | example |\n"

    def run_row(self, rows):
        with tempfile.TemporaryDirectory(prefix="codecheck-cases-") as copy:
            subprocess.run(["git", "init", "-q", copy], check=True, env=clean_env())
            os.makedirs(os.path.join(copy, "docs"))
            os.makedirs(os.path.join(copy, ".git", "codecheck"))
            with open(os.path.join(copy, ".git", "codecheck", "runs.jsonl"), "w") as handle:
                handle.write('{"run": "R-ok", "verdict": "PASS"}\n{"run": "R-blocked", "verdict": "BLOCKED"}\n')
            with open(os.path.join(copy, "docs", "code-check-cases.md"), "w") as handle:
                handle.write(self.HEAD + rows)
            with contextlib.redirect_stdout(io.StringIO()):
                return r12(copy)

    def test_both_cases_pass(self):
        self.assertTrue(self.run_row(self.MISSED + self.FALSE % "R-blocked"))

    def test_one_kind_alone_fails(self):
        self.assertFalse(self.run_row(self.MISSED))
        self.assertFalse(self.run_row(self.FALSE % "R-blocked"))

    def test_a_false_block_on_a_run_that_was_not_blocked_fails(self):
        self.assertFalse(self.run_row(self.MISSED + self.FALSE % "R-ok"))

    def test_an_empty_cell_fails(self):
        self.assertFalse(self.run_row(self.MISSED.replace("| keep |", "|  |") + self.FALSE % "R-blocked"))


class SkillConfigTests(unittest.TestCase):
    """The command of the verify skill that finds a Ruff configuration of the project's own (R-10)."""

    def found(self, files, sub="."):
        lines = [ln for ln in SKILL.read_text(encoding="utf-8").split("\n") if ln.startswith("git ls-files")]
        self.assertEqual(2, len(lines))
        repo = MacRepo(dict(MacRepo.published_files(), **files))
        self.addCleanup(repo.cleanup)
        proc = repo.run(["bash", "-c", "\n".join(lines)], check=False, cwd=os.path.join(repo.work, sub))
        return proc.stdout.decode("utf-8", "replace").strip()

    def test_only_the_three_configuration_names_count(self):
        section = "[tool.ruff]\n"
        self.assertEqual("", self.found({"sample-pyproject.toml": section, "my-ruff.toml": "", "x.py": GOOD}))
        self.assertNotEqual("", self.found({"pyproject.toml": section}))
        self.assertNotEqual("", self.found({"pkg/pyproject.toml": section}))
        self.assertNotEqual("", self.found({".ruff.toml": ""}))

    def test_a_configuration_under_a_non_ascii_directory_counts(self):
        self.assertNotEqual("", self.found({"каталог/ruff.toml": ""}))

    def test_a_run_from_a_subdirectory_sees_the_whole_repository(self):
        self.assertNotEqual("", self.found({"ruff.toml": "", "sub/x.py": GOOD}, sub="sub"))
        self.assertNotEqual("", self.found({"pyproject.toml": "[tool.ruff]\n", "sub/x.py": GOOD}, sub="sub"))


if __name__ == "__main__":
    unittest.main()
