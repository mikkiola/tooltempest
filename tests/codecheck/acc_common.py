"""Registry and helpers for the acceptance rows (standard library only)."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from helpers import BAD, GOOD, MacRepo, Repo, checker, launcher, ruff_envs  # noqa: E402,F401

ZERO = "0" * 40

# Every (row, sub-check) that the SPEC acceptance table names for Sprint 1. The value is the function that
# runs it, or None while it is not built: such a sub-check fails.
CHECKS = {
    ("R-01", None): None, ("R-02", None): None, ("R-03", None): None,
    ("R-04", "pair"): None, ("R-04", "before"): None, ("R-04", "pr"): None,
    ("R-05", None): None, ("R-05", "tip"): None, ("R-05", "cred"): None,
    ("R-06", None): None,
    ("R-07", None): None, ("R-07", "tip"): None,
    ("R-08", None): None,
    ("R-11", "order"): None, ("R-11", "install"): None,
    ("R-13", None): None,
}


def check(row_id, name=None):
    def register(func):
        CHECKS[(row_id, name)] = func
        return func
    return register


class Tally:
    def __init__(self):
        self.ok = True

    def expect(self, label, condition, detail=""):
        print("  %s %s%s" % ("ok  " if condition else "FAIL", label,
                             (": " + str(detail)[-600:]) if detail and not condition else ""))
        self.ok &= bool(condition)
        return bool(condition)


def head(repo):
    return repo.git("rev-parse", "HEAD")


def push_line(local, ref, remote=ZERO):
    return "%s %s %s %s\n" % (ref, local, ref, remote)


def run_hook(mac, lines, extra_env=None, url=None):
    """Run the installed pre-push hook by hand, with the standard input that Git would give it."""
    hook = os.path.join(mac.common, "hooks", "pre-push")
    url = url or mac.git("remote", "get-url", "--push", "origin")   # what Git passes to the hook
    proc = mac.run([hook, "origin", url], check=False, input_bytes="".join(lines).encode(),
                   extra_env=extra_env)
    return proc.returncode, (proc.stdout + proc.stderr).decode("utf-8", "replace")


def ref_state(mac):
    """Local refs and FETCH_HEAD: the state that a check must not change."""
    refs = mac.git("for-each-ref", "--format=%(refname) %(objectname)")
    fetch_head = os.path.join(mac.common, "FETCH_HEAD")
    fh = os.stat(fetch_head).st_mtime_ns if os.path.exists(fetch_head) else None
    return refs, fh


def installed_mac(files=None):
    mac = MacRepo(files)
    code, out = mac.install(check=False)
    if code != 0:
        mac.cleanup()
        raise AssertionError("install failed: " + out)
    return mac


def checker_without_rule(text, rule):
    """The checker text with one blocking rule removed from the list and from the planted examples."""
    out = []
    for line in text.split("\n"):
        if line.strip().startswith('"%s": ' % rule):
            continue
        out.append(line.replace('"%s", ' % rule, ""))
    return "\n".join(out)
