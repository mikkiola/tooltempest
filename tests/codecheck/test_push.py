"""Tests of scripts/codecheck_push.py, the code check of a consumer (track `code-check-consumers`).

A disposable consumer: the installed scripts are in its work tree and are not tracked, a minimal pre-push hook
calls the script, and pushes go to a disposable bare repository. Test names carry the requirement ID.
"""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
from helpers import BAD, GOOD, READER_FILE, SCRIPTS_DIR, MacRepo, checker, ruff_envs  # noqa: E402

PUSH = os.path.join("scripts", "codecheck_push.py")
HOOK = "#!/bin/sh\nexec python3 -B scripts/codecheck_push.py pre-push\n"
ZERO = "0" * 40


class PushRowTests(unittest.TestCase):
    def consumer(self, ruff=True):
        mac = MacRepo(files={"README": "x\n", ".gitignore": "/scripts/\n/hooks/\n"})
        self.addCleanup(mac.cleanup)
        files = {"scripts/" + n: (SCRIPTS_DIR / n).read_bytes()
                 for n in ("codecheck.py", "codecheck_launch.py", "codecheck_push.py")}
        files["scripts/tooling_core/objects.py"] = READER_FILE.read_bytes()
        files["hooks/pre-push"] = HOOK
        mac.write_files(files)
        os.chmod(os.path.join(mac.work, "hooks", "pre-push"), 0o755)
        mac.git("config", "core.hooksPath", "hooks")
        if ruff:
            os.makedirs(os.path.join(mac.common, "codecheck"))
            os.symlink(os.path.abspath(ruff_envs()), os.path.join(mac.common, "codecheck", "ruff"))
        return mac

    def script(self, mac, command, data=b"", env=None):
        proc = mac.run([sys.executable, "-B", PUSH, command], check=False, input_bytes=data, extra_env=env)
        return proc.returncode, proc.stdout.decode("utf-8", "replace")

    def line(self, oid, ref="refs/heads/main"):
        return ("%s %s %s %s\n" % (ref, oid, ref, ZERO)).encode()

    def test_K_2_clean_tip_goes_out_and_broken_tip_does_not(self):
        mac = self.consumer()
        mac.commit({"a.py": GOOD})
        code, out = mac.push("origin", "main")
        self.assertEqual(0, code, out)
        self.assertIn("CODE CHECK PASS: 1 commit(s), 1 file(s), 0 finding(s)", out)
        before = mac.remote_ref("refs/heads/main")
        mac.commit({"a.py": BAD})
        mac.write_files({"a.py": GOOD})                       # fixed on disk only
        code, out = mac.push("origin", "main")
        self.assertNotEqual(0, code, out)
        self.assertIn("a.py:1 F821", out)
        self.assertEqual(before, mac.remote_ref("refs/heads/main"))

    def test_K_2_breakage_on_disk_only_is_not_pushed_and_does_not_stop(self):
        mac = self.consumer()
        mac.commit({"a.py": GOOD})
        mac.write_files({"a.py": BAD})
        code, out = mac.push("origin", "main")
        self.assertEqual(0, code, out)

    def test_K_2_a_branch_that_is_not_checked_out_is_checked(self):
        mac = self.consumer()
        mac.git("checkout", "-q", "-b", "other")
        mac.commit({"a.py": BAD})
        mac.git("checkout", "-q", "main")
        code, out = mac.push("origin", "other")
        self.assertNotEqual(0, code, out)
        self.assertIsNone(mac.remote_ref("refs/heads/other"))
        code, out = mac.push("origin", "main:refs/heads/fine", "other:refs/heads/broken")
        self.assertNotEqual(0, code, out)                     # one broken ref of two stops the push
        self.assertIsNone(mac.remote_ref("refs/heads/fine"))

    def test_K_2_an_annotated_tag_is_followed_to_its_commit(self):
        mac = self.consumer()
        mac.commit({"a.py": BAD})
        mac.git("tag", "-a", "-m", "t", "v1")
        code, out = mac.push("origin", "v1")
        self.assertNotEqual(0, code, out)
        self.assertIsNone(mac.remote_ref("refs/tags/v1"))

    def test_K_2_only_the_tip_is_judged_and_a_deletion_passes(self):
        mac = self.consumer()
        mac.commit({"a.py": BAD})
        mac.commit({"a.py": GOOD})                            # the limit of OD-5: the tip is judged
        code, out = mac.push("origin", "main:refs/heads/topic")
        self.assertEqual(0, code, out)
        code, out = mac.push("origin", ":refs/heads/topic")
        self.assertEqual(0, code, out)
        self.assertIn("0 commit(s)", out)

    def test_K_2_input_that_cannot_be_judged_stops(self):
        mac = self.consumer()
        oid = mac.commit({"a.py": GOOD})
        blob = mac.git("rev-parse", "HEAD:a.py")
        for data in (b"", b"\n", b"refs/heads/main zz\n", self.line("1" * 40), self.line(blob),
                     self.line(oid) + b"junk\n"):
            code, out = self.script(mac, "pre-push", data)
            self.assertEqual(2, code, (data, out))
            self.assertIn("CODE CHECK NOT CHECKED", out)

    def test_K_2_an_inherited_git_dir_does_not_move_the_check(self):
        mac, elsewhere = self.consumer(), self.consumer()
        oid = mac.commit({"a.py": BAD})
        code, out = self.script(mac, "pre-push", self.line(oid),
                                env={"GIT_DIR": os.path.join(elsewhere.work, ".git")})
        self.assertEqual(1, code, out)

    def test_K_2_a_comment_and_a_local_config_do_not_switch_a_rule_off(self):
        mac = self.consumer()
        oid = mac.commit({"a.py": "print(nope)  # noqa\n", "ruff.toml": "lint.ignore = ['F821']\n"})
        code, out = self.script(mac, "pre-push", self.line(oid))
        self.assertEqual(1, code, out)

    def test_K_3_without_ruff_a_python_push_stops_and_names_the_command(self):
        mac = self.consumer(ruff=False)
        mac.commit({"notes.md": "n\n"})
        code, out = mac.push("origin", "main")
        self.assertEqual(0, code, out)                        # nothing to check, no Ruff needed
        oid = mac.commit({"a.py": GOOD})
        code, out = mac.push("origin", "main")
        self.assertNotEqual(0, code, out)
        self.assertIn("CODE CHECK NOT CHECKED", out)
        self.assertIn("python3 scripts/codecheck_push.py ruff", out)
        self.assertNotIn("codecheck_launch.py install", out)
        fake = os.path.join(mac.common, "codecheck", "ruff", checker.RUFF_VERSION, "bin", "ruff")
        mac.write_files({fake: "#!/bin/sh\necho ruff 0.0.0\n"})
        os.chmod(fake, 0o755)
        code, out = self.script(mac, "pre-push", self.line(oid))
        self.assertEqual(2, code, out)
        self.assertIn("python3 scripts/codecheck_push.py ruff", out)
        code, out = self.script(mac, "ruff")
        self.assertEqual(1, code, out)                        # a wrong environment is not overwritten

    def test_K_3_a_ruff_that_does_not_work_stops_and_names_the_command(self):
        mac = self.consumer(ruff=False)
        oid = mac.commit({"a.py": GOOD})
        fake = os.path.join(mac.common, "codecheck", "ruff", checker.RUFF_VERSION, "bin", "ruff")
        damaged = {"a file that is not a program": b"\x00\x01 not a program",
                   "fails after --version": ('#!/bin/sh\n[ "$1" = --version ] && echo "ruff %s" && exit 0\nexit 7\n'
                                             % checker.RUFF_VERSION).encode()}
        for case, content in damaged.items():
            mac.write_files({fake: content})
            os.chmod(fake, 0o755)
            code, out = self.script(mac, "pre-push", self.line(oid))
            self.assertEqual(2, code, (case, out))
            self.assertIn("python3 scripts/codecheck_push.py ruff", out, case)
            code, out = self.script(mac, "ruff")
            self.assertEqual(1, code, (case, out))
            self.assertIn("remove it and run the command again", out, case)

    def test_K_4_the_ruff_command_builds_the_environment_and_touches_nothing_else(self):
        mac = self.consumer(ruff=False)
        config = os.path.join(mac.common, "config")
        with open(config, "rb") as handle:
            before = handle.read()
        code, out = self.script(mac, "ruff")
        self.assertEqual(0, code, out)
        self.assertIn("installed", out)
        code, out = self.script(mac, "ruff")
        self.assertEqual(0, code, out)
        self.assertIn("already there", out)
        with open(config, "rb") as handle:
            self.assertEqual(before, handle.read())
        self.assertFalse(os.path.exists(os.path.join(mac.common, "hooks", "pre-push")))
        self.assertEqual(["ruff"], sorted(os.listdir(os.path.join(mac.common, "codecheck"))))
        self.assertEqual([checker.RUFF_VERSION], os.listdir(os.path.join(mac.common, "codecheck", "ruff")))
        mac.commit({"a.py": BAD})
        code, out = mac.push("origin", "main")
        self.assertIn("a.py:1 F821", out)

    def test_K_5_only_the_exact_value_false_turns_the_check_off(self):
        mac = self.consumer(ruff=False)
        oid = mac.commit({"a.py": BAD})
        mac.git("config", "codecheck.enabled", "False")
        code, out = self.script(mac, "pre-push", self.line(oid))
        self.assertEqual(2, code, out)
        mac.git("config", "codecheck.enabled", "false")
        code, out = self.script(mac, "pre-push", self.line(oid))
        self.assertEqual((0, "CODE CHECK IS OFF\n"), (code, out))

    def test_a_wrong_argument_is_a_usage_error(self):
        mac = self.consumer(ruff=False)
        code, out = self.script(mac, "install")
        self.assertEqual(64, code, out)


if __name__ == "__main__":
    unittest.main()
