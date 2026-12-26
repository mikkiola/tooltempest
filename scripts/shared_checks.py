#!/usr/bin/env python3
"""The pre-push checks that consumer projects have in common, run from one file.

    shared_checks.py pre-push --root REPO < pre-push-input

A consumer's pre-push hook calls this after its own pin check (`tt_pin_check.py push`, which must stay the
first step) and after its own checks. The hook saves Git's pre-push input and gives it here on standard input.
For a zero-byte input the pin check does not run, so the hook must not call this installed file either.

The file reads that input once and gives every check in CHECKS the complete input, byte for byte, on the
check's own standard input, so a check that reads the pushed commits reads exactly what Git passed. Every
check runs even after an earlier one failed; the output of each is printed unchanged. A check that cannot
start (its file or its interpreter is missing) fails, and the failure names the check and the reason. Only
when every check exits 0 does this file exit 0. A zero-byte input (a push with no ref updates) is a no-op:
each check is reported N/A and the exit status is 0, as in the hooks that this file replaces.

Adding a shared check is adding a row to CHECKS. There is no settings format and no plugin mechanism.

Exit 0: every check passed, or the input was empty. Exit 1: a check failed or could not start.
Exit 2: usage error.
"""
import argparse
import os
import subprocess
import sys

sys.dont_write_bytecode = True

# (name, argv relative to the repository root). The order is the order of the hooks this file replaces.
CHECKS = (
    ("ADR citation check", ("bash", "scripts/check-adr-citation.sh")),
    ("DocOps check", ("python3", "-B", "scripts/docops.py", "check", "--push-stdin")),
    ("Code check", ("python3", "-B", "scripts/codecheck_push.py", "pre-push")),
)

TAG = "[shared-checks]"


def say(message):
    print("%s %s" % (TAG, message), flush=True)


def run_one(root, name, argv, data):
    """True when the check exited 0. A start failure is a failure with a named reason."""
    script = next((a for a in argv if a.startswith("scripts/")), None)
    if script is not None and not os.path.isfile(os.path.join(root, script)):
        say("FAIL: %s cannot start: %s is missing." % (name, script))
        return False
    say("Running %s (%s)..." % (name, " ".join(argv)))
    try:
        result = subprocess.run(argv, cwd=root, input=data, check=False)
    except OSError as exc:
        say("FAIL: %s cannot start: %s." % (name, exc.strerror or exc))
        return False
    if result.returncode != 0:
        say("FAIL: %s did not return exit status 0 (returned %d)." % (name, result.returncode))
        return False
    return True


def pre_push(root, data):
    if not data:
        for name, _ in CHECKS:
            say("%s: N/A -- no ref updates to validate." % name)
        return 0
    failed = [name for name, argv in CHECKS if not run_one(root, name, argv, data)]
    if failed:
        say("Blocked by: %s." % ", ".join(failed))
        return 1
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="shared_checks.py", description=__doc__.split("\n")[0])
    parser.add_argument("command", choices=("pre-push",))
    parser.add_argument("--root", required=True, help="the repository root that the checks run in")
    args = parser.parse_args(argv)
    if not os.path.isdir(args.root):
        say("FAIL: --root %s is not a directory." % args.root)
        return 2
    return pre_push(os.path.abspath(args.root), sys.stdin.buffer.read())


if __name__ == "__main__":
    sys.exit(main())
