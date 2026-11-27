"""`scripts/evidence.py`: the records that `run` writes and the verdict that `gate` gives (ADR-0024).

Each test builds a throwaway repository, runs the tool on it and asserts what it printed, its exit code and the
files it wrote. The suite verifies the behaviour of the tool; it does not verify that any list of commands is a
good list, or that a record cannot be forged by someone who can write the Git directory (the tool states that
limit).
"""
import ast
import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import unittest
from unittest import mock

from helpers import (EVIDENCE_PY, FLAG, GREEN, LIST_NAME, RED, ZERO40, ZERO64, RepoCase, check_lines, clean_env, py,
                     push_line)

import evidence  # noqa: E402  (helpers puts scripts/ on sys.path)

CHECK_RE = re.compile(r"^CHECK (\d+) GREEN_NOW=(yes|no) RED_BEFORE=(yes|no) runs=(\d+) red=(\d+) :: (.+)$")
RECORD_KEYS = {"schema_version", "id", "argv", "exit_code", "error", "output_sha256", "output_bytes", "env",
               "started_at", "finished_at", "commit", "tree_before", "tree_after", "fit", "unfit"}


def call_in_process(argv, **constants):
    """Run `evidence.main(argv)` in this process with module constants lowered. Returns (exit code, stdout)."""
    out = io.StringIO()
    with contextlib.ExitStack() as stack:
        stack.enter_context(mock.patch.dict(os.environ, clean_env(), clear=True))
        stack.enter_context(contextlib.redirect_stdout(out))
        for name, value in constants.items():
            stack.enter_context(mock.patch.object(evidence, name, value))
        code = evidence.main(argv)
    return code, out.getvalue()


def only(repo, tree):
    records = repo.records(tree)
    assert len(records) == 1, records
    return records[0]


def digest_files(root, skip=()):
    """path -> (size, mtime_ns, sha256) of every file under root except the paths under `skip`."""
    found = {}
    for base, dirs, files in os.walk(root):
        dirs.sort()
        for name in sorted(files):
            path = os.path.join(base, name)
            rel = os.path.relpath(path, root)
            if any(rel == s or rel.startswith(s + os.sep) for s in skip):
                continue
            stat = os.lstat(path)
            with open(path, "rb") as handle:
                found[rel] = (stat.st_size, stat.st_mtime_ns, hashlib.sha256(handle.read()).hexdigest())
    return found


# --------------------------------------------------------------------------- run: the record and the list


class RunRecordTests(RepoCase):
    def test_run_writes_one_record_per_command_with_every_field(self):
        repo = self.repo()
        repo.commit_list(GREEN, RED)
        head, tree = repo.git("rev-parse", "HEAD"), repo.tree()
        code, out, err = repo.run()
        self.assertEqual((code, err), (1, ""), out)  # the second command exits 3: red, but a fit record
        self.assertIn("RUN DONE commands=2 tree=%s" % tree, out)
        records = repo.records(tree)
        self.assertEqual(len(records), 2)
        green = next(r for r in records if r["exit_code"] == 0)
        red = next(r for r in records if r["exit_code"] == 3)
        for record in (green, red):
            self.assertEqual(set(record), RECORD_KEYS)
            self.assertEqual((record["fit"], record["unfit"], record["error"]), (True, [], None))
            self.assertEqual((record["commit"], record["tree_before"], record["tree_after"]), (head, tree, tree))
            self.assertRegex(record["started_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}Z$")
            self.assertRegex(record["finished_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}Z$")
            self.assertLessEqual(record["started_at"], record["finished_at"])
            self.assertRegex(record["env"]["id"], r"^local:[a-z0-9]+-[\w]+:py[\w.+]+:git[\w.]+$")
            host = socket.gethostname().lower()
            if len(host) >= 6:  # a short name could occur inside other words
                self.assertNotIn(host, json.dumps(record).lower())
        self.assertEqual(green["argv"], [sys.executable, "-c", "print('hello')"])
        self.assertEqual(red["argv"], [sys.executable, "-c", "import sys; print('boom'); sys.exit(3)"])
        log = repo.record_files(tree)
        for path in log:
            record = next(r for r in records if r["id"] == os.path.basename(path)[:-5])
            with open(path[:-5] + ".log", "rb") as handle:
                data = handle.read()
            self.assertEqual((record["output_bytes"], record["output_sha256"]),
                             (len(data), hashlib.sha256(data).hexdigest()))
            self.assertEqual(data, b"hello\n" if record["exit_code"] == 0 else b"boom\n")

    def test_the_tree_of_a_record_is_the_tree_git_writes_for_the_index(self):
        repo = self.repo()
        repo.commit_list(GREEN)
        repo.stage("staged.txt", "staged but not committed\n")  # the index differs from HEAD
        tree = repo.tree()
        self.assertNotEqual(tree, repo.tree("HEAD"))
        self.assertEqual(repo.run()[0], 0)
        self.assertEqual(only(repo, tree)["tree_before"], tree)
        self.assertEqual(repo.records(repo.tree("HEAD")), [])

    def test_the_index_decides_which_list_runs(self):
        repo = self.repo()
        repo.commit_list(GREEN)
        repo.write(LIST_NAME, RED + "\n")  # an unstaged edit of the list
        code, out, _ = repo.run()
        record = only(repo, repo.tree("HEAD"))
        self.assertEqual(record["argv"][-1], "print('hello')")  # the staged list, not the edited file
        self.assertEqual(record["unfit"], ["DIRTY_BEFORE", "DIRTY_AFTER"])  # the unstaged edit is still there
        self.assertEqual(code, 1)

    def test_without_a_list_in_the_index_the_run_is_inert_and_writes_nothing(self):
        repo = self.repo()
        repo.commit("no list")
        code, out, err = repo.run()
        self.assertEqual((code, err), (0, ""))
        self.assertIn("RUN INERT", out)
        self.assertFalse(os.path.exists(repo.evidence_dir()))
        repo.write(LIST_NAME, GREEN + "\n")  # in the work tree only, not staged
        code, out, _ = repo.run()
        self.assertEqual(code, 0)
        self.assertIn("RUN INERT", out)
        self.assertFalse(os.path.exists(repo.evidence_dir()))

    def test_a_list_without_a_command_is_inert(self):
        repo = self.repo()
        repo.commit_list("# nothing is required yet", "", "   ")
        code, out, _ = repo.run()
        self.assertEqual(code, 0)
        self.assertIn("holds no command", out)
        self.assertFalse(os.path.exists(repo.evidence_dir()))

    def test_comments_and_blank_lines_are_skipped_and_quotes_group_words(self):
        repo = self.repo()
        repo.commit_list("# a comment", "", GREEN, "  # indented comment")
        self.assertEqual(repo.run()[0], 0)
        self.assertEqual(len(repo.records(repo.tree("HEAD"))), 1)

    def test_a_broken_list_stops_the_run_with_exit_2_and_writes_nothing(self):
        for text in (b"python3 -c 'unterminated\n", b"''\n", b"\xff\xfe not utf-8\n", b"echo a\0b\n"):
            with self.subTest(text=text):
                repo = self.repo()
                repo.stage(LIST_NAME, text)
                repo.commit("bad list")
                code, out, _ = repo.run()
                self.assertEqual(code, 2, out)
                self.assertIn("RUN ERROR LIST_INVALID", out)
                self.assertFalse(os.path.exists(repo.evidence_dir()))

    def test_an_index_with_unmerged_entries_has_no_tree_and_nothing_runs(self):
        repo = self.repo()
        repo.commit_list(GREEN)
        repo.git("checkout", "-q", "-b", "side")
        repo.stage("README", "side\n")
        repo.commit("side")
        repo.git("checkout", "-q", "main")
        repo.stage("README", "main\n")
        repo.commit("main")
        repo.git("merge", "side", check=False)
        self.assertIn("README", repo.git("ls-files", "-u"))
        code, out, _ = repo.run()
        self.assertEqual(code, 2, out)
        self.assertIn("UNMERGED_INDEX", out)
        self.assertFalse(os.path.exists(repo.evidence_dir()))

    def test_a_list_that_is_a_symbolic_link_stops_the_run(self):
        repo = self.repo()
        os.symlink("README", repo.path(LIST_NAME))
        repo.git("add", LIST_NAME)
        repo.commit("link")
        code, out, _ = repo.run()
        self.assertEqual(code, 2, out)
        self.assertIn("RUN ERROR LIST_INVALID", out)
        self.assertIn("not a regular file", out)
        self.assertFalse(os.path.exists(repo.evidence_dir()))

    def test_a_bare_repository_cannot_run(self):
        bare = self.tempdir() / "bare.git"
        subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True, env=clean_env())
        code, out, _ = EVIDENCE_RUN(["run", "--repo", str(bare)])
        self.assertEqual(code, 2, out)
        self.assertIn("RUN ERROR", out)

    def test_the_command_runs_without_a_shell(self):
        repo = self.repo()
        repo.commit_list(py("import sys; print(sys.argv[1:])") + " '$HOME' '*' ';' '&&' '`id`'")
        self.assertEqual(repo.run()[0], 0)
        (path,) = repo.record_files(repo.tree("HEAD"))
        with open(path[:-5] + ".log", encoding="utf-8") as handle:
            self.assertEqual(handle.read().strip(), "['$HOME', '*', ';', '&&', '`id`']")

    def test_a_record_made_in_a_linked_worktree_is_found_from_the_main_one(self):
        repo = self.repo()
        repo.commit_list(GREEN)
        linked = self.tempdir() / "linked"
        repo.git("worktree", "add", "-q", "-b", "other", str(linked))
        code, out, _ = repo.evidence("run", "--repo", str(linked))
        self.assertEqual(code, 0, out)
        self.assertEqual(len(repo.records(repo.tree("HEAD"))), 1)  # in the common Git directory of the main one
        code, out, _ = repo.gate()
        self.assertEqual(code, 0, out)

    def test_run_writes_only_into_the_git_directory_evidence_folder(self):
        repo = self.repo()
        repo.commit_list(GREEN)
        before = digest_files(repo.root, skip=(os.path.join(".git", "evidence"),))
        self.assertEqual(repo.run()[0], 0)
        self.assertEqual(digest_files(repo.root, skip=(os.path.join(".git", "evidence"),)), before)
        self.assertTrue(os.path.isdir(repo.evidence_dir()))

    def test_a_command_that_makes_a_commit_does_not_make_its_record_unfit(self):
        # HEAD_CHANGED does not exist: the tree binds the record, not the commit.
        repo = self.repo()
        repo.commit_list(py("import subprocess; subprocess.run(['git', 'commit', '--allow-empty', '-q', '-m', 'x'], "
                            "check=True)"))
        old_head = repo.git("rev-parse", "HEAD")
        self.assertNotIn("HEAD_CHANGED", evidence.UNFIT_REASONS)
        self.assertEqual(repo.run()[0], 0)
        record = only(repo, repo.tree("HEAD"))
        self.assertEqual((record["fit"], record["unfit"], record["commit"]), (True, [], old_head))
        self.assertNotEqual(repo.git("rev-parse", "HEAD"), old_head)


def EVIDENCE_RUN(args):
    proc = subprocess.run([sys.executable, "-I", str(EVIDENCE_PY), *args], capture_output=True, env=clean_env(),
                          stdin=subprocess.DEVNULL, check=False)
    return proc.returncode, proc.stdout.decode("utf-8", "replace"), proc.stderr.decode("utf-8", "replace")


# --------------------------------------------------------------------------- run: records that are not fit


class UnfitRecordTests(RepoCase):
    """Each reason makes the record unfit, and the gate then ignores it although the command exited 0."""

    def assert_unfit(self, repo, reasons, exit_code=0):
        tree = repo.tree("HEAD")
        record = only(repo, tree)
        self.assertEqual((record["fit"], record["unfit"], record["exit_code"]), (False, reasons, exit_code), record)
        code, out, _ = repo.gate()
        self.assertEqual(code, 1, out)
        self.assertIn("GREEN_NOW=no", out)
        self.assertIn("runs=0", out)
        self.assertIn(reasons[0] + "=1", out)
        return record

    def test_dirty_before_an_unstaged_change_to_a_tracked_file(self):
        repo = self.repo()
        repo.commit_list(GREEN)
        repo.write("README", "edited, not staged\n")
        code, out, _ = repo.run()
        self.assertEqual(code, 1, out)
        self.assertIn("NOTE DIRTY_BEFORE: README", out)
        self.assert_unfit(repo, ["DIRTY_BEFORE", "DIRTY_AFTER"])

    def test_dirty_before_an_untracked_file_that_is_not_ignored(self):
        repo = self.repo()
        repo.commit_list(GREEN)
        repo.write("junk.txt", "untracked\n")
        repo.run()
        self.assert_unfit(repo, ["DIRTY_BEFORE", "DIRTY_AFTER"])

    def test_a_deleted_tracked_file_is_dirty(self):
        repo = self.repo()
        repo.commit_list(GREEN)
        os.unlink(repo.path("README"))
        repo.run()
        self.assert_unfit(repo, ["DIRTY_BEFORE", "DIRTY_AFTER"])

    def test_a_submodule_at_another_commit_than_the_tree_pins_is_dirty_even_if_git_is_told_to_ignore_it(self):
        # Regression: `git diff --name-only` honours `ignore = all` of .gitmodules, so the work tree could hold
        # another submodule commit than the one the recorded tree pins, and the record was fit.
        repo = self.repo()
        dep = repo.path("dep")
        os.mkdir(dep)

        def inner(*args):
            return subprocess.run(["git", "-C", dep, *args], capture_output=True, env=clean_env(),
                                  check=True).stdout.decode().strip()

        inner("init", "-q", "-b", "main")
        inner("config", "commit.gpgsign", "false")
        for value in ("pinned", "checked out"):
            with open(os.path.join(dep, "value"), "w") as handle:
                handle.write(value + "\n")
            inner("add", "value")
            inner("commit", "-q", "-m", value)
            if value == "pinned":
                pinned = inner("rev-parse", "HEAD")
        repo.git("update-index", "--add", "--cacheinfo", "160000,%s,dep" % pinned)
        repo.stage(".gitmodules", '[submodule "dep"]\n\tpath = dep\n\turl = ./dep\n\tignore = all\n')
        repo.commit_list(GREEN)
        code, out, _ = repo.run()
        self.assertEqual(code, 1, out)
        self.assertIn("NOTE DIRTY_BEFORE: dep", out)
        self.assert_unfit(repo, ["DIRTY_BEFORE", "DIRTY_AFTER"])

    def test_an_ignored_untracked_file_does_not_make_a_record_unfit(self):
        repo = self.repo()
        repo.stage(".gitignore", "ignored.txt\n")
        repo.commit_list(GREEN)
        repo.write("ignored.txt", "ignored\n")
        self.assertEqual(repo.run()[0], 0)
        self.assertEqual(only(repo, repo.tree("HEAD"))["fit"], True)

    def test_a_staged_change_does_not_make_a_record_unfit(self):
        repo = self.repo()
        repo.commit_list(GREEN)
        repo.stage("staged.txt", "x\n")
        self.assertEqual(repo.run()[0], 0)
        self.assertEqual(only(repo, repo.tree())["fit"], True)

    def test_dirty_after_a_command_that_leaves_an_untracked_file(self):
        repo = self.repo()
        repo.commit_list(py("open('new.txt', 'w').write('x')"))
        code, out, _ = repo.run()
        self.assertEqual(code, 1, out)
        self.assertIn("NOTE DIRTY_AFTER: new.txt", out)
        self.assert_unfit(repo, ["DIRTY_AFTER"])

    def test_dirty_after_a_command_that_edits_a_tracked_file(self):
        repo = self.repo()
        repo.commit_list(py("open('README', 'a').write('more')"))
        repo.run()
        self.assert_unfit(repo, ["DIRTY_AFTER"])

    def test_the_second_command_is_dirty_before_when_the_first_left_a_file(self):
        repo = self.repo()
        repo.commit_list(py("open('new.txt', 'w').write('x')"), GREEN)
        repo.run()
        by_command = {r["argv"][-1]: r for r in repo.records(repo.tree("HEAD"))}
        self.assertEqual(by_command["open('new.txt', 'w').write('x')"]["unfit"], ["DIRTY_AFTER"])
        self.assertEqual(by_command["print('hello')"]["unfit"], ["DIRTY_BEFORE", "DIRTY_AFTER"])

    def test_tree_changed_when_a_command_stages_a_change(self):
        repo = self.repo()
        repo.commit_list(py("import subprocess; open('added.txt', 'w').write('x'); "
                            "subprocess.run(['git', 'add', 'added.txt'], check=True)"))
        head_tree = repo.tree("HEAD")
        code, out, _ = repo.run()
        self.assertEqual(code, 1, out)
        record = self.assert_unfit(repo, ["TREE_CHANGED"])
        self.assertEqual(record["tree_before"], head_tree)
        self.assertEqual(record["tree_after"], repo.tree())
        self.assertNotEqual(record["tree_after"], head_tree)

    def test_no_exit_when_the_program_does_not_exist(self):
        repo = self.repo()
        repo.commit_list("no-such-program-for-the-evidence-test --flag")
        code, out, _ = repo.run()
        self.assertEqual(code, 1, out)
        record = self.assert_unfit(repo, ["NO_EXIT"], exit_code=None)
        self.assertIn("FileNotFoundError", record["error"])

    @unittest.skipIf(os.name != "posix", "needs POSIX signals")
    def test_no_exit_when_a_signal_ends_the_command(self):
        repo = self.repo()
        repo.commit_list(py("import os, signal; os.kill(os.getpid(), signal.SIGKILL)"))
        repo.run()
        record = self.assert_unfit(repo, ["NO_EXIT"], exit_code=None)
        self.assertEqual(record["error"], "ended by signal %d" % signal.SIGKILL)

    def test_truncated_when_the_output_goes_over_the_limit(self):
        repo = self.repo()
        repo.commit_list(py("import sys; sys.stdout.write('x' * 1000000)"))
        code, out = call_in_process(["run", "--repo", repo.root], MAX_OUTPUT_BYTES=100)
        self.assertEqual(code, 1, out)
        record = self.assert_unfit(repo, ["TRUNCATED"])
        self.assertEqual(record["output_bytes"], 100)
        with open(repo.record_files(repo.tree("HEAD"))[0][:-5] + ".log", "rb") as handle:
            data = handle.read()
        self.assertEqual((len(data), hashlib.sha256(data).hexdigest()), (100, record["output_sha256"]))

    def test_output_that_exactly_fills_the_limit_is_not_truncated(self):
        repo = self.repo()
        repo.commit_list(py("import sys; sys.stdout.write('x' * 100)"))
        code, out = call_in_process(["run", "--repo", repo.root], MAX_OUTPUT_BYTES=100)
        self.assertEqual(code, 0, out)
        self.assertEqual(only(repo, repo.tree("HEAD"))["unfit"], [])

    def test_several_reasons_are_all_recorded_in_a_fixed_order(self):
        repo = self.repo()
        repo.commit_list("no-such-program-for-the-evidence-test")
        repo.write("junk.txt", "x")
        repo.run()
        self.assertEqual(only(repo, repo.tree("HEAD"))["unfit"], ["DIRTY_BEFORE", "DIRTY_AFTER", "NO_EXIT"])

    def test_a_red_command_on_a_clean_tree_is_a_fit_record(self):
        repo = self.repo()
        repo.commit_list(RED)
        self.assertEqual(repo.run()[0], 1)
        record = only(repo, repo.tree("HEAD"))
        self.assertEqual((record["fit"], record["unfit"], record["exit_code"]), (True, [], 3))


# --------------------------------------------------------------------------- the command line


class CommandLineTests(RepoCase):
    def test_no_option_creates_a_record_without_running_a_listed_command(self):
        for args in (["run", "--exit-code", "0"], ["run", "--", "true"], ["run", "true"], ["run", "--command", "true"],
                     ["gate", "--exit-code", "0"], ["bogus"], [], ["gate", "--commit", "HEAD", "--push-stdin"]):
            with self.subTest(args=args):
                repo = self.repo()
                repo.commit_list(GREEN)
                code, out, err = repo.evidence(*args)
                self.assertEqual(code, 2, (out, err))
                self.assertFalse(os.path.exists(repo.evidence_dir()))
        code, out, _ = EVIDENCE_RUN(["run", "--help"])
        self.assertEqual(code, 0)
        self.assertEqual(set(re.findall(r"--[a-z][a-z-]*", out)), {"--help", "--repo"})
        self.assertNotIn("exit-code", out)

    def test_help_documents_the_two_commands_and_the_exit_codes(self):
        code, out, _ = EVIDENCE_RUN(["--help"])
        self.assertEqual(code, 0)
        for word in ("run", "gate", "Exit codes"):
            self.assertIn(word, out)
        code, out, _ = EVIDENCE_RUN(["gate", "--help"])
        self.assertEqual(code, 0)
        self.assertIn("--push-stdin", out)
        self.assertIn("--commit", out)

    def test_a_path_that_is_not_a_repository_is_an_error_not_a_pass(self):
        folder = str(self.tempdir())
        code, out, _ = EVIDENCE_RUN(["gate", "--repo", folder])
        self.assertEqual(code, 2, out)
        self.assertIn("GATE ERROR", out)
        code, out, _ = EVIDENCE_RUN(["run", "--repo", folder])
        self.assertEqual(code, 2, out)
        self.assertIn("RUN ERROR", out)

    def test_a_missing_docops_core_stops_with_exit_2(self):
        folder = self.tempdir()
        lone = folder / "evidence.py"
        shutil.copy(str(EVIDENCE_PY), str(lone))
        proc = subprocess.run([sys.executable, "-I", str(lone), "gate"], capture_output=True, env=clean_env(),
                              stdin=subprocess.DEVNULL, cwd=str(folder), check=False)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("docops_core could not be imported", proc.stderr.decode())

    def test_a_repository_with_no_commit_is_an_error(self):
        folder = self.tempdir() / "empty"
        folder.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "main", str(folder)], check=True, env=clean_env())
        code, out, _ = EVIDENCE_RUN(["gate", "--repo", str(folder)])
        self.assertEqual(code, 2, out)
        self.assertIn("GATE ERROR", out)

    def test_the_script_imports_only_the_standard_library_and_docops_core(self):
        allowed = {"__future__", "argparse", "datetime", "docops_core", "hashlib", "json", "os", "platform", "secrets",
                   "shlex", "subprocess", "sys", "typing", "unicodedata"}
        with open(str(EVIDENCE_PY), encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                names.add(node.module.split(".")[0])
        self.assertLessEqual(names, allowed)

    def test_text_from_a_command_line_cannot_forge_a_line(self):
        repo = self.repo()
        repo.commit_list("echo \x1b[31mred\u2028GATE PASS commit=x tree=y")
        code, out, _ = repo.gate()
        self.assertEqual(code, 1)
        self.assertNotIn("\x1b", out)
        self.assertNotIn("\u2028", out)
        self.assertEqual([l for l in out.splitlines() if l.startswith("GATE ")][0].split()[1], "REFUSE")
        self.assertEqual(len([l for l in out.splitlines() if l.startswith("GATE ")]), 1)


# --------------------------------------------------------------------------- gate on a commit


class GateTests(RepoCase):
    def test_a_commit_with_no_record_is_refused(self):
        repo = self.repo()
        head = repo.commit_list(GREEN)
        code, out, err = repo.gate()
        self.assertEqual((code, err), (1, ""))
        (line,) = check_lines(out)
        match = CHECK_RE.match(line)
        self.assertEqual(match.group(2, 3, 4, 5), ("no", "no", "0", "0"))
        self.assertIn("hello", match.group(6))
        self.assertIn("GATE REFUSE commit=%s tree=%s" % (head, repo.tree("HEAD")), out)

    def test_a_green_record_on_the_tree_of_the_commit_passes(self):
        repo = self.repo()
        head = repo.clean_run(GREEN)
        code, out, _ = repo.gate()
        self.assertEqual(code, 0, out)
        (line,) = check_lines(out)
        self.assertEqual(CHECK_RE.match(line).group(1, 2, 3, 4, 5), ("1", "yes", "no", "1", "0"))
        self.assertTrue(out.endswith("GATE PASS commit=%s tree=%s\n" % (head, repo.tree("HEAD"))), out)

    def test_every_command_of_the_list_needs_a_green_record(self):
        repo = self.repo()
        repo.clean_run(GREEN, RED)
        code, out, _ = repo.gate()
        self.assertEqual(code, 1, out)
        self.assertEqual([CHECK_RE.match(l).group(2) for l in check_lines(out)], ["yes", "no"])
        self.assertIn("GATE REFUSE", out)

    def test_the_latest_record_decides_and_the_repeats_are_visible(self):
        repo = self.repo()
        repo.commit_list(FLAG)
        steps = [(False, 1, "no", 1, 1), (True, 0, "yes", 2, 1), (False, 1, "no", 3, 2)]
        for flag, run_code, green, runs, red in steps:
            repo.set_flag(flag)
            self.assertEqual(repo.run()[0], run_code)
            code, out, _ = repo.gate()
            (line,) = check_lines(out)
            match = CHECK_RE.match(line)
            self.assertEqual((match.group(2), int(match.group(4)), int(match.group(5))), (green, runs, red), out)
            self.assertEqual(code, 0 if green == "yes" else 1)

    def test_a_green_record_on_another_tree_does_not_count(self):
        repo = self.repo()
        repo.clean_run(GREEN)
        repo.stage("more.txt", "a change of the tree\n")
        repo.commit("change")
        code, out, _ = repo.gate()
        self.assertEqual(code, 1, out)
        self.assertIn("GREEN_NOW=no", out)
        self.assertIn("runs=0", out)

    def test_a_commit_with_the_same_tree_uses_the_record_of_the_tree(self):
        repo = self.repo()
        repo.clean_run(GREEN)
        repo.commit("an empty commit: same tree")
        self.assertEqual(repo.gate()[0], 0)

    def test_a_changed_log_makes_the_record_unusable(self):
        repo = self.repo()
        repo.clean_run(GREEN)
        log = repo.record_files(repo.tree("HEAD"))[0][:-5] + ".log"
        with open(log, "ab") as handle:
            handle.write(b"edited\n")
        code, out, _ = repo.gate()
        self.assertEqual(code, 1, out)
        self.assertIn("GREEN_NOW=no", out)
        self.assertIn("LOG_MISMATCH=1", out)

    def test_a_missing_log_makes_the_record_unusable(self):
        repo = self.repo()
        repo.clean_run(GREEN)
        os.unlink(repo.record_files(repo.tree("HEAD"))[0][:-5] + ".log")
        code, out, _ = repo.gate()
        self.assertEqual(code, 1, out)
        self.assertIn("LOG_MISMATCH=1", out)

    def test_a_record_for_another_command_than_the_list_line_does_not_count(self):
        repo = self.repo()
        repo.clean_run(GREEN)
        tree = repo.tree("HEAD")
        # Same tree, same fit record, but it names another command than the list line.
        repo.rewrite_record(repo.record_files(tree)[0], argv=[sys.executable, "-c", "print('another')"])
        code, out, _ = repo.gate()
        self.assertEqual(code, 1, out)
        self.assertIn("GREEN_NOW=no", out)
        self.assertIn("runs=0", out)

    def test_a_record_stays_with_the_commit_whose_list_line_it_ran(self):
        repo = self.repo()
        repo.clean_run(GREEN)
        repo.commit_list(GREEN + " --extra", message="the list changes")
        code, out, _ = repo.gate()
        self.assertEqual(code, 1, out)
        self.assertIn("runs=0", out)
        # the earlier commit is still covered by its own record
        self.assertEqual(repo.gate("--commit", "HEAD~1")[0], 0)

    def test_a_record_that_was_edited_to_the_wrong_shape_is_ignored(self):
        for change in ({"exit_code": "0"}, {"exit_code": False}, {"exit_code": None}, {"fit": "yes"}, {"argv": []},
                       {"tree_after": "0" * 40}, {"output_bytes": "3"}, {"schema_version": 2}, {"schema_version": True},
                       {"finished_at": "not-a-timestamp"}, {"finished_at": "2026-1-5T1:2:3.000000Z"}):
            with self.subTest(change=change):
                repo = self.repo()
                repo.clean_run(GREEN)
                repo.rewrite_record(repo.record_files(repo.tree("HEAD"))[0], **change)
                code, out, _ = repo.gate()
                self.assertEqual(code, 1, out)
                self.assertIn("runs=0", out)

    def test_a_record_that_is_not_json_is_ignored_and_never_a_pass(self):
        repo = self.repo()
        repo.clean_run(GREEN)
        os.unlink(repo.record_files(repo.tree("HEAD"))[0])
        with open(os.path.join(repo.evidence_dir(repo.tree("HEAD")), "garbage.json"), "wb") as handle:
            handle.write(b"{not json")
        code, out, _ = repo.gate()
        self.assertEqual(code, 1, out)
        self.assertIn("BAD_RECORD=1", out)

    def test_a_record_nested_too_deeply_for_the_json_parser_is_ignored_not_a_crash(self):
        # Regression: json.loads raised RecursionError, which escaped as an internal error with no GATE line.
        repo = self.repo()
        repo.clean_run(GREEN)
        os.unlink(repo.record_files(repo.tree("HEAD"))[0])
        with open(os.path.join(repo.evidence_dir(repo.tree("HEAD")), "deep.json"), "wb") as handle:
            handle.write(b"[" * 200000)
        code, out, err = repo.gate()
        self.assertEqual((code, err), (1, ""), out)
        self.assertIn("BAD_RECORD=1", out)
        self.assertIn("GATE REFUSE", out)

    def test_an_unreadable_record_entry_is_exit_2_with_a_gate_line(self):
        repo = self.repo()
        repo.clean_run(GREEN)
        os.mkdir(os.path.join(repo.evidence_dir(repo.tree("HEAD")), "a-directory.json"))
        code, out, _ = repo.gate()
        self.assertEqual(code, 2, out)
        self.assertIn("REASON IO_ERROR", out)
        self.assertIn("GATE ERROR commit=-", out)

    def test_a_record_copied_to_the_directory_of_another_tree_is_ignored(self):
        repo = self.repo()
        repo.clean_run(GREEN)
        first_tree = repo.tree("HEAD")
        repo.stage("more.txt", "x\n")
        repo.commit("change")
        target = repo.evidence_dir(repo.tree("HEAD"))
        os.makedirs(target)
        for path in repo.record_files(first_tree):
            for suffix in (".json", ".log"):
                shutil.copy(path[:-5] + suffix, target)
        code, out, _ = repo.gate()
        self.assertEqual(code, 1, out)
        self.assertIn("runs=0", out)
        self.assertIn("BAD_RECORD=1", out)

    def test_the_list_is_read_from_the_commit_not_from_the_work_tree(self):
        repo = self.repo()
        repo.clean_run(GREEN)
        repo.write(LIST_NAME, RED + "\n")  # an unstaged edit: the gate must not read it
        code, out, _ = repo.gate()
        self.assertEqual(code, 0, out)

    def test_another_commit_can_be_named(self):
        repo = self.repo()
        first = repo.clean_run(GREEN)
        repo.stage("more.txt", "x\n")
        repo.commit("change")
        code, out, _ = repo.gate("--commit", first)
        self.assertEqual(code, 0, out)
        self.assertIn("commit=%s" % first, out)
        code, out, _ = repo.gate("--commit", "no-such-revision")
        self.assertEqual(code, 2, out)
        self.assertIn("GATE ERROR", out)

    def test_a_commit_without_a_list_is_inert(self):
        repo = self.repo()
        repo.commit("no list")
        code, out, _ = repo.gate()
        self.assertEqual(code, 0, out)
        self.assertIn("GATE INERT commit=", out)
        self.assertEqual(check_lines(out), [])

    def test_a_list_without_a_command_is_inert(self):
        repo = self.repo()
        repo.commit_list("# nothing")
        code, out, _ = repo.gate()
        self.assertEqual(code, 0, out)
        self.assertIn("GATE INERT", out)

    def test_a_broken_list_is_exit_2_and_never_a_pass(self):
        for text in (b"echo 'unterminated\n", b"''\n", b"\xff\xfe\n", b"a\0b\n"):
            with self.subTest(text=text):
                repo = self.repo()
                repo.stage(LIST_NAME, text)
                repo.commit("bad list")
                code, out, _ = repo.gate()
                self.assertEqual(code, 2, out)
                self.assertIn("REASON LIST_INVALID", out)
                self.assertIn("GATE ERROR commit=", out)

    def test_a_list_that_is_a_symbolic_link_is_exit_2(self):
        repo = self.repo()
        os.symlink("README", repo.path(LIST_NAME))
        repo.git("add", LIST_NAME)
        repo.commit("link")
        code, out, _ = repo.gate()
        self.assertEqual(code, 2, out)
        self.assertIn("not a regular file", out)

    def test_the_gate_writes_nothing(self):
        repo = self.repo()
        repo.clean_run(GREEN)
        before = digest_files(repo.root)
        self.assertEqual(repo.gate()[0], 0)
        self.assertEqual(repo.gate("--push-stdin", stdin=push_line("refs/heads/main", repo.git("rev-parse", "HEAD"),
                                                                     "refs/heads/main", ZERO40))[0], 0)
        self.assertEqual(digest_files(repo.root), before)

    def test_a_sha256_repository_round_trip(self):
        repo = self.repo("sha256")
        head = repo.clean_run(GREEN)
        self.assertEqual(len(head), 64)
        code, out, _ = repo.gate()
        self.assertEqual(code, 0, out)
        line = push_line("refs/heads/main", head, "refs/heads/main", ZERO64)
        code, out, _ = repo.gate("--push-stdin", stdin=line)
        self.assertEqual(code, 0, out)
        self.assertIn("LIST=new", out)


# --------------------------------------------------------------------------- RED_BEFORE


class RedBeforeTests(RepoCase):
    def red_then_green(self, repo):
        """A red record on tree A; a later commit with tree B and a green record. Returns the HEAD of B."""
        repo.set_flag(False)
        repo.clean_run(FLAG)
        repo.stage("feature.txt", "the fix\n")
        head = repo.commit("fix")
        repo.set_flag(True)
        self.assertEqual(repo.run()[0], 0)
        return head

    def test_a_fit_red_record_on_the_tree_of_an_ancestor_is_red_before(self):
        repo = self.repo()
        self.red_then_green(repo)
        code, out, _ = repo.gate()
        self.assertEqual(code, 0, out)
        (line,) = check_lines(out)
        self.assertEqual(CHECK_RE.match(line).group(2, 3), ("yes", "yes"))

    def test_without_an_earlier_red_record_it_is_no(self):
        repo = self.repo()
        repo.clean_run(GREEN)
        (line,) = check_lines(repo.gate()[1])
        self.assertEqual(CHECK_RE.match(line).group(3), "no")

    def test_a_green_earlier_record_is_not_red_before(self):
        repo = self.repo()
        repo.set_flag(True)
        repo.clean_run(FLAG)
        repo.stage("feature.txt", "x\n")
        repo.commit("change")
        self.assertEqual(repo.run()[0], 0)
        (line,) = check_lines(repo.gate()[1])
        self.assertEqual(CHECK_RE.match(line).group(2, 3), ("yes", "no"))

    def test_red_before_does_not_change_the_exit_code(self):
        repo = self.repo()
        self.red_then_green(repo)
        self.assertEqual(repo.gate()[0], 0)  # red before, green now: pass
        repo.set_flag(False)
        self.assertEqual(repo.run()[0], 1)  # red before, and red now as the latest record
        code, out, _ = repo.gate()
        self.assertEqual(code, 1, out)
        self.assertEqual(CHECK_RE.match(check_lines(out)[0]).group(2, 3), ("no", "yes"))

    def test_a_red_record_on_the_same_tree_is_not_before(self):
        repo = self.repo()
        repo.set_flag(False)
        repo.clean_run(FLAG)
        repo.commit("an empty commit: same tree")
        code, out, _ = repo.gate()
        self.assertEqual(code, 1, out)
        match = CHECK_RE.match(check_lines(out)[0])
        self.assertEqual((match.group(2), match.group(3), match.group(5)), ("no", "no", "1"))

    def test_an_unfit_red_record_on_an_ancestor_does_not_count(self):
        repo = self.repo()
        repo.set_flag(False)
        repo.commit_list(FLAG)
        repo.write("junk.txt", "dirty")
        repo.run()
        self.assertEqual(only(repo, repo.tree("HEAD"))["fit"], False)
        os.unlink(repo.path("junk.txt"))
        repo.stage("feature.txt", "x\n")
        repo.commit("change")
        repo.set_flag(True)
        repo.run()
        self.assertEqual(CHECK_RE.match(check_lines(repo.gate()[1])[0]).group(2, 3), ("yes", "no"))

    def test_the_search_stops_at_the_depth_limit(self):
        repo = self.repo()
        repo.set_flag(False)
        repo.clean_run(FLAG)  # tree A: red
        for name in ("b", "c", "d"):
            repo.stage(name + ".txt", name)
            repo.commit(name)
        repo.set_flag(True)
        repo.run()
        self.assertEqual(CHECK_RE.match(check_lines(repo.gate()[1])[0]).group(3), "yes")
        code, out = call_in_process(["gate", "--repo", repo.root], RED_BEFORE_DEPTH=3)  # d, c, b: A is out of reach
        self.assertEqual(code, 0, out)
        self.assertEqual(CHECK_RE.match(check_lines(out)[0]).group(2, 3), ("yes", "no"))


# --------------------------------------------------------------------------- gate on a push


class PushGateTests(RepoCase):
    def pushed(self, repo, commit, ref="refs/heads/work", remote_ref=None, remote_oid=ZERO40):
        return push_line(ref, commit, remote_ref or ref, remote_oid)

    def test_empty_input_is_inert(self):
        repo = self.repo()
        repo.clean_run(GREEN)
        code, out, _ = repo.gate("--push-stdin", stdin=b"")
        self.assertEqual(code, 0, out)
        self.assertIn("PUSH INERT refs=0", out)
        code, out, _ = repo.gate("--push-stdin", stdin=b"\n\n")
        self.assertEqual((code, "PUSH INERT refs=0" in out), (0, True))

    def test_one_ref_with_a_green_record_passes_and_prints_the_list_state(self):
        repo = self.repo()
        head = repo.clean_run(GREEN)
        code, out, _ = repo.gate("--push-stdin", stdin=self.pushed(repo, head))
        self.assertEqual(code, 0, out)
        self.assertIn("LIST=new", out)  # a new branch and no refs/remotes/origin/main
        self.assertIn("GATE PASS commit=%s" % head, out)
        self.assertIn("PUSH PASS refs=1 evaluated=1 skipped=0", out)

    def test_one_refusing_ref_refuses_the_whole_push(self):
        repo = self.repo()
        good = repo.clean_run(GREEN)
        repo.stage("more.txt", "x\n")
        bad = repo.commit("no record for this tree")
        stdin = self.pushed(repo, good, "refs/heads/a") + self.pushed(repo, bad, "refs/heads/b")
        code, out, _ = repo.gate("--push-stdin", stdin=stdin)
        self.assertEqual(code, 1, out)
        self.assertIn("GATE PASS commit=%s" % good, out)
        self.assertIn("GATE REFUSE commit=%s" % bad, out)
        self.assertIn("PUSH REFUSE refs=2", out)

    def test_an_error_wins_over_a_refusal(self):
        repo = self.repo()
        repo.commit_list(GREEN)
        head = repo.git("rev-parse", "HEAD")  # no record: REFUSE
        stdin = self.pushed(repo, head) + b"this is not an update line\n"
        code, out, _ = repo.gate("--push-stdin", stdin=stdin)
        self.assertEqual(code, 2, out)
        self.assertIn("INVALID_PUSH_UPDATE", out)
        self.assertIn("PUSH ERROR", out)

    def test_a_malformed_object_name_is_an_error(self):
        repo = self.repo()
        repo.clean_run(GREEN)
        for line in (b"refs/heads/x nothex refs/heads/x " + ZERO40.encode() + b"\n",
                     b"refs/heads/x " + b"a" * 40 + b" refs/heads/x short\n", b"one two three\n"):
            with self.subTest(line=line):
                code, out, _ = repo.gate("--push-stdin", stdin=line)
                self.assertEqual(code, 2, out)

    def test_a_deleted_ref_is_skipped_with_either_zero_length(self):
        repo = self.repo()
        head = repo.commit_list(GREEN)
        for zero in (ZERO40, ZERO64):
            with self.subTest(zero=len(zero)):
                code, out, _ = repo.gate("--push-stdin", stdin=push_line("(delete)", zero, "refs/heads/old", head))
                self.assertEqual(code, 0, out)
                self.assertIn("PUSH INERT refs=1 evaluated=0 skipped=1", out)

    def test_a_deletion_beside_a_passing_ref_does_not_change_the_result(self):
        repo = self.repo()
        head = repo.clean_run(GREEN)
        stdin = self.pushed(repo, head) + push_line("(delete)", ZERO40, "refs/heads/old", head)
        code, out, _ = repo.gate("--push-stdin", stdin=stdin)
        self.assertEqual(code, 0, out)
        self.assertIn("PUSH PASS refs=2 evaluated=1 skipped=1", out)

    def test_a_tag_destination_is_skipped_with_a_note_and_never_expanded(self):
        repo = self.repo()
        head = repo.commit_list(GREEN)  # no record: a check would refuse
        repo.git("tag", "-a", "-m", "annotated", "v1")
        tag_object = repo.git("rev-parse", "v1")
        self.assertNotEqual(tag_object, head)
        for oid in (head, tag_object):
            with self.subTest(oid=oid == tag_object):
                code, out, _ = repo.gate("--push-stdin", stdin=push_line("refs/tags/v1", oid, "refs/tags/v1", ZERO40))
                self.assertEqual(code, 0, out)
                self.assertIn("NOTE refs/tags/*", out)
                self.assertIn("PUSH INERT refs=1 evaluated=0 skipped=1", out)
                self.assertEqual(check_lines(out), [])

    def test_a_new_branch_is_checked_at_its_tip(self):
        repo = self.repo()
        head = repo.commit_list(GREEN)  # no record
        code, out, _ = repo.gate("--push-stdin", stdin=self.pushed(repo, head))
        self.assertEqual(code, 1, out)
        self.assertIn("GATE REFUSE commit=%s" % head, out)

    def test_an_object_that_is_not_a_commit_is_exit_2(self):
        repo = self.repo()
        repo.commit_list(GREEN)
        blob = repo.git("rev-parse", "HEAD:README")
        tree = repo.tree("HEAD")
        for oid in (blob, tree):
            with self.subTest(kind="blob" if oid == blob else "tree"):
                code, out, _ = repo.gate("--push-stdin", stdin=self.pushed(repo, oid))
                self.assertEqual(code, 2, out)
                self.assertIn("PUSH ERROR", out)

    def test_a_repeated_object_name_is_checked_once(self):
        repo = self.repo()
        head = repo.clean_run(GREEN)
        stdin = self.pushed(repo, head, "refs/heads/a") + self.pushed(repo, head, "refs/heads/b")
        code, out, _ = repo.gate("--push-stdin", stdin=stdin)
        self.assertEqual(code, 0, out)
        self.assertEqual(len(check_lines(out)), 1)
        self.assertEqual(out.count("GATE PASS"), 1)
        self.assertIn("counted once", out)
        self.assertIn("PUSH PASS refs=2 evaluated=2", out)

    def test_a_repeated_object_name_still_gets_its_own_list_check(self):
        repo = self.repo()
        remote = repo.commit_list(GREEN, message="remote")
        repo.git("rm", "-q", "-f", LIST_NAME)
        removed = repo.commit("list removed")
        stdin = self.pushed(repo, removed, "refs/heads/a", remote_oid=ZERO40) + \
            self.pushed(repo, removed, "refs/heads/b", remote_oid=remote)
        code, out, _ = repo.gate("--push-stdin", stdin=stdin)
        self.assertEqual(code, 1, out)  # only the second ref has the list at its remote tip
        self.assertEqual(out.count("LIST_REMOVED"), 1)
        self.assertIn("LIST=same", out)  # the first: no list at the pushed tip, none at a baseline

    # --- the list at the remote tip against the list at the pushed tip

    def test_list_same(self):
        repo = self.repo()
        remote = repo.commit_list(GREEN, message="remote")
        repo.stage("more.txt", "x\n")
        repo.commit("pushed")
        self.assertEqual(repo.run()[0], 0)
        code, out, _ = repo.gate("--push-stdin", stdin=self.pushed(repo, repo.git("rev-parse", "HEAD"),
                                                                    "refs/heads/main", remote_oid=remote))
        self.assertEqual(code, 0, out)
        self.assertIn("LIST=same", out)

    def test_list_changed_does_not_change_the_exit_code(self):
        repo = self.repo()
        remote = repo.commit_list(GREEN, message="remote")
        pushed = repo.clean_run(GREEN, py("print(2)"), message="the list grows")
        code, out, _ = repo.gate("--push-stdin", stdin=self.pushed(repo, pushed, "refs/heads/main",
                                                                    remote_oid=remote))
        self.assertEqual(code, 0, out)
        self.assertIn("LIST=changed", out)
        self.assertNotIn("LIST_REMOVED", out)
        self.assertIn("PUSH PASS", out)

    def test_list_new(self):
        repo = self.repo()
        remote = repo.commit("remote without a list")
        pushed = repo.clean_run(GREEN, message="the list appears")
        code, out, _ = repo.gate("--push-stdin", stdin=self.pushed(repo, pushed, "refs/heads/main",
                                                                    remote_oid=remote))
        self.assertEqual(code, 0, out)
        self.assertIn("LIST=new", out)

    def test_list_removed_is_refused_with_its_reason(self):
        repo = self.repo()
        remote = repo.commit_list(GREEN, message="remote")
        repo.git("rm", "-q", "-f", LIST_NAME)
        pushed = repo.commit("the list is removed")
        code, out, _ = repo.gate("--push-stdin", stdin=self.pushed(repo, pushed, "refs/heads/main",
                                                                    remote_oid=remote))
        self.assertEqual(code, 1, out)
        self.assertIn("LIST=changed", out)
        self.assertIn("REASON LIST_REMOVED", out)
        self.assertIn("GATE REFUSE commit=%s" % pushed, out)
        self.assertIn("PUSH REFUSE", out)
        self.assertEqual(repo.gate("--commit", pushed)[0], 0)  # on its own, a commit without a list is inert

    def test_a_new_branch_is_compared_with_origin_main(self):
        repo = self.repo()
        remote = repo.commit_list(GREEN, message="origin/main")
        repo.git("update-ref", "refs/remotes/origin/main", remote)
        repo.git("rm", "-q", "-f", LIST_NAME)
        pushed = repo.commit("the list is removed on a new branch")
        code, out, _ = repo.gate("--push-stdin", stdin=self.pushed(repo, pushed, "refs/heads/feature"))
        self.assertEqual(code, 1, out)
        self.assertIn("REASON LIST_REMOVED", out)
        # with a list in the pushed tree the same baseline gives new/same/changed, never a refusal by itself
        kept = repo.commit_list(GREEN, message="the list is back")
        self.assertEqual(repo.run()[0], 0)
        code, out, _ = repo.gate("--push-stdin", stdin=self.pushed(repo, kept, "refs/heads/feature"))
        self.assertEqual(code, 0, out)
        self.assertIn("LIST=same", out)

    def test_a_remote_tip_that_the_clone_does_not_hold_is_an_error(self):
        repo = self.repo()
        head = repo.clean_run(GREEN)
        code, out, _ = repo.gate("--push-stdin", stdin=self.pushed(repo, head, "refs/heads/main",
                                                                    remote_oid="1" * 40))
        self.assertEqual(code, 2, out)
        self.assertIn("REMOTE_TIP_UNAVAILABLE", out)
        self.assertIn("PUSH ERROR", out)

    def test_an_invalid_list_at_the_pushed_tip_is_an_error(self):
        repo = self.repo()
        repo.stage(LIST_NAME, b"echo 'oops\n")
        head = repo.commit("bad list")
        code, out, _ = repo.gate("--push-stdin", stdin=self.pushed(repo, head))
        self.assertEqual(code, 2, out)
        self.assertIn("LIST_INVALID", out)


if __name__ == "__main__":
    unittest.main()
