"""Fixtures for the code check tests (standard library only).

Every repository is a throwaway directory with an isolated Git environment and no hooks. The suite needs
Ruff of the version the checker names: it looks in the directory that the environment variable
CODECHECK_RUFF_ENVS names (`<dir>/<version>/bin/ruff`). Without it the suite fails; it never skips.
"""
from __future__ import annotations

import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = REPO_ROOT / "scripts"
CHECKER_FILE = SCRIPTS_DIR / "codecheck.py"
LAUNCHER_FILE = SCRIPTS_DIR / "codecheck_launch.py"
READER_FILE = SCRIPTS_DIR / "tooling_core" / "objects.py"

sys.dont_write_bytecode = True


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


checker = _load("codecheck_under_test", CHECKER_FILE)
launcher = _load("codecheck_launch_under_test", LAUNCHER_FILE)
reader = checker.load_reader()

_spec = importlib.util.spec_from_file_location("docops_test_helpers", REPO_ROOT / "tests" / "docops" / "helpers.py")
docops_helpers = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(docops_helpers)
GitFixture = docops_helpers.GitFixture
clean_env = docops_helpers.clean_env

GOOD = "def f(a):\n    return a + 1\n"
BAD = "print(nope)\n"  # F821: undefined name


def ruff_envs():
    value = os.environ.get("CODECHECK_RUFF_ENVS")
    if not value:
        raise AssertionError("CODECHECK_RUFF_ENVS is not set: the suite needs Ruff %s and does not skip"
                             % checker.RUFF_VERSION)
    return value


class Repo(GitFixture):
    """A scratch repository whose first commit P0 holds the launcher, the reader and the checker."""

    def __init__(self):
        super().__init__()
        self.p0 = self.commit_files({
            "scripts/codecheck.py": CHECKER_FILE.read_bytes(),
            "scripts/codecheck_launch.py": LAUNCHER_FILE.read_bytes(),
            "scripts/tooling_core/objects.py": READER_FILE.read_bytes(),
            "README": "x\n",
        }, "p0")
        self.runner = tempfile.mkdtemp(prefix="codecheck-runner-")
        for name, source in (("codecheck_launch.py", LAUNCHER_FILE), ("objects.py", READER_FILE)):
            Path(self.runner, name).write_bytes(source.read_bytes())

    def cleanup(self):
        import shutil
        shutil.rmtree(self.runner, ignore_errors=True)
        super().cleanup()

    def request(self, **kw):
        base = {"repo": self.root, "commit": self.p0, "ruff_envs": ruff_envs(), "environment": "mac",
                "run_id": "t"}
        base.update(kw)
        return base

    def push(self, ref, before, after, default=False):
        return {"ref": ref, "before": before, "after": after, "is_default": default}

    def run_checker(self, **kw):
        out = io.StringIO()
        result = checker.run(reader, self.request(**kw), out)
        return result, out.getvalue()

    def ci(self, *args, envs=True):
        cmd = [sys.executable, "-B", os.path.join(self.runner, "codecheck_launch.py"), "ci",
               "--repo", self.root, "--checker", self.p0]
        if envs:
            cmd += ["--ruff-envs", ruff_envs()]
        proc = subprocess.run(cmd + list(args), capture_output=True, env=clean_env(), cwd=self.root)
        return proc.returncode, proc.stdout.decode("utf-8", "replace")


class CodecheckTestCase(unittest.TestCase):
    def assertVerdict(self, result, verdict, text=None):
        self.assertEqual(result["verdict"], verdict, result)
        if text is not None:
            self.assertIn(text, result["reason"] + " ")


def wheelhouse():
    value = os.environ.get("CODECHECK_WHEELHOUSE")
    if not value:
        raise AssertionError("CODECHECK_WHEELHOUSE is not set: the install tests need a directory that holds "
                             "the wheel of Ruff %s and do not skip" % checker.RUFF_VERSION)
    return value


class MacRepo:
    """A disposable bare remote and a clone of it (the "main checkout"), with the checker published as P0."""

    def __init__(self, files=None):
        import shutil
        self._shutil = shutil
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="codecheck-mac-"))
        self.remote = os.path.join(self.tmp, "remote.git")
        self.work = os.path.join(self.tmp, "work")
        self.home = os.path.join(self.tmp, "home")
        os.mkdir(self.home)
        self.env = clean_env({"HOME": self.home, "PIP_NO_INDEX": "1", "PIP_FIND_LINKS": wheelhouse(),
                              "PIP_DISABLE_PIP_VERSION_CHECK": "1"})
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.remote], check=True, env=self.env)
        subprocess.run(["git", "init", "-q", "-b", "main", self.work], check=True, env=self.env)
        self.git("config", "commit.gpgsign", "false")
        self.git("remote", "add", "origin", self.remote)
        self.write_files(files if files is not None else self.published_files())
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "p0")
        self.p0 = self.git("rev-parse", "HEAD")
        self.git("push", "-q", "-u", "origin", "main")
        self.git("remote", "set-head", "origin", "main")
        self.common = os.path.join(self.work, ".git")

    @staticmethod
    def published_files():
        return {"scripts/codecheck.py": CHECKER_FILE.read_bytes(),
                "scripts/codecheck_launch.py": LAUNCHER_FILE.read_bytes(),
                "scripts/tooling_core/objects.py": READER_FILE.read_bytes(), "README": "x\n"}

    def write_files(self, files):
        for rel, content in files.items():
            path = os.path.join(self.work, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as handle:
                handle.write(content if isinstance(content, bytes) else content.encode("utf-8"))

    def cleanup(self):
        self._shutil.rmtree(self.tmp, ignore_errors=True)

    def run(self, args, check=True, cwd=None, input_bytes=None, extra_env=None):
        env = dict(self.env, **(extra_env or {}))
        proc = subprocess.run(args, cwd=cwd or self.work, capture_output=True, env=env, input=input_bytes)
        if check and proc.returncode != 0:
            raise AssertionError("%s failed: %s" % (args, proc.stderr.decode() + proc.stdout.decode()))
        return proc

    def git(self, *args, check=True):
        return self.run(["git", *args], check=check).stdout.decode("utf-8", "replace").strip()

    def commit(self, files, message="c"):
        self.write_files(files)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD")

    def install(self, check=True):
        proc = self.run([sys.executable, "-B", "scripts/codecheck_launch.py", "install"], check=check)
        return proc.returncode, (proc.stdout + proc.stderr).decode("utf-8", "replace")

    def push(self, *refspecs, check=False):
        proc = self.run(["git", "push", *refspecs], check=check)
        return proc.returncode, (proc.stdout + proc.stderr).decode("utf-8", "replace")

    def remote_ref(self, ref):
        proc = subprocess.run(["git", "--git-dir", self.remote, "rev-parse", "-q", "--verify", ref],
                              capture_output=True, env=self.env)
        return proc.stdout.decode().strip() or None

    def runs(self):
        import json
        path = os.path.join(self.common, "codecheck", "runs.jsonl")
        if not os.path.exists(path):
            return []
        with open(path) as handle:
            return [json.loads(line) for line in handle if line.strip()]
