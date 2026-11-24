"""`scripts/worktree_cleanup.sh`, the gated worktree cleanup (universal rules, "Worktree lifecycle").

The script reads the process table and open files, so these tests run on macOS only (it is written for macOS bash
3.2) and use throwaway repositories under /private/tmp. They check the contract: what a dry run changes, what
`apply` removes, what it refuses, and that it never uses a force option. Each gate has a test that makes only that
gate fail, and a failure of the process table or of the open-file listing (`ps`, `lsof`: unavailable, exit non-zero,
or no output) must skip the item with the reason, never let it through.

Four behaviours are pinned by a positive and a negative case each: the installed payload of the pin is an allowed
ignored entry (and an unrelated ignored file is not); a branch that is contained in origin/main needs no backup
bundle (and a branch with unique commits is refused with or without one); the script's own invocation is not a live
process on the worktree (and a foreign process is); an emptied worktree directory is reported with the command that
prunes it (and a directory that merely holds something else is not).

The process gate is also pinned on the edge of a match (a process in `NAME2` or `radar-NAME` does not use `NAME`, a
process inside it does, and the session directory name counts only as a whole name), on the reading that authorizes a
removal (taken after the slow gates and just before it; a tool that fails then skips the item), on the worklist suffix,
and on the partial outcome and the allowlist limit that the script header states.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import uuid

from dist_helpers import REPO_ROOT

MANIFEST = REPO_ROOT / "MANIFEST.txt"

SCRIPT = REPO_ROOT / "scripts" / "worktree_cleanup.sh"


def clean_env(extra=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull})
    env.update(extra or {})
    return env


def git(cwd, *args):
    proc = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
                           "-c", "core.hooksPath=/dev/null", *args], cwd=cwd, capture_output=True, text=True, env=clean_env())
    if proc.returncode != 0:
        raise AssertionError("git %s: %s" % (" ".join(args), proc.stderr))
    return proc.stdout.strip()


@unittest.skipUnless(sys.platform == "darwin" and os.path.isdir("/private/tmp"), "macOS only")
class CleanupScriptTests(unittest.TestCase):
    def setUp(self):
        self.t = os.path.realpath(tempfile.mkdtemp(prefix="ttwt-", dir="/private/tmp"))
        self.addCleanup(shutil.rmtree, self.t, True)
        self.helpers = []  # processes that a test started to be seen by the script; none may outlive the test
        self.addCleanup(self.assert_no_helper_left)  # registered before the releases, so it runs after them
        self.ws = os.path.join(self.t, "ws")
        self.bk = os.path.join(self.t, "bk")
        self.scratch = os.path.join(self.t, "scratch")
        origin = os.path.join(self.t, "origin.git")
        os.makedirs(self.ws)
        git(self.t, "init", "-q", "--bare", "-b", "main", origin)
        self.repo = os.path.join(self.ws, "r1")
        git(self.t, "clone", "-q", origin, self.repo)
        with open(os.path.join(self.repo, "a.txt"), "w") as fh:
            fh.write("1\n")
        with open(os.path.join(self.repo, ".gitignore"), "w") as fh:
            fh.write("*.log\n__pycache__/\n")
        for keep in ("scripts/keep.txt", "docs/keep.md"):  # tracked, as in a consumer: these directories are never wholly ignored
            os.makedirs(os.path.dirname(os.path.join(self.repo, keep)), exist_ok=True)
            with open(os.path.join(self.repo, keep), "w") as fh:
                fh.write("tracked\n")
        self.exclude = os.path.join(self.repo, ".git", "info", "exclude")  # shared by every worktree of the repository
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "one")
        git(self.repo, "push", "-q", "origin", "HEAD:main")
        git(self.repo, "fetch", "-q", "origin")
        git(self.repo, "branch", "--set-upstream-to=origin/main", "main")
        # a unique token: the script treats a process that mentions the session directory as a user of it
        self.suffix = "sid%s/s2/scratchpad/wt" % uuid.uuid4().hex
        self.wt = os.path.join(self.scratch, self.suffix)
        git(self.repo, "worktree", "add", "-q", "-b", "feat/x", self.wt)
        self.storage = os.path.join(self.t, "storage.json")
        open(self.storage, "w").close()
        self.work = os.path.join(self.t, "worklist.txt")
        self.write_worklist()

    def write_worklist(self):
        head = git(self.wt, "rev-parse", "--short", "HEAD")
        with open(self.work, "w") as fh:
            fh.write("# one item\n\nr1|%s|%s|feat/x\n" % (self.suffix, head))

    def bundle(self):
        os.makedirs(os.path.join(self.bk, "r1"), exist_ok=True)
        git(self.repo, "bundle", "create", os.path.join(self.bk, "r1", "backup-branches.bundle"), "--all")

    NEEDED = ("git", "grep", "cut", "awk", "sort", "date", "mktemp", "shasum", "wc", "tr", "head", "rm", "ps", "lsof")

    def stub_bin(self, name, body=None):
        """A bin directory that holds every tool the script needs; `name` is replaced by a stub that runs `body`
        (a shell snippet), or left out entirely when `body` is None. Returns the PATH value."""
        d = os.path.join(self.t, "bin-" + name + ("-gone" if body is None else "-stub"))
        os.makedirs(d, exist_ok=True)
        for tool in self.NEEDED:
            real = shutil.which(tool) or shutil.which(tool, path="/usr/sbin:/usr/bin:/bin")
            if tool == name:
                if body is not None:
                    with open(os.path.join(d, tool), "w") as fh:
                        fh.write("#!/bin/bash\n%s\n" % body)
                    os.chmod(os.path.join(d, tool), 0o755)
            elif real and not os.path.exists(os.path.join(d, tool)):
                os.symlink(real, os.path.join(d, tool))
        return d

    def assert_skipped_with_reason(self, out, tool):
        self.assertTrue(os.path.isdir(self.wt), out)
        self.assertEqual(git(self.repo, "branch", "--list", "feat/x").strip().lstrip("+ "), "feat/x")
        self.assertNotIn("all gates pass", out)
        self.assertIn("SKIP: [r1] %s" % self.wt, out)
        self.assertIn("%s unusable" % tool, out)

    def add_ignored(self, rel, text="x\n", src=None):
        """An ignored file in the worktree (listed in the shared exclude file, as a consumer's .gitignore lists an
        installed file path by path); `src` copies a real file instead of writing `text`."""
        path = os.path.join(self.wt, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if src is not None:
            shutil.copy(src, path)
        else:
            with open(path, "w") as fh:
                fh.write(text)
        with open(self.exclude, "a") as fh:
            fh.write("/%s\n" % rel)
        return path

    def installed_payload_paths(self):
        """The consumer-target payload of the pin: MANIFEST.txt lines under scripts/, schemas/ and docs/tooltempest/."""
        lines = [l.strip() for l in MANIFEST.read_text(encoding="utf-8").splitlines() if l.strip()]
        return [l for l in lines if l.startswith(("scripts/", "schemas/", "docs/tooltempest/"))]

    def run_script(self, mode, env_extra=None, worklist=None, script=None):
        env = clean_env({"TT_WORKSPACE": self.ws, "TT_BACKUP_DIR": self.bk, "TT_SCRATCH_PREFIX": self.scratch + "/",
                         "TT_VSCODE_STORAGE": self.storage})
        env.update(env_extra or {})
        for k in [k for k, v in env.items() if v is None]:
            del env[k]
        args = ["/bin/bash", str(script or SCRIPT), mode] + ([worklist or self.work] if worklist != "" else [])
        proc = subprocess.run(args, capture_output=True, text=True, env=env, timeout=170)
        return proc.returncode, proc.stdout + proc.stderr

    def test_the_script_is_valid_bash_3_2_and_uses_no_force_option_or_associative_array(self):
        self.assertEqual(subprocess.run(["/bin/bash", "-n", str(SCRIPT)], capture_output=True).returncode, 0)
        text = SCRIPT.read_text(encoding="utf-8")
        self.assertNotIn("declare -A", text)
        self.assertNotRegex(text, r"branch -D|worktree remove --force|worktree remove -f|--force")
        self.assertTrue(os.access(SCRIPT, os.X_OK))

    def test_usage_errors_stop_before_anything_is_read(self):
        for env_extra, worklist, needle in (({}, "", "usage"), ({"TT_WORKSPACE": None}, None, "TT_WORKSPACE"),
                                            ({"TT_BACKUP_DIR": None}, None, "TT_BACKUP_DIR"), ({}, "/does/not/exist", "usage")):
            with self.subTest(case=needle):
                rc, out = self.run_script("dry", env_extra, worklist)
                self.assertEqual(rc, 2, out)
                self.assertIn(needle, out)
        rc, out = self.run_script("bogus")
        self.assertEqual(rc, 2)
        self.assertTrue(os.path.isdir(self.wt))

    def test_a_dry_run_changes_nothing_and_names_the_planned_commands(self):
        self.bundle()
        rc, out = self.run_script("dry")
        self.assertEqual(rc, 0, out)
        self.assertIn("all gates pass", out)
        self.assertIn("worktree remove %s" % self.wt, out)
        self.assertIn("DRY RUN: nothing changed", out)
        self.assertTrue(os.path.isdir(self.wt))
        self.assertIn("feat/x", git(self.repo, "branch", "--list", "feat/x"))

    def test_apply_removes_a_clean_integrated_worktree_and_its_branch(self):
        self.bundle()
        rc, out = self.run_script("apply")
        self.assertEqual(rc, 0, out)
        self.assertFalse(os.path.exists(self.wt))
        self.assertEqual(git(self.repo, "branch", "--list", "feat/x"), "")
        self.assertIn("=== skipped: none", out)

    def test_uncommitted_changes_unintegrated_work_a_missing_backup_and_a_used_worktree_are_all_skipped(self):
        self.bundle()
        with open(os.path.join(self.wt, "new.txt"), "w") as fh:
            fh.write("untracked\n")
        rc, out = self.run_script("apply")
        self.assertEqual(rc, 0, out)
        self.assertTrue(os.path.isdir(self.wt))
        self.assertIn("blocking entry", out)
        os.remove(os.path.join(self.wt, "new.txt"))
        with open(os.path.join(self.wt, "b.txt"), "w") as fh:
            fh.write("work\n")
        git(self.wt, "add", "-A")
        git(self.wt, "commit", "-q", "-m", "unintegrated")
        self.write_worklist()
        self.bundle()
        rc, out = self.run_script("apply")
        self.assertTrue(os.path.isdir(self.wt))
        self.assertIn("gate ancestor of origin/main: NO", out)
        self.assertIn("feat/x", git(self.repo, "branch", "--list", "feat/x"))
        # a process whose working directory is the worktree
        git(self.wt, "reset", "-q", "--hard", "origin/main")
        self.write_worklist()
        self.bundle()
        holder = subprocess.Popen(["/bin/sleep", "60"], cwd=self.wt)
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        rc, out = self.run_script("apply")
        self.assertTrue(os.path.isdir(self.wt), out)
        self.assertIn("gate lsof:", out)
        self.assertNotIn("all gates pass", out)

    def test_an_integrated_branch_needs_no_backup_bundle(self):
        # no bundle at all: the tip is contained in origin/main, so nothing is lost by removing the branch
        rc, out = self.run_script("apply")
        self.assertEqual(rc, 0, out)
        self.assertIn("contained in origin/main", out)
        self.assertFalse(os.path.exists(self.wt), out)
        self.assertEqual(git(self.repo, "branch", "--list", "feat/x"), "")
        self.assertIn("=== skipped: none", out)

    def test_a_stale_backup_bundle_does_not_block_an_integrated_branch(self):
        self.bundle()
        with open(os.path.join(self.wt, "b.txt"), "w") as fh:
            fh.write("more\n")
        git(self.wt, "add", "-A")
        git(self.wt, "commit", "-q", "-m", "after the backup")
        git(self.repo, "push", "-q", "origin", "feat/x:main")  # integrated; the bundle no longer holds the tip
        git(self.repo, "fetch", "-q", "origin")
        self.write_worklist()
        rc, out = self.run_script("dry")
        self.assertEqual(rc, 0, out)
        self.assertIn("all gates pass", out)
        self.assertTrue(os.path.isdir(self.wt))

    def test_a_branch_with_unique_commits_is_refused_by_the_ancestor_gate_with_or_without_a_backup_bundle(self):
        with open(os.path.join(self.wt, "b.txt"), "w") as fh:
            fh.write("work\n")
        git(self.wt, "add", "-A")
        git(self.wt, "commit", "-q", "-m", "unintegrated")
        self.write_worklist()
        for with_bundle in (False, True):
            with self.subTest(with_bundle=with_bundle):
                if with_bundle:
                    self.bundle()  # the tip is saved: the branch is still not integrated, so it still stays
                rc, out = self.run_script("apply")
                self.assertTrue(os.path.isdir(self.wt), out)
                self.assertIn("gate ancestor of origin/main: NO", out)
                self.assertNotIn("all gates pass", out)
                self.assertIn("feat/x", git(self.repo, "branch", "--list", "feat/x"))

    def test_a_worktree_named_in_the_vscode_storage_file_is_skipped(self):
        self.bundle()
        with open(self.storage, "w") as fh:
            fh.write('{"windows": [{"folder": "file://%s"}]}\n' % self.wt)
        rc, out = self.run_script("apply")
        self.assertEqual(rc, 0, out)
        self.assertTrue(os.path.isdir(self.wt), out)
        self.assertIn("gate storage.json matches: 1", out)
        self.assertNotIn("all gates pass", out)

    def test_a_process_that_names_the_worktree_on_its_command_line_is_skipped(self):
        self.bundle()
        holder = subprocess.Popen(["/bin/sh", "-c", "sleep 60; :", "marker", self.wt],  # not its cwd, no open file: only `ps` sees it
                                  start_new_session=True)
        self.addCleanup(holder.wait)
        self.addCleanup(os.killpg, holder.pid, 9)  # the shell and its `sleep` child
        rc, out = self.run_script("apply")
        self.assertTrue(os.path.isdir(self.wt), out)
        self.assertRegex(out, r"gate lsof: none\s+ps: +\d+ +\d+ +/bin/sh -c sleep 60; : marker")
        self.assertNotIn("all gates pass", out)

    def test_a_process_with_the_worktree_as_its_working_directory_is_seen_by_lsof(self):
        self.bundle()
        holder = subprocess.Popen(["/bin/sleep", "60"], cwd=self.wt)
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        rc, out = self.run_script("apply")
        self.assertTrue(os.path.isdir(self.wt), out)
        self.assertNotIn("cannot tell", out)  # lsof worked: this is a detection, not the fail-closed path
        self.assertRegex(out, r"gate lsof: \d+\t")  # a row of the open-file list: pid, command, fd, name
        self.assertNotIn("all gates pass", out)

    def test_an_ignored_entry_outside_the_allowlist_is_skipped_and_an_allowlisted_one_is_not(self):
        self.bundle()
        os.makedirs(os.path.join(self.wt, "__pycache__"))
        with open(os.path.join(self.wt, "__pycache__", "x.pyc"), "w") as fh:
            fh.write("x\n")
        rc, out = self.run_script("dry")
        self.assertIn("all gates pass", out)  # an allowlisted generated path alone does not block
        with open(os.path.join(self.wt, "debug.log"), "w") as fh:  # ignored by .gitignore, not on the allowlist
            fh.write("secret-ish\n")
        rc, out = self.run_script("apply")
        self.assertTrue(os.path.isdir(self.wt), out)
        self.assertIn("not allowlisted: !! debug.log", out)
        self.assertNotIn("all gates pass", out)

    # --- a failing process table or open-file listing must never read as "no process uses the worktree" ---

    def test_ps_that_exits_non_zero_skips_the_item_with_the_reason(self):
        self.bundle()
        bindir = self.stub_bin("ps", 'echo "ps: boom" >&2; exit 1')
        rc, out = self.run_script("apply", {"PATH": bindir})
        self.assertEqual(rc, 0, out)
        self.assert_skipped_with_reason(out, "ps")

    def test_ps_that_prints_nothing_skips_the_item_with_the_reason(self):
        self.bundle()
        bindir = self.stub_bin("ps", "exit 0")
        rc, out = self.run_script("apply", {"PATH": bindir})
        self.assert_skipped_with_reason(out, "ps")

    def test_ps_that_cannot_be_run_skips_the_item_with_the_reason(self):
        self.bundle()
        bindir = self.stub_bin("ps", None)
        rc, out = self.run_script("apply", {"PATH": bindir})
        self.assert_skipped_with_reason(out, "ps")

    def test_lsof_that_exits_non_zero_skips_the_item_with_the_reason(self):
        self.bundle()
        bindir = self.stub_bin("lsof", 'echo "lsof: boom" >&2; exit 1')
        rc, out = self.run_script("apply", {"PATH": bindir})
        self.assertEqual(rc, 0, out)
        self.assert_skipped_with_reason(out, "lsof")

    def test_lsof_that_prints_nothing_skips_the_item_with_the_reason(self):
        self.bundle()
        bindir = self.stub_bin("lsof", "exit 0")
        rc, out = self.run_script("apply", {"PATH": bindir})
        self.assert_skipped_with_reason(out, "lsof")

    def test_lsof_that_cannot_be_run_skips_the_item_with_the_reason(self):
        self.bundle()
        bindir = self.stub_bin("lsof", None)
        rc, out = self.run_script("apply", {"PATH": bindir})
        self.assert_skipped_with_reason(out, "lsof")

    def test_a_dry_run_with_a_failing_ps_lists_no_planned_command_for_the_item(self):
        self.bundle()
        bindir = self.stub_bin("ps", "exit 1")
        rc, out = self.run_script("dry", {"PATH": bindir})
        self.assertEqual(rc, 0, out)
        self.assertNotIn("worktree remove %s" % self.wt, out)
        self.assertIn("ps unusable", out)

    def test_a_ps_stub_that_wraps_the_real_ps_does_not_change_the_result(self):
        # a stub that only wraps the real `ps`: the same item passes, so the skips above are due to the failure
        self.bundle()
        bindir = self.stub_bin("ps", 'exec %s "$@"' % shutil.which("ps"))
        rc, out = self.run_script("dry", {"PATH": bindir})
        self.assertIn("all gates pass", out)

    def test_a_path_outside_the_scratch_prefix_stops_the_run(self):
        self.bundle()
        rc, out = self.run_script("apply", {"TT_SCRATCH_PREFIX": os.path.join(self.t, "elsewhere") + "/"})
        self.assertEqual(rc, 1, out)
        self.assertIn("outside the scratch area", out)
        self.assertTrue(os.path.isdir(self.wt))

    def test_a_malformed_worklist_item_stops_the_run_before_any_gate_runs(self):
        self.bundle()
        for line in ("r1|%s||feat/x" % self.suffix, "r1|%s|abc|feat/x" % self.suffix, "r1||1234567|feat/x",
                     "|%s|1234567|feat/x" % self.suffix, "r1|%s|1234567|feat/x|extra" % self.suffix, "r1|%s|1234567" % self.suffix):
            with self.subTest(line=line):
                with open(self.work, "w") as fh:
                    fh.write(line + "\n")
                rc, out = self.run_script("apply")
                self.assertEqual(rc, 1, out)
                self.assertIn("malformed worklist item", out)
                self.assertTrue(os.path.isdir(self.wt))

    def test_an_empty_or_comment_only_worklist_and_a_missing_storage_file_stop_the_run(self):
        self.bundle()
        with open(self.work, "w") as fh:
            fh.write("# nothing\n\n")
        rc, out = self.run_script("apply")
        self.assertEqual(rc, 2, out)
        self.assertIn("no items", out)
        self.write_worklist()
        rc, out = self.run_script("apply", {"TT_VSCODE_STORAGE": os.path.join(self.t, "absent.json")})
        self.assertEqual(rc, 1, out)
        self.assertIn("storage file does not exist", out)
        self.assertTrue(os.path.isdir(self.wt))

    def test_an_unexpected_head_or_branch_stops_the_run(self):
        self.bundle()
        with open(self.work, "w") as fh:
            fh.write("r1|%s|0000000|feat/x\n" % self.suffix)
        rc, out = self.run_script("apply")
        self.assertEqual(rc, 1, out)
        self.assertIn("!= expected", out)
        self.assertTrue(os.path.isdir(self.wt))

    # --- (a) the installed payload of the pin is an allowed ignored entry ---

    def test_every_installed_payload_file_of_the_manifest_is_an_allowed_ignored_entry(self):
        # the real MANIFEST.txt drives this: a payload file added to scripts/, schemas/ or docs/tooltempest/ without
        # a matching entry of the allowlist fails here, in ToolTempest, instead of blocking every consumer worktree
        paths = self.installed_payload_paths()
        self.assertIn("scripts/tt_pin_check.py", paths)
        self.assertIn("scripts/check_mutable_reads.py", paths)
        self.assertIn("scripts/worktree_cleanup.sh", paths)
        for rel in paths + [".tooltempest.receipt.json"]:
            self.add_ignored(rel)
        rc, out = self.run_script("dry")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("not allowlisted", out)
        self.assertIn("all gates pass", out)

    def test_an_ignored_file_of_scripts_that_is_not_payload_still_blocks(self):
        for rel in self.installed_payload_paths():
            self.add_ignored(rel)
        self.add_ignored("scripts/local_notes.txt")
        rc, out = self.run_script("apply")
        self.assertTrue(os.path.isdir(self.wt), out)
        self.assertIn("not allowlisted: !! scripts/local_notes.txt", out)
        self.assertNotIn("all gates pass", out)

    # --- (c) the script's own invocation is not a live process on the worktree ---

    def test_the_scripts_own_command_line_that_names_the_session_directory_is_not_a_user_of_the_worktree(self):
        sid_dir = os.path.join(self.t, self.suffix.split("/")[0])  # the worklist lives in the session directory
        os.makedirs(sid_dir)
        work = os.path.join(sid_dir, "worklist.txt")
        shutil.copy(self.work, work)
        rc, out = self.run_script("dry", worklist=work)
        self.assertEqual(rc, 0, out)
        self.assertIn("gate lsof: none   ps: none", out)
        self.assertIn("all gates pass", out)

    def test_a_copy_of_the_script_that_is_installed_in_the_worktree_does_not_block_itself(self):
        installed = self.add_ignored("scripts/worktree_cleanup.sh", src=SCRIPT)
        os.chmod(installed, 0o755)
        rc, out = self.run_script("dry", script=installed)  # bash holds the script file open and the command line names it
        self.assertEqual(rc, 0, out)
        self.assertIn("gate lsof: none   ps: none", out)
        self.assertIn("all gates pass", out)

    def test_a_foreign_process_that_names_the_worktree_still_blocks_when_the_script_names_it_too(self):
        sid_dir = os.path.join(self.t, self.suffix.split("/")[0])
        os.makedirs(sid_dir)
        work = os.path.join(sid_dir, "worklist.txt")
        shutil.copy(self.work, work)
        # the parent of the script is not the script: its command line names the worktree, so the item is skipped
        proc = subprocess.run(["/bin/sh", "-c", '/bin/bash "$0" "$@"; :', str(SCRIPT), "dry", work, "marker", self.wt],
                              capture_output=True, text=True, timeout=170,
                              env=clean_env({"TT_WORKSPACE": self.ws, "TT_BACKUP_DIR": self.bk,
                                             "TT_SCRATCH_PREFIX": self.scratch + "/", "TT_VSCODE_STORAGE": self.storage}))
        out = proc.stdout + proc.stderr
        self.assertRegex(out, r"gate lsof: none\s+ps: +\d+ +\d+ +/bin/sh -c")
        self.assertNotIn("all gates pass", out)

    # --- (d) an emptied worktree directory is reported with the command that prunes it ---

    def test_an_empty_directory_of_a_registered_worktree_names_git_worktree_prune(self):
        for name in os.listdir(self.wt):  # the checkout is gone; the directory and Git's registration remain
            path = os.path.join(self.wt, name)
            shutil.rmtree(path) if os.path.isdir(path) and not os.path.islink(path) else os.remove(path)
        self.assertEqual(os.listdir(self.wt), [])
        for mode in ("dry", "apply"):
            with self.subTest(mode=mode):
                rc, out = self.run_script(mode)
                self.assertEqual(rc, 0, out)
                self.assertIn("worktree prune", out)
                self.assertIn("-C %s worktree prune" % self.repo, out)
                self.assertIn("SKIP: [r1] %s" % self.wt, out)
                self.assertNotIn("gate HEAD", out)  # not the misleading "HEAD  != <tip>"
                self.assertNotIn("all gates pass", out)
                self.assertTrue(os.path.isdir(self.wt))
                self.assertIn("feat/x", git(self.repo, "branch", "--list", "feat/x"))
        self.assertIn(self.wt, git(self.repo, "worktree", "list"))  # the script never prunes

    def test_a_directory_that_holds_only_a_hidden_file_is_not_reported_as_prunable(self):
        for name in os.listdir(self.wt):
            path = os.path.join(self.wt, name)
            shutil.rmtree(path) if os.path.isdir(path) and not os.path.islink(path) else os.remove(path)
        with open(os.path.join(self.wt, ".hidden"), "w") as fh:
            fh.write("x\n")
        rc, out = self.run_script("dry")
        self.assertNotIn("worktree prune", out)
        self.assertNotIn("all gates pass", out)

    def test_a_directory_that_holds_something_else_is_not_reported_as_prunable(self):
        for name in os.listdir(self.wt):
            path = os.path.join(self.wt, name)
            shutil.rmtree(path) if os.path.isdir(path) and not os.path.islink(path) else os.remove(path)
        with open(os.path.join(self.wt, "stray.txt"), "w") as fh:
            fh.write("not a checkout\n")
        rc, out = self.run_script("apply")
        self.assertTrue(os.path.isdir(self.wt), out)
        self.assertNotIn("worktree prune", out)
        self.assertNotIn("all gates pass", out)

    def test_a_missing_directory_is_still_reported_as_missing(self):
        shutil.rmtree(self.wt)
        rc, out = self.run_script("apply")
        self.assertIn("directory missing", out)
        self.assertNotIn("all gates pass", out)

    # --- the process gate matches a whole path and a whole name, never a substring ---

    def add_worktree(self, path, branch):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        git(self.repo, "worktree", "add", "-q", "-b", branch, path)
        return path

    def write_worklist_for(self, suffix, path, branch):
        head = git(path, "rev-parse", "--short", "HEAD")
        with open(self.work, "w") as fh:
            fh.write("r1|%s|%s|%s\n" % (suffix, head, branch))

    def release(self, holder):
        if holder.poll() is None:
            os.killpg(holder.pid, 9)  # the holder leads its own session, so its process group is its pid
        try:
            holder.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.fail("helper process %d is still running 10 seconds after SIGKILL" % holder.pid)

    def started(self, holder):
        self.helpers.append(holder)
        self.addCleanup(self.release, holder)
        return holder

    def hold_cwd(self, cwd):
        return self.started(subprocess.Popen(["/bin/sleep", "60"], cwd=cwd, start_new_session=True))

    def hold_naming(self, *names):
        """A process that only `ps` sees: the names are on its command line, it holds nothing in the worktree."""
        return self.started(subprocess.Popen(["/bin/sh", "-c", "sleep 60; :", "marker", *names], start_new_session=True))

    def assert_no_helper_left(self):
        self.assertEqual([h.pid for h in self.helpers if h.poll() is None], [], "a helper process is still running")

    def sibling_pair(self):
        """W and a sibling whose name contains W's name. Each is the sixth component of its path, so the session
        directory name that the script derives from the path is the worktree's own name: the case in which matching
        that name as a substring goes wrong. The worklist selects W by its name alone."""
        name = "w" + uuid.uuid4().hex[:8]
        w = self.add_worktree(os.path.join(self.scratch, name), "feat/" + name)
        sibling = self.add_worktree(os.path.join(self.scratch, "radar-" + name), "feat/radar-" + name)
        os.makedirs(os.path.join(w, "sub"))
        self.write_worklist_for(name, w, "feat/" + name)
        return w, sibling, name

    def test_a_process_inside_the_worktree_blocks_it_by_working_directory_and_by_command_line(self):
        w, sibling, name = self.sibling_pair()
        for label, start in (("working directory in a subdirectory", lambda: self.hold_cwd(os.path.join(w, "sub"))),
                             ("command line names a subdirectory", lambda: self.hold_naming(os.path.join(w, "sub"))),
                             ("command line names the worktree", lambda: self.hold_naming(w)),
                             ("command line names the worktree inside a quoted option",
                              lambda: self.hold_naming("--folder-uri=file://" + w + "'"))):
            with self.subTest(label):
                holder = start()
                self.assertIsNone(holder.poll(), "the helper process exited before the run")
                rc, out = self.run_script("dry")
                self.release(holder)
                self.assertEqual(rc, 0, out)
                self.assertNotIn("all gates pass", out)
                self.assertNotIn("gate lsof: none   ps: none", out)
                self.assertIn("SKIP: [r1] %s" % w, out)

    def test_a_process_in_a_sibling_whose_name_contains_the_worktree_name_does_not_block_it(self):
        w, sibling, name = self.sibling_pair()
        longer = self.add_worktree(os.path.join(self.scratch, name + "2"), "feat/%s2" % name)  # W's whole path is a prefix
        for label, start in (("command line names a file of the sibling", lambda: self.hold_naming(os.path.join(sibling, "a.txt"))),
                             ("working directory in the sibling", lambda: self.hold_cwd(sibling)),
                             ("working directory in a worktree whose path starts with W's path", lambda: self.hold_cwd(longer)),
                             ("command line names a file in that worktree", lambda: self.hold_naming(os.path.join(longer, "a.txt")))):
            with self.subTest(label):
                holder = start()
                self.assertIsNone(holder.poll(), "the helper process exited before the run")
                rc, out = self.run_script("dry")
                self.release(holder)
                self.assertEqual(rc, 0, out)
                self.assertIn("gate lsof: none   ps: none", out)
                self.assertIn("all gates pass", out)

    def test_a_process_outside_both_worktrees_blocks_nothing(self):
        w, sibling, name = self.sibling_pair()
        holders = [self.hold_cwd(self.t), self.hold_naming(self.t)]
        self.assertEqual([h.poll() for h in holders], [None, None], "a helper process exited before the run")
        rc, out = self.run_script("dry")
        self.assertEqual(rc, 0, out)
        self.assertIn("gate lsof: none   ps: none", out)
        self.assertIn("all gates pass", out)

    def test_a_command_line_that_holds_the_bare_session_directory_name_as_a_token_still_blocks(self):
        sid = self.suffix.split("/")[0]  # the sixth component of the worktree path; a session id looks like this
        for label, start in (("a separate argument", lambda: self.hold_naming("--resume", sid)),
                             ("the value of an option", lambda: self.hold_naming("--session-id=" + sid)),
                             ("a path component below the session directory", lambda: self.hold_naming("/elsewhere/" + sid + "/notes.txt"))):
            with self.subTest(label):
                holder = start()
                self.assertIsNone(holder.poll(), "the helper process exited before the run")
                rc, out = self.run_script("dry")
                self.release(holder)
                self.assertEqual(rc, 0, out)
                self.assertNotIn("all gates pass", out)
                self.assertIn(sid, out.split("gate lsof:")[1].split("\n")[0])  # the row that blocks names the session
                self.assertIn("SKIP: [r1] %s" % self.wt, out)

    def test_a_process_of_the_same_session_that_names_a_file_still_blocks_and_a_longer_name_does_not(self):
        sid = self.suffix.split("/")[0]
        sibling = self.add_worktree(self.wt + "-b", "feat/b")  # another worktree of the same session directory
        for label, start, blocked in (("command line names a file of a worktree of the same session",
                                       lambda: self.hold_naming(os.path.join(sibling, "a.txt")), True),
                                      ("command line names only longer names that contain it (AB, .old, _x, x-)",
                                       lambda: self.hold_naming("--resume", sid + "AB", sid + ".old", sid + "_x", "x-" + sid), False)):
            with self.subTest(label):
                holder = start()
                self.assertIsNone(holder.poll(), "the helper process exited before the run")
                rc, out = self.run_script("dry")
                self.release(holder)
                self.assertEqual(rc, 0, out)
                self.assertEqual("all gates pass" in out, not blocked, out)

    def test_a_path_without_a_session_directory_component_is_still_blocked_by_the_process_gate(self):
        short = self.add_worktree(os.path.join(self.t, "short"), "feat/short")  # five components: no sixth one to name a session
        self.write_worklist_for("short", short, "feat/short")
        rc, out = self.run_script("dry", {"TT_SCRATCH_PREFIX": self.t + "/"})
        self.assertEqual(rc, 0, out)
        self.assertNotIn("all gates pass", out)
        self.assertRegex(out, r"ps: +PID +PPID +COMMAND")  # the empty name matches every row, the header row first, as before

    def test_a_process_that_starts_during_the_gates_is_seen_by_the_reading_taken_just_before_removal(self):
        marker, pid_file = os.path.join(self.t, "holder.started"), os.path.join(self.t, "holder.pid")

        def kill_holder():  # the process was started by the stub, so the test does not own a Popen object for it
            try:
                with open(pid_file) as fh:
                    pid = int(fh.read().strip())
                os.kill(pid, 9)
            except (OSError, ValueError):
                return  # never started, or already gone
            deadline = time.time() + 10
            while time.time() < deadline:
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    return
                time.sleep(0.05)
            self.fail("helper process %d is still running 10 seconds after SIGKILL" % pid)
        self.addCleanup(kill_holder)
        # `git status --ignored` is the slow gate of an item. The stub starts a process with its working directory in
        # the worktree the first time that gate runs, which is after the process table was first read, and returns
        # only once `lsof` shows the process there.
        bindir = self.stub_bin("git", (
            'case "$*" in\n'
            ' *"status --porcelain=v1 --ignored"*)\n'
            '  if [ ! -e "$TT_MARK" ]; then\n'
            '   : > "$TT_MARK"\n'
            '   ( cd "$TT_WT" && exec /bin/sleep 60 ) >/dev/null 2>&1 </dev/null &\n'
            '   pid=$!; echo "$pid" > "$TT_PID"; i=0\n'
            '   while [ $i -lt 100 ]; do lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | grep -qx "n$TT_WT" && break; /bin/sleep 0.1; i=$((i+1)); done\n'
            '  fi;;\n'
            'esac\n'
            'exec %s "$@"' % shutil.which("git")))
        rc, out = self.run_script("apply", {"PATH": bindir, "TT_MARK": marker, "TT_PID": pid_file, "TT_WT": self.wt})
        self.assertTrue(os.path.exists(marker), "the stub did not start the process: " + out)
        self.assertEqual(rc, 0, out)
        self.assertTrue(os.path.isdir(self.wt), out)  # a process works in it: it must not be removed
        self.assertEqual(git(self.repo, "branch", "--list", "feat/x").strip().lstrip("+ "), "feat/x")
        self.assertIn("SKIP: [r1] %s: gate failed at apply time" % self.wt, out)
        self.assertNotIn("worktree remove %s\n[exit" % self.wt, out)

    def test_ps_or_lsof_that_fails_or_prints_nothing_at_apply_time_skips_the_item(self):
        # The first reading of the run works (the stub is the real tool), so the item passes every gate on it. The reading
        # that authorizes the removal is the second one: the stub then fails, or prints nothing, and the item is skipped.
        for tool, only_when, failure, reason in (
                ("ps", "*pid,ppid,command*", 'echo "ps: boom" >&2; exit 1', "ps unusable: exit 1"),
                ("ps", "*pid,ppid,command*", "exit 0", "ps unusable: no output"),
                ("lsof", "*", 'echo "lsof: boom" >&2; exit 1', "lsof unusable: exit 1"),
                ("lsof", "*", "exit 0", "lsof unusable: no output")):
            with self.subTest(tool=tool, failure=failure):
                counter = os.path.join(self.t, "count-" + uuid.uuid4().hex)  # counts the readings of the process table or the open-file list
                bindir = self.stub_bin(tool, (
                    'case "$*" in\n'
                    ' %s) n=0; [ -e "$TT_COUNT" ] && read -r n < "$TT_COUNT"; n=$((n+1)); echo "$n" > "$TT_COUNT"\n'
                    '  [ "$n" -lt 2 ] || { %s; };;\n'
                    'esac\n'
                    'exec %s "$@"' % (only_when, failure, shutil.which(tool))))
                rc, out = self.run_script("apply", {"PATH": bindir, "TT_COUNT": counter})
                self.assertEqual(rc, 0, out)
                self.assertNotIn("WARNING", out)  # the first reading was usable
                self.assertIn("all gates pass", out)
                self.assertIn(reason, out)
                self.assertIn("SKIP: [r1] %s: gate failed at apply time" % self.wt, out)
                self.assertTrue(os.path.isdir(self.wt), out)
                self.assertEqual(git(self.repo, "branch", "--list", "feat/x").strip().lstrip("+ "), "feat/x")
                self.assertNotIn("worktree remove %s\n[exit" % self.wt, out)

    # --- the worklist suffix ---

    def test_a_worklist_suffix_selects_a_path_only_when_it_ends_with_it_at_a_component_boundary(self):
        w, sibling, name = self.sibling_pair()
        rc, out = self.run_script("dry")  # the suffix is W's name; the sibling's path ends with it too, after a hyphen
        self.assertEqual(rc, 0, out)
        self.assertIn("[r1] %s\n" % w, out)
        self.assertNotIn("[r1] %s\n" % sibling, out)
        for suffix in (name[1:], "/" + name, name + "/"):
            with self.subTest(suffix=suffix):
                self.write_worklist_for(suffix, w, "feat/" + name)
                rc, out = self.run_script("dry")
                self.assertEqual(rc, 1, out)
                self.assertIn("found 0", out)
        a = self.add_worktree(os.path.join(self.scratch, "a" + name, "leaf-" + name), "feat/a" + name)
        self.add_worktree(os.path.join(self.scratch, "b" + name, "leaf-" + name), "feat/b" + name)
        self.write_worklist_for("leaf-" + name, a, "feat/a" + name)
        rc, out = self.run_script("dry")  # two worktrees end with /leaf-NAME: nothing is guessed
        self.assertEqual(rc, 1, out)
        self.assertIn("found 2", out)

    def test_a_backslash_in_a_worklist_suffix_is_plain_text_and_never_selects_another_path(self):
        token = "d" + uuid.uuid4().hex[:8]
        one = self.add_worktree(os.path.join(self.scratch, token, "a\\b"), "feat/one")  # one backslash
        two = self.add_worktree(os.path.join(self.scratch, token, "a\\\\b"), "feat/two")  # two backslashes
        self.write_worklist_for(token + "/a\\\\b", two, "feat/two")  # the operator means the path with two
        rc, out = self.run_script("dry")
        self.assertEqual(rc, 1, out)
        stops = [l for l in out.splitlines() if l.startswith("STOP:")]
        self.assertEqual(len(stops), 1, out)
        self.assertIn(two, stops[0])  # not `one`: awk read the two backslashes of the suffix as one escape
        self.assertNotIn(one, stops[0])
        self.assertIn("backslash", stops[0])  # such a path is refused by name, not by an accident of the later lookups
        self.assertTrue(os.path.isdir(one) and os.path.isdir(two))

    # --- what a description of the script must say (header and universal rules) ---

    def test_a_refused_branch_delete_leaves_the_branch_after_the_worktree_is_removed(self):
        with open(os.path.join(self.wt, "b.txt"), "w") as fh:
            fh.write("more\n")
        git(self.wt, "add", "-A")
        git(self.wt, "commit", "-q", "-m", "integrated elsewhere")
        git(self.repo, "push", "-q", "origin", "feat/x:main")  # origin/main holds the tip; the local main does not
        git(self.repo, "fetch", "-q", "origin")
        self.write_worklist()
        rc, out = self.run_script("apply")
        self.assertEqual(rc, 0, out)  # a partial outcome is a skip, not a run stop
        self.assertIn("all gates pass", out)
        self.assertFalse(os.path.exists(self.wt))
        self.assertNotIn(self.wt, git(self.repo, "worktree", "list"))
        self.assertIn("feat/x", git(self.repo, "branch", "--list", "feat/x"))
        self.assertIn("SKIP: [r1] branch -d feat/x refused (exit 1)", out)
        self.assertIn("=== skipped:\n - [r1] branch -d feat/x refused", out)

    def test_an_ignored_file_inside_an_allowlisted_path_is_not_examined_and_is_removed_with_the_worktree(self):
        os.makedirs(os.path.join(self.wt, "__pycache__"))
        only_copy = os.path.join(self.wt, "__pycache__", "only-copy.txt")
        with open(only_copy, "w") as fh:
            fh.write("not anywhere else\n")
        rc, out = self.run_script("apply")
        self.assertEqual(rc, 0, out)
        self.assertIn("1 entries, all '!!' allowlisted: yes", out)  # the directory is one entry; its content is not read
        self.assertFalse(os.path.exists(only_copy))
        self.assertFalse(os.path.exists(self.wt))


if __name__ == "__main__":
    unittest.main()
