"""Tests of the pinned checker source and of the `changed` command (Sprint 2).

Disposable repositories only. The pinned-checker tests use a consumer that tracks no script: the scripts sit
in its work tree, and the checker comes from a separate ToolTempest repository named by CODECHECK_SOURCE.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(__file__))
from helpers import BAD, GOOD, MacRepo, checker  # noqa: E402

RUN = os.path.join(".git", "codecheck", "run")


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
        self.assertEqual(3, self.changed(*key)[0])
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


if __name__ == "__main__":
    unittest.main()
