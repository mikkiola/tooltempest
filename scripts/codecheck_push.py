#!/usr/bin/env python3
"""The code check of a consumer repository: one row of the shared pre-push file (ADR-0030).

    codecheck_push.py pre-push < pre-push-input    # from the root of the repository
    codecheck_push.py ruff                         # the Owner, once per clone and Ruff version

`pre-push` checks every Python file of each pushed commit, read from Git objects, with the rules of the
checker that sits next to this file. It keeps no installed copy: the pin check of the consumer hook verifies
these files before the shared checks run.

Exit 0: PASS or the check is off. 1: BLOCKED. 2: NOT CHECKED. 64: usage.
"""
from __future__ import annotations

import importlib.util
import os
import secrets
import sys

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
RUFF_HINT = "the Owner runs `python3 scripts/codecheck_push.py ruff` in this clone"


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, filename))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _commit_of(checker, store, oid):
    """The commit that a pushed object names; an annotated tag is followed."""
    for _ in range(10):
        kind, data = store.read_object(oid)
        if kind == "commit":
            return oid
        words = data.split(b"\n", 1)[0].split(b" ")
        if kind != "tag" or len(words) != 2:
            raise checker.NotChecked("pushed object %s is a %s, not a commit" % (oid[:12], kind))
        oid = words[1].decode("ascii", "replace")
    raise checker.NotChecked("too many nested tags at %s" % oid[:12])


def pre_push(checker, launcher, data, repo, out):
    common = launcher.common_dir(repo)
    if launcher.check_is_off(common):
        out.write("CODE CHECK IS OFF\n")
        return 0
    reader = checker.load_reader()
    lines = launcher.parse_push_lines(data.decode("utf-8", "surrogateescape"), reader)
    if not lines:
        raise checker.NotChecked("there are no pushed refs, so there is nothing that a verdict could cover")
    envs = os.path.join(common, "codecheck", "ruff")
    store = reader.ObjectStore(repo)
    try:
        commits = []
        for line in lines:
            if line["after"] in checker.ZERO_OID:
                continue  # a deleted ref
            commit = _commit_of(checker, store, line["after"])
            if commit not in commits:
                commits.append(commit)
        files = findings = 0
        for commit in commits:
            _verdict, count, found = checker.check_commits_tree(store, reader, commit, envs, out)
            files += count
            findings += len(found)
    finally:
        store.close()
    verdict = checker.BLOCKED if findings else checker.PASS
    out.write("CODE CHECK %s: %d commit(s), %d file(s), %d finding(s)\n" % (verdict, len(commits), files, findings))
    return checker.EXIT[verdict]


def build_ruff(checker, launcher, repo, out):
    """The Ruff environment of this clone. It writes no hook, no setting, and no other file."""
    version = checker.RUFF_VERSION
    envs = os.path.join(launcher.common_dir(repo), "codecheck", "ruff")
    final = os.path.join(envs, version)
    exists = os.path.exists(final)
    target = final if exists else os.path.join(envs, ".tmp-" + secrets.token_hex(4))
    if not exists:
        os.makedirs(envs, exist_ok=True)
        launcher._build_ruff(version, target, out)
    ruff = os.path.join(target, "bin", "ruff")
    try:
        if not (os.path.isfile(ruff) and launcher._ruff_prints(ruff, version)):
            reason = "does not print ruff %s" % version
        else:
            reason = "fails the self-test" if checker.selftest(ruff, out) else ""
    except (OSError, checker.NotChecked) as exc:
        reason = "does not run (%s)" % exc
    if reason:
        out.write("ruff stopped: %s %s; remove it and run the command again\n" % (target, reason))
        return 1
    if not exists:
        os.rename(target, final)
    out.write("Ruff %s is %s in %s\n" % (version, "already there" if exists else "installed", final))
    return 0


def main(argv=None, out=None, data=None):
    out = out or sys.stdout
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv not in (["pre-push"], ["ruff"]):
        out.write("usage: codecheck_push.py pre-push | ruff\n")
        return 64
    checker = None
    try:
        checker = _load("codecheck_checker", "codecheck.py")
        launcher = _load("codecheck_launcher", "codecheck_launch.py")
        if argv == ["ruff"]:
            return build_ruff(checker, launcher, os.getcwd(), out)
        return pre_push(checker, launcher, sys.stdin.buffer.read() if data is None else data, os.getcwd(), out)
    except Exception as exc:  # every failure of its own stops the push
        message = str(exc)
        if checker is not None:
            message = message.replace(checker.INSTALL_HINT, RUFF_HINT)
            if isinstance(exc, checker.NotChecked) and "Ruff" in message and RUFF_HINT not in message:
                message += "; " + RUFF_HINT
        out.write("CODE CHECK NOT CHECKED: %s\n" % message)
        return 2


if __name__ == "__main__":
    sys.exit(main())
