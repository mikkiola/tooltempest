"""Tests of the install step, the pre-push hook, the switch, the tip call and `trial` (Sprint 1, item b).

Written for the Mac entry: a disposable bare remote and a disposable clone; the real `git push` runs the real
installed hook. The Ruff environment is built by pip from a local wheel directory (CODECHECK_WHEELHOUSE), so
no network is used.
"""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
from helpers import BAD, GOOD, CodecheckTestCase, MacRepo, checker, launcher  # noqa: E402


class MacCase(CodecheckTestCase):
    def setUp(self):
        self.mac = MacRepo()
        self.addCleanup(self.mac.cleanup)

    def installed(self):
        code, out = self.mac.install()
        self.assertEqual(0, code, out)
        return out


class InstallTests(MacCase):
    def test_install_builds_the_environment_and_the_three_files(self):
        out = self.installed()
        common = self.mac.common
        self.assertIn("install done", out)
        for rel in ("codecheck/run", "codecheck/objects.py", "hooks/pre-push",
                    "codecheck/ruff/%s/bin/ruff" % checker.RUFF_VERSION):
            self.assertTrue(os.path.exists(os.path.join(common, rel)), rel)
        self.assertTrue(os.access(os.path.join(common, "hooks", "pre-push"), os.X_OK))
        hook = open(os.path.join(common, "hooks", "pre-push")).read().split("\n")
        self.assertEqual(launcher.HOOK_MARKER, hook[1])

    def test_second_install_changes_nothing(self):
        self.installed()
        before = self.snapshot()
        inode = os.stat(os.path.join(self.mac.common, "codecheck", "ruff", checker.RUFF_VERSION)).st_ino
        self.installed()
        self.assertEqual(before, self.snapshot())
        self.assertEqual(inode, os.stat(os.path.join(self.mac.common, "codecheck", "ruff",
                                                     checker.RUFF_VERSION)).st_ino)

    def snapshot(self):
        import hashlib
        seen = {}
        root = os.path.join(self.mac.common, "codecheck")
        for base, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if not d.startswith(".tmp-") and d != "ruff"]
            for name in files:
                path = os.path.join(base, name)
                seen[os.path.relpath(path, root)] = hashlib.sha256(open(path, "rb").read()).hexdigest()
        hook = os.path.join(self.mac.common, "hooks", "pre-push")
        if os.path.exists(hook):
            seen["hook"] = hashlib.sha256(open(hook, "rb").read()).hexdigest()
        return seen

    def test_core_hooks_path_stops_the_install_and_writes_nothing(self):
        self.mac.git("config", "core.hooksPath", "/nonexistent-hooks")
        code, out = self.mac.install(check=False)
        self.assertEqual(1, code)
        self.assertIn("core.hooksPath", out)
        self.assertIn("pre-push", out)
        self.assertFalse(os.path.exists(os.path.join(self.mac.common, "codecheck")))

    def test_foreign_hook_stops_the_install_and_stays_as_it_was(self):
        hook = os.path.join(self.mac.common, "hooks", "pre-push")
        with open(hook, "w") as handle:
            handle.write("#!/bin/sh\n# my own hook\nexit 0\n")
        os.chmod(hook, 0o755)
        before = open(hook).read()
        code, out = self.mac.install(check=False)
        self.assertEqual(1, code)
        self.assertEqual(before, open(hook).read())
        self.assertFalse(os.path.exists(os.path.join(self.mac.common, "codecheck", "run")))
        self.assertFalse(os.path.exists(os.path.join(self.mac.common, "codecheck", "objects.py")))

    def test_a_running_launcher_that_differs_from_the_published_one_stops_the_install(self):
        with open(os.path.join(self.mac.work, "scripts", "codecheck_launch.py"), "ab") as handle:
            handle.write(b"\n# local edit\n")
        code, out = self.mac.install(check=False)
        self.assertEqual(1, code)
        self.assertIn("scripts/codecheck_launch.py", out)
        self.assertFalse(os.path.exists(os.path.join(self.mac.common, "hooks", "pre-push")))

    def test_failing_self_test_leaves_the_installed_state_unchanged(self):
        self.installed()
        before = self.snapshot()
        envs = os.path.join(self.mac.common, "codecheck", "ruff")
        text = open(os.path.join(self.mac.work, "scripts", "codecheck.py")).read()
        broken = text.replace('"F821": "print(nope)\\n"', '"F821": "print(1)\\n"', 1)
        self.assertNotEqual(text, broken)
        self.mac.commit({"scripts/codecheck.py": broken}, "weaken")
        code, out = self.mac.push("origin", "main")  # judged by the previous checker, which passes it
        self.assertEqual(0, code, out)
        self.mac.run(["rm", "-rf", os.path.join(envs, checker.RUFF_VERSION)])
        before = self.snapshot()
        self.mac.git("fetch", "-q", "origin")
        self.mac.git("remote", "set-head", "origin", "main")
        code, out = self.mac.install(check=False)
        self.assertEqual(1, code, out)
        self.assertIn("F821", out)
        self.assertFalse(os.path.exists(os.path.join(envs, checker.RUFF_VERSION)))
        self.assertEqual(before, self.snapshot())

    def test_a_published_hook_text_change_replaces_the_managed_hook(self):
        self.installed()
        hook = os.path.join(self.mac.common, "hooks", "pre-push")
        with open(hook, "a") as handle:
            handle.write("# stale\n")
        self.installed()
        self.assertNotIn("# stale", open(hook).read())

    def test_interrupted_update_keeps_the_hook_and_never_lets_a_push_out_unchecked(self):
        self.installed()
        # simulate "new launcher, old reader copy": the reader copy differs from the constant of the launcher
        with open(os.path.join(self.mac.common, "codecheck", "objects.py"), "ab") as handle:
            handle.write(b"\n# old\n")
        self.mac.git("checkout", "-q", "-b", "x")
        self.mac.commit({"a.py": GOOD})
        code, out = self.mac.push("origin", "x")
        self.assertNotEqual(0, code)
        self.assertIn("NOT CHECKED", out)
        self.assertIsNone(self.mac.remote_ref("refs/heads/x"))
        self.installed()
        code, out = self.mac.push("origin", "x")
        self.assertEqual(0, code, out)


class HookTests(MacCase):
    def setUp(self):
        super().setUp()
        self.installed()
        self.mac.git("checkout", "-q", "-b", "x")

    def test_broken_push_is_rejected_names_everything_and_the_ref_does_not_move(self):
        sha = self.mac.commit({"pkg/a.py": GOOD + BAD})
        code, out = self.mac.push("origin", "x")
        self.assertNotEqual(0, code)
        self.assertIn("BLOCKED", out)
        self.assertIn(sha[:12], out)
        self.assertIn("pkg/a.py:3 F821", out)
        self.assertIn("checked refs/heads/x %s" % sha, out)
        run_id = self.mac.runs()[-1]["run"]
        self.assertIn(run_id, out)
        self.assertIsNone(self.mac.remote_ref("refs/heads/x"))

    def test_clean_push_goes_out_and_every_run_adds_one_line(self):
        self.mac.commit({"a.py": GOOD})
        code, out = self.mac.push("origin", "x")
        self.assertEqual(0, code, out)
        self.assertIsNotNone(self.mac.remote_ref("refs/heads/x"))
        runs = self.mac.runs()
        self.assertEqual(1, len(runs))
        self.assertEqual({"run", "date", "verdict", "files", "seconds"}, set(runs[0]))
        self.assertEqual(("PASS", 1), (runs[0]["verdict"], runs[0]["files"]))
        self.mac.push("origin", "x")  # nothing new: still a run
        self.assertEqual(2, len(self.mac.runs()))

    def test_switch_off_in_the_common_config_lets_a_broken_push_out(self):
        self.mac.commit({"a.py": BAD})
        self.mac.git("config", "codecheck.enabled", "false")
        code, out = self.mac.push("origin", "x")
        self.assertEqual(0, code, out)
        self.assertIn("CODE CHECK IS OFF", out)
        self.mac.git("config", "codecheck.enabled", "true")
        self.mac.commit({"b.py": BAD})
        code, out = self.mac.push("origin", "x")
        self.assertNotEqual(0, code)

    def test_worktree_setting_and_git_dash_c_do_not_turn_the_check_off(self):
        self.mac.commit({"a.py": BAD})
        proc = self.mac.run(["git", "-c", "codecheck.enabled=false", "push", "origin", "x"], check=False)
        self.assertNotEqual(0, proc.returncode)
        self.mac.git("config", "extensions.worktreeConfig", "true")
        self.mac.git("config", "--worktree", "codecheck.enabled", "false")
        code, out = self.mac.push("origin", "x")
        self.assertNotEqual(0, code, out)

    def test_a_value_with_spaces_does_not_turn_it_off(self):
        self.mac.commit({"a.py": BAD})
        for value in (" false ", "false ", " false"):
            self.mac.git("config", "codecheck.enabled", value)
            code, out = self.mac.push("origin", "x")
            self.assertNotEqual(0, code, repr(value))
            self.assertNotIn("CODE CHECK IS OFF", out, repr(value))

    def hook(self, lines, url=None, extra_env=None):
        hook = os.path.join(self.mac.common, "hooks", "pre-push")
        if url is None:
            url = self.mac.git("remote", "get-url", "--push", "origin")
        proc = self.mac.run([hook, "origin", url], check=False, input_bytes="".join(lines).encode(),
                            extra_env=extra_env)
        return proc.returncode, (proc.stdout + proc.stderr).decode("utf-8", "replace")

    def test_exit_codes_are_1_for_blocked_and_2_for_not_checked(self):
        sha = self.mac.commit({"a.py": BAD})
        code, out = self.hook(["refs/heads/x %s refs/heads/x %s\n" % (sha, "0" * 40)])
        self.assertEqual(1, code, out)
        envs = os.path.join(self.mac.common, "codecheck", "ruff")
        os.rename(envs, envs + ".away")
        try:
            code, out = self.hook(["refs/heads/x %s refs/heads/x %s\n" % (sha, "0" * 40)])
        finally:
            os.rename(envs + ".away", envs)
        self.assertEqual(2, code, out)

    def new_bare(self, name, clone=False):
        dest = os.path.join(self.mac.tmp, name)
        if clone:
            self.mac.run(["git", "clone", "-q", "--bare", self.mac.remote, dest])
        else:
            self.mac.run(["git", "init", "-q", "--bare", "-b", "main", dest])
        return dest

    def test_a_rewrite_rule_is_not_applied_a_second_time_to_the_push_url(self):
        # Git gives the hook the URL it chose; `ls-remote` must not map that URL through `insteadOf` again.
        dest = self.new_bare("dest.git")
        self.mac.git("config", "url.%s.insteadOf" % self.mac.remote, dest)
        sha = self.mac.commit({"a.py": GOOD})
        code, out = self.hook(["refs/heads/x %s refs/heads/x %s\n" % (sha, "0" * 40)], url=dest)
        self.assertEqual(2, code, out)
        self.assertIn("no branch name", out)   # it asked the empty `dest`, not the repository that the rule names

    def test_the_rewrite_rule_stays_off_when_the_temporary_directory_is_inside_the_checkout(self):
        # Git looks for a repository upwards from its directory: a temporary directory inside the checkout
        # must not make the tip call read the local config.
        dest = self.new_bare("dest.git")
        self.mac.git("config", "url.%s.insteadOf" % self.mac.remote, dest)
        inside = os.path.join(self.mac.work, "tmpd")
        os.makedirs(inside)
        sha = self.mac.commit({"README": "notes\n"})
        code, out = self.hook(["refs/heads/x %s refs/heads/x %s\n" % (sha, "0" * 40)], url=dest,
                              extra_env={"TMPDIR": inside})
        self.assertEqual(2, code, out)
        self.assertIn("no branch name", out)

    def test_a_relative_push_url_keeps_its_components_when_it_passes_a_symlink(self):
        # `link/../x.git` means the parent of the link target, not the parent of the link.
        deep = os.path.join(self.mac.tmp, "deep")
        os.makedirs(os.path.join(deep, "d"))
        self.mac.run(["git", "clone", "-q", "--bare", self.mac.remote, os.path.join(deep, "x.git")])
        os.symlink(os.path.join(deep, "d"), os.path.join(self.mac.work, "lnk"))
        self.mac.commit({"README": "notes\n"})
        sha = self.mac.git("rev-parse", "HEAD")
        code, out = self.hook(["refs/heads/x %s refs/heads/x %s\n" % (sha, "0" * 40)], url="lnk/../x.git")
        self.assertEqual(0, code, out)
        self.assertIn("CODE CHECK PASS", out)

    def test_a_switch_value_with_a_trailing_newline_does_not_turn_it_off(self):
        self.mac.commit({"a.py": BAD})
        self.mac.git("config", "codecheck.enabled", "false\n")
        code, out = self.mac.push("origin", "x")
        self.assertNotEqual(0, code, out)
        self.assertNotIn("CODE CHECK IS OFF", out)

    def test_a_relative_push_url_is_resolved_from_the_directory_of_the_hook_call(self):
        self.mac.git("config", "remote.origin.pushurl", os.path.relpath(self.mac.remote, self.mac.work))
        self.mac.commit({"README": "notes\n"})
        code, out = self.mac.push("origin", "x")
        self.assertEqual(0, code, out)
        self.assertIn("CODE CHECK PASS", out)

    def test_the_fetch_advice_names_the_repository_of_the_push_not_origin(self):
        dest = self.new_bare("dest.git", clone=True)
        sha = self.mac.commit({"README": "notes\n"})
        code, out = self.hook(["refs/heads/x %s refs/heads/x %s\n" % (sha, "1" * 40)], url=dest)
        self.assertEqual(2, code, out)
        self.assertIn("git fetch %s refs/heads/x" % dest, out)

    def test_a_password_in_the_push_url_is_not_printed(self):
        sha = self.mac.commit({"README": "notes\n"})
        for url, secret in (("https://user:s3cretpass@127.0.0.1:9/x.git", "s3cretpass"),
                            ("https://user:pa@ssword@127.0.0.1:9/x.git", "ssword"),
                            ("https://tokenvalue123@127.0.0.1:9/x.git", "tokenvalue123")):
            code, out = self.hook(["refs/heads/x %s refs/heads/x %s\n" % (sha, "1" * 40)], url=url)
            self.assertEqual(2, code, out)
            self.assertNotIn(secret, out, url)

    def test_an_empty_push_url_is_not_checked(self):
        sha = self.mac.commit({"README": "notes\n"})
        code, out = self.hook(["refs/heads/x %s refs/heads/x %s\n" % (sha, "0" * 40)], url="")
        self.assertEqual(2, code, out)

    def test_a_hook_call_without_a_push_url_is_not_checked(self):
        sha = self.mac.commit({"a.py": GOOD})
        hook = os.path.join(self.mac.common, "hooks", "pre-push")
        proc = self.mac.run([hook, "origin"], check=False,
                            input_bytes=("refs/heads/x %s refs/heads/x %s\n" % (sha, "0" * 40)).encode())
        self.assertEqual(2, proc.returncode, proc.stderr)
        self.assertIn(b"NOT CHECKED", proc.stdout + proc.stderr)

    def test_a_push_url_that_names_another_repository_is_not_checked(self):
        dest = os.path.join(self.mac.tmp, "dest.git")
        self.mac.run(["git", "init", "-q", "--bare", "-b", "main", dest])
        self.mac.git("config", "remote.origin.pushurl", dest)
        self.mac.commit({"a.py": GOOD})
        code, out = self.mac.push("origin", "x")
        self.assertNotEqual(0, code, out)
        self.assertIn("NOT CHECKED", out)
        proc = self.mac.run(["git", "--git-dir", dest, "rev-parse", "-q", "--verify", "refs/heads/x"], check=False)
        self.assertNotEqual(0, proc.returncode)

    def test_other_values_do_not_turn_it_off(self):
        self.mac.commit({"a.py": BAD})
        for value in ("no", "off", "0", "False"):
            self.mac.git("config", "codecheck.enabled", value)
            code, out = self.mac.push("origin", "x")
            self.assertNotEqual(0, code, value)

    def test_tip_call_name_or_id_difference_is_not_checked_even_for_notes_only(self):
        self.mac.git("checkout", "-q", "main")
        # a second commit lands on the remote that the clone has not fetched
        clone = os.path.join(self.mac.tmp, "other")
        self.mac.run(["git", "clone", "-q", self.mac.remote, clone], cwd=self.mac.tmp)
        self.mac.run(["git", "-C", clone, "-c", "commit.gpgsign=false", "commit", "-q", "--allow-empty", "-m", "n"])
        self.mac.run(["git", "-C", clone, "push", "-q", "origin", "main"])
        self.mac.git("checkout", "-q", "x")
        self.mac.commit({"notes.txt": "n\n"})
        code, out = self.mac.push("origin", "x")
        self.assertNotEqual(0, code)
        self.assertIn("fetch the default branch first", out)
        self.assertIsNone(self.mac.remote_ref("refs/heads/x"))
        self.mac.git("fetch", "-q", "origin")
        code, out = self.mac.push("origin", "x")
        self.assertEqual(0, code, out)

    def test_tip_call_failure_is_not_checked(self):
        self.mac.commit({"notes.txt": "n\n"})
        self.mac.git("remote", "set-url", "origin", os.path.join(self.mac.tmp, "gone.git"))
        proc = self.mac.run(["git", "push", os.path.join(self.mac.tmp, "gone.git"), "x"], check=False)
        self.assertNotEqual(0, proc.returncode)

    def test_notes_only_push_goes_out_without_ruff(self):
        self.mac.run(["mv", os.path.join(self.mac.common, "codecheck", "ruff"),
                      os.path.join(self.mac.tmp, "ruff-away")])
        self.mac.commit({"notes.txt": "n\n"})
        code, out = self.mac.push("origin", "x")
        self.assertEqual(0, code, out)
        self.mac.commit({"a.py": GOOD})
        code, out = self.mac.push("origin", "x")
        self.assertNotEqual(0, code)
        self.assertIn("install", out)

    def test_deletion_of_a_branch_with_nothing_to_check_goes_out(self):
        self.mac.commit({"a.py": GOOD})
        self.mac.push("origin", "x")
        code, out = self.mac.push("origin", "--delete", "x")
        self.assertEqual(0, code, out)
        self.assertIsNone(self.mac.remote_ref("refs/heads/x"))

    def test_push_to_default_branch_is_judged_by_the_previous_head(self):
        self.mac.git("checkout", "-q", "main")
        self.mac.commit({"a.py": BAD})
        code, out = self.mac.push("origin", "main")
        self.assertNotEqual(0, code)
        self.assertEqual(self.mac.p0, self.mac.remote_ref("refs/heads/main"))


class TrialTests(MacCase):
    def test_trial_counts_confirmed_false_and_not_checked(self):
        import json
        self.installed()
        runs = os.path.join(self.mac.common, "codecheck", "runs.jsonl")
        rows = [("R1", "BLOCKED"), ("R2", "BLOCKED"), ("R3", "NOT CHECKED"), ("R4", "PASS")]
        with open(runs, "w") as handle:
            for run_id, verdict in rows:
                handle.write(json.dumps({"run": run_id, "date": "d", "verdict": verdict, "files": 1,
                                         "seconds": 0.1}) + "\n")
        cases = os.path.join(self.mac.tmp, "cases.md")
        with open(cases, "w") as handle:
            handle.write("| Case | Date | Kind | Cause | Owner decision | Reason |\n|---|---|---|---|---|---|\n"
                         "| R2 the rule was wrong | d | false block | F633 | keep | x |\n"
                         "| other | d | missed breakage | no rule | - | x |\n")
        proc = self.mac.run([sys.executable, "-B", "scripts/codecheck_launch.py", "trial", "--cases", cases])
        text = proc.stdout.decode()
        self.assertIn("confirmed findings 1; false blocks 1; NOT CHECKED 1", text)


if __name__ == "__main__":
    unittest.main()
