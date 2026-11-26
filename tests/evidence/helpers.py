"""Fixtures for the evidence tests (standard library only).

Every repository here is a throwaway directory with an isolated Git environment (no user or system
configuration, no hooks, no signing, no network). The real checkout is never touched: the tests run
`scripts/evidence.py` against the throwaway repositories, as a subprocess for the command-line contract and
in-process only where a module constant has to be lowered.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = REPO_ROOT / "scripts"
EVIDENCE_PY = SCRIPTS_DIR / "evidence.py"

sys.dont_write_bytecode = True
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

# Reuse the DocOps fixtures (GitFixture, clean_env, tree_digest): the evidence tool reads Git through the same
# module, and these fixtures already isolate the Git environment.
_spec = importlib.util.spec_from_file_location("docops_test_helpers", REPO_ROOT / "tests" / "docops" / "helpers.py")
docops_helpers = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(docops_helpers)
GitFixture = docops_helpers.GitFixture
clean_env = docops_helpers.clean_env
tree_digest = docops_helpers.tree_digest

LIST_NAME = ".evidence-checks"
ZERO40 = "0" * 40
ZERO64 = "0" * 64


def py(code: str) -> str:
    """A list line that runs `code` with the interpreter that runs the tests."""
    return "%s -c %s" % (shlex.quote(sys.executable), shlex.quote(code))


GREEN = py("print('hello')")
RED = py("import sys; print('boom'); sys.exit(3)")
# Green while `.git/flag` exists, red otherwise: the result depends on something outside the tree, so the same
# command can be recorded as red and as green on one tree.
FLAG = py("import os, sys; sys.exit(0 if os.path.exists('.git/flag') else 1)")


class Repo(GitFixture):
    """A scratch repository with helpers for the list, the tool and the records."""

    def __init__(self, object_format=None):
        super().__init__(object_format)
        self.stage("README", "one\n")

    def path(self, *parts):
        return os.path.join(self.root, *parts)

    def set_flag(self, on):
        flag = self.path(".git", "flag")
        if on:
            open(flag, "w").close()
        elif os.path.exists(flag):
            os.unlink(flag)

    def stage_list(self, *lines):
        self.stage(LIST_NAME, "\n".join(lines) + "\n")

    def commit_list(self, *lines, message="list"):
        self.stage_list(*lines)
        return self.commit(message)

    def tree(self, rev=None):
        """The tree of a commit, or (without `rev`) the tree that the index would give."""
        return self.git("rev-parse", rev + "^{tree}") if rev else self.git("write-tree")

    def evidence(self, *args, stdin=None, cwd=None, env=None):
        """Run the tool as a subprocess. Returns (exit code, stdout, stderr)."""
        proc = subprocess.run([sys.executable, "-I", str(EVIDENCE_PY), *args], cwd=cwd or self.root,
                              input=stdin if stdin is not None else b"", capture_output=True,
                              env=clean_env(env), check=False)
        return proc.returncode, proc.stdout.decode("utf-8", "replace"), proc.stderr.decode("utf-8", "replace")

    def run(self, *extra):
        return self.evidence("run", "--repo", self.root, *extra)

    def gate(self, *extra, stdin=None):
        return self.evidence("gate", "--repo", self.root, *extra, stdin=stdin)

    def evidence_dir(self, tree=None):
        return self.path(".git", "evidence", *( [tree] if tree else [] ))

    def record_files(self, tree):
        directory = self.evidence_dir(tree)
        if not os.path.isdir(directory):
            return []
        return sorted(os.path.join(directory, n) for n in os.listdir(directory) if n.endswith(".json"))

    def records(self, tree):
        out = []
        for path in self.record_files(tree):
            with open(path, encoding="utf-8") as handle:
                out.append(json.load(handle))
        return out

    def rewrite_record(self, path, **changes):
        with open(path, encoding="utf-8") as handle:
            doc = json.load(handle)
        doc.update(changes)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(doc, handle)

    def clean_run(self, *lines, message="work"):
        """Commit a list, run it on the clean tree, return the commit."""
        commit = self.commit_list(*lines, message=message)
        code, out, err = self.run()
        assert code in (0, 1), (code, out, err)
        return commit


def push_line(local_ref, local_oid, remote_ref, remote_oid):
    return ("%s %s %s %s\n" % (local_ref, local_oid, remote_ref, remote_oid)).encode()


def check_lines(output):
    return [line for line in output.splitlines() if line.startswith("CHECK ")]


class RepoCase(unittest.TestCase):
    """Creates scratch repositories that are removed after the test."""

    def repo(self, object_format=None):
        try:
            repo = Repo(object_format)
        except AssertionError as exc:
            if object_format:
                self.skipTest("this Git cannot create a %s repository: %s" % (object_format, exc))
            raise
        self.addCleanup(repo.cleanup)
        return repo

    def tempdir(self):
        import shutil
        path = tempfile.mkdtemp(prefix="evidence-test-")
        self.addCleanup(shutil.rmtree, path, ignore_errors=True)
        return Path(path).resolve()
