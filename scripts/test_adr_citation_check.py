"""Tests of `scripts/check-adr-citation.sh`, the shared implementation of DR-11 (ADR-0026).

Each test builds a disposable Git repository with an isolated environment, runs the script from the
checkout under test against it, and never pushes, never uses the network and never touches the real
working copy. The tests follow the five criteria of the check: the final state of each pushed ref,
local drafts, no ref update or only deletions, read errors, and the documents and the exemption of DR-11.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check-adr-citation.sh"
ZERO = "0" * 40
CLEAN = "The decision is described in prose.\n"
CITING = "The decision is described in ADR-0007.\n"


class AdrCitationCheckTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="tt-adr-citation-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": tmp.name,
                    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                    "PYTHONDONTWRITEBYTECODE": "1"}
        self.git("init", "--quiet")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "user.name", "Test")
        (self.root / "scripts").mkdir()
        shutil.copy(SCRIPT, self.root / "scripts")
        (self.root / "docs").mkdir()

    def git(self, *args):
        done = subprocess.run(["git", *args], cwd=self.root, env=self.env, text=True,
                              capture_output=True, check=True)
        return done.stdout.strip()

    def write_doc(self, name, text):
        (self.root / "docs" / name).write_text(text)

    def commit(self, message="c"):
        self.git("add", "-A")
        self.git("commit", "--quiet", "-m", message)
        return self.git("rev-parse", "HEAD")

    def run_check(self, stdin_text, env=None):
        return subprocess.run(["bash", "scripts/check-adr-citation.sh"], cwd=self.root,
                              env=env or self.env, input=stdin_text, text=True, capture_output=True)

    @staticmethod
    def update(sha, remote_sha=ZERO):
        return "refs/heads/main %s refs/heads/main %s\n" % (sha, remote_sha)

    @staticmethod
    def out(done):
        return done.stdout + done.stderr

    # 1. Only the final state of each pushed ref is checked.
    def test_only_the_tip_of_each_ref_is_checked(self):
        self.write_doc("ROADMAP.md", CITING)
        old = self.commit("cites")
        self.write_doc("ROADMAP.md", CLEAN)
        tip = self.commit("clean")
        done = self.run_check(self.update(tip, old))
        self.assertEqual(done.returncode, 0, self.out(done))
        self.assertIn("OK", done.stdout)

    def test_every_updated_ref_is_checked(self):
        self.write_doc("ROADMAP.md", CLEAN)
        clean = self.commit("clean")
        self.git("checkout", "--quiet", "-b", "other")
        self.write_doc("ROADMAP.md", CITING)
        citing = self.commit("cites")
        text = ("refs/heads/main %s refs/heads/main %s\n" % (clean, ZERO)
                + "refs/heads/other %s refs/heads/other %s\n" % (citing, ZERO))
        done = self.run_check(text)
        self.assertEqual(done.returncode, 1, self.out(done))
        self.assertIn("refs/heads/other", done.stdout)

    # 2. Local drafts do not matter.
    def test_dirty_draft_does_not_block_a_clean_commit(self):
        self.write_doc("ROADMAP.md", CLEAN)
        sha = self.commit()
        self.write_doc("ROADMAP.md", CITING)  # uncommitted draft
        done = self.run_check(self.update(sha))
        self.assertEqual(done.returncode, 0, self.out(done))

    def test_a_working_copy_fix_does_not_hide_a_pushed_citation(self):
        self.write_doc("ROADMAP.md", CITING)
        sha = self.commit()
        self.write_doc("ROADMAP.md", CLEAN)  # uncommitted fix is not published
        done = self.run_check(self.update(sha))
        self.assertEqual(done.returncode, 1, self.out(done))

    # 3. No ref update, or only deletions: N/A and exit 0.
    def test_no_ref_update_or_only_deletions_is_not_applicable(self):
        self.write_doc("ROADMAP.md", CITING)
        self.commit()
        for text in ("", self.update(ZERO, "a" * 40), self.update("0" * 64, "a" * 64)):
            with self.subTest(text=text):
                done = self.run_check(text)
                self.assertEqual(done.returncode, 0, self.out(done))
                self.assertIn("N/A", done.stdout)

    def test_a_deletion_next_to_a_published_commit_still_checks_it(self):
        self.write_doc("ROADMAP.md", CITING)
        sha = self.commit()
        text = "refs/heads/gone %s refs/heads/gone %s\n" % (ZERO, "a" * 40) + self.update(sha)
        self.assertEqual(self.run_check(text).returncode, 1)

    # 4. A read error exits 2 and blocks.
    def test_malformed_input_fails_closed(self):
        for text in (" \n", "refs/heads/main\n", "a b c\n", "refs/heads/main zz refs/heads/main %s\n" % ZERO):
            with self.subTest(text=text):
                done = self.run_check(text)
                self.assertEqual(done.returncode, 2, self.out(done))

    def test_unreadable_input_fails_closed(self):
        directory = os.open(str(self.root), os.O_RDONLY)  # reading it fails
        self.addCleanup(os.close, directory)
        done = subprocess.run(["bash", "scripts/check-adr-citation.sh"], cwd=self.root,
                              env=self.env, stdin=directory, text=True, capture_output=True)
        self.assertEqual(done.returncode, 2, self.out(done))
        self.assertIn("cannot read", done.stdout)
        self.assertNotIn("N/A", done.stdout)

    def test_unknown_commit_fails_closed(self):
        done = self.run_check(self.update("b" * 40))
        self.assertEqual(done.returncode, 2, self.out(done))

    def test_unreadable_document_object_fails_closed(self):
        # `git grep` reports a missing blob on stderr but exits 1, the status of "no match".
        # Regression: a script that trusts that status lets such a push pass.
        self.write_doc("ROADMAP.md", CITING)
        sha = self.commit()
        blob = self.git("rev-parse", "HEAD:docs/ROADMAP.md")
        os.remove(self.root / ".git" / "objects" / blob[:2] / blob[2:])
        done = self.run_check(self.update(sha))
        self.assertEqual(done.returncode, 2, self.out(done))
        self.assertNotIn("OK", done.stdout)

    def test_a_git_grep_error_fails_closed(self):
        self.write_doc("ROADMAP.md", CLEAN)
        sha = self.commit()
        self.git("config", "grep.patternType", "bogus")  # makes `git grep` fail with a status above 1
        done = self.run_check(self.update(sha))
        self.assertEqual(done.returncode, 2, self.out(done))
        self.assertIn("git grep failed", done.stdout)

    def test_a_stderr_warning_alone_is_not_an_error(self):
        # The status decides, not the text on stderr: a clean tip for which Git warns still passes.
        self.write_doc("ROADMAP.md", CLEAN)
        sha = self.commit()
        wrapper = self.root / "bin"
        wrapper.mkdir()
        real = shutil.which("git", path=self.env["PATH"])
        (wrapper / "git").write_text('#!/bin/sh\necho "warning: harmless" >&2\nexec %s "$@"\n' % real)
        (wrapper / "git").chmod(0o755)
        env = dict(self.env, PATH=str(wrapper) + os.pathsep + self.env["PATH"])
        done = self.run_check(self.update(sha), env=env)
        self.assertEqual(done.returncode, 0, self.out(done))
        self.assertIn("harmless", done.stderr)

    def test_a_local_replacement_object_does_not_hide_a_pushed_citation(self):
        # `git replace` is local: the receiver sees the real commit. The script must read it too.
        self.write_doc("ROADMAP.md", CITING)
        citing = self.commit("cites")
        self.git("checkout", "--quiet", "-b", "clean", "HEAD")
        self.write_doc("ROADMAP.md", CLEAN)
        clean = self.commit("clean")
        self.git("replace", citing, clean)
        done = self.run_check(self.update(citing))
        self.assertEqual(done.returncode, 1, self.out(done))
        self.assertIn("ADR-0007", done.stdout)

    # 5. The documents and the exemption of DR-11.
    def test_a_citation_in_each_checked_document_blocks(self):
        for name in ("ARCHITECTURE.md", "ROADMAP.md", "CONSTITUTION.md"):
            with self.subTest(name=name):
                self.write_doc(name, CITING)
                sha = self.commit(name)
                done = self.run_check(self.update(sha))
                self.assertEqual(done.returncode, 1, self.out(done))
                self.assertIn("ADR-0007", done.stdout)
                self.write_doc(name, CLEAN)
                self.commit("clean " + name)

    def test_a_directory_with_the_name_of_a_document_is_not_the_document(self):
        (self.root / "docs" / "ROADMAP.md").mkdir()
        (self.root / "docs" / "ROADMAP.md" / "notes.md").write_text(CITING)
        sha = self.commit()
        done = self.run_check(self.update(sha))
        self.assertEqual(done.returncode, 0, self.out(done))
        self.assertIn("OK", done.stdout)

    def test_a_symbolic_link_with_the_name_of_a_document_is_not_the_document(self):
        (self.root / "docs" / "ROADMAP.md").symlink_to("ADR-0007-target")  # the link text is a citation
        sha = self.commit()
        done = self.run_check(self.update(sha))
        self.assertEqual(done.returncode, 0, self.out(done))

    def test_backlog_may_cite_an_adr(self):
        self.write_doc("BACKLOG.md", CITING)
        sha = self.commit()
        done = self.run_check(self.update(sha))
        self.assertEqual(done.returncode, 0, self.out(done))

    def test_other_documents_are_not_checked(self):
        self.write_doc("PROJECT.md", CITING)
        sha = self.commit()
        self.assertEqual(self.run_check(self.update(sha)).returncode, 0)

    def test_a_tip_without_the_documents_passes(self):
        (self.root / "README.md").write_text("x\n")
        sha = self.commit()
        done = self.run_check(self.update(sha))
        self.assertEqual(done.returncode, 0, self.out(done))


if __name__ == "__main__":
    unittest.main()
