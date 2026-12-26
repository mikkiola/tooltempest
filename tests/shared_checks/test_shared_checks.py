"""Tests of scripts/shared_checks.py against throwaway directories with stub checks.

The stubs stand in for scripts/check-adr-citation.sh, scripts/docops.py, and scripts/codecheck_push.py: each writes the SHA-256 of the
standard input it received, and exits with the status that its sidecar file holds. No Git, no network, and
nothing outside the temporary directory is touched.
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "scripts", "shared_checks.py")

ADR_STUB = """#!/usr/bin/env bash
sha=$(sha256sum | cut -d' ' -f1)
echo "ADR-STUB $sha" >> "$(dirname "$0")/../trace.txt"
exit "$(cat "$(dirname "$0")/../adr.status")"
"""
DOCOPS_STUB = """import hashlib, os, sys
here = os.path.dirname(os.path.abspath(__file__))
data = sys.stdin.buffer.read()
with open(os.path.join(here, "..", "trace.txt"), "a") as f:
    f.write("DOCOPS-STUB %s %s\\n" % (hashlib.sha256(data).hexdigest(), " ".join(sys.argv[1:])))
sys.exit(int(open(os.path.join(here, "..", "docops.status")).read()))
"""
CODE_STUB = DOCOPS_STUB.replace("DOCOPS-STUB", "CODE-STUB").replace("docops.status", "code.status")


def read(path):
    with open(path) as handle:
        return handle.read()


class Case(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="shared-checks-test-")
        self.addCleanup(shutil.rmtree, self.root)
        os.makedirs(os.path.join(self.root, "scripts"))
        self.write("scripts/check-adr-citation.sh", ADR_STUB)
        self.write("scripts/docops.py", DOCOPS_STUB)
        self.write("scripts/codecheck_push.py", CODE_STUB)
        self.write("adr.status", "0")
        self.write("docops.status", "0")
        self.write("code.status", "0")
        self.script = SCRIPT

    def write(self, rel, text):
        with open(os.path.join(self.root, rel), "w") as handle:
            handle.write(text)

    def run_it(self, data, script=None):
        return subprocess.run([sys.executable, "-B", script or self.script, "pre-push", "--root", self.root],
                              input=data, capture_output=True, check=False)

    def trace(self):
        path = os.path.join(self.root, "trace.txt")
        if not os.path.exists(path):
            return []
        with open(path) as handle:
            return handle.read().splitlines()


class PrePush(Case):
    def test_empty_input_is_a_no_op_and_starts_no_check(self):
        out = self.run_it(b"")
        self.assertEqual(out.returncode, 0)
        self.assertEqual(self.trace(), [])
        text = out.stdout.decode()
        self.assertIn("ADR citation check: N/A", text)
        self.assertIn("DocOps check: N/A", text)
        self.assertIn("Code check: N/A", text)

    def test_every_check_gets_the_complete_input_byte_for_byte(self):
        data = b"refs/heads/x 1111 refs/heads/x 0000\n\x00\xff trailing no newline"
        out = self.run_it(data)
        self.assertEqual(out.returncode, 0)
        digest = hashlib.sha256(data).hexdigest()
        self.assertEqual(self.trace(), ["ADR-STUB " + digest, "DOCOPS-STUB %s check --push-stdin" % digest,
                                        "CODE-STUB %s pre-push" % digest])

    def test_whitespace_only_input_is_not_empty(self):
        out = self.run_it(b"\n")
        self.assertEqual(out.returncode, 0)
        self.assertEqual(len(self.trace()), 3)

    def test_a_failing_first_check_does_not_stop_the_second_and_blocks(self):
        self.write("adr.status", "1")
        out = self.run_it(b"x\n")
        self.assertEqual(out.returncode, 1)
        self.assertEqual(len(self.trace()), 3)
        self.assertIn("Blocked by: ADR citation check.", out.stdout.decode())

    def test_a_failing_code_check_blocks_and_is_named(self):
        self.write("code.status", "2")
        out = self.run_it(b"x\n")
        self.assertEqual(out.returncode, 1)
        self.assertIn("Blocked by: Code check.", out.stdout.decode())

    def test_both_failing_are_both_named(self):
        self.write("adr.status", "2")
        self.write("docops.status", "3")
        out = self.run_it(b"x\n")
        self.assertEqual(out.returncode, 1)
        self.assertIn("Blocked by: ADR citation check, DocOps check.", out.stdout.decode())

    def test_a_missing_check_file_blocks_and_names_check_and_file(self):
        os.remove(os.path.join(self.root, "scripts", "check-adr-citation.sh"))
        out = self.run_it(b"x\n")
        self.assertEqual(out.returncode, 1)
        text = out.stdout.decode()
        self.assertIn("ADR citation check cannot start: scripts/check-adr-citation.sh is missing.", text)
        self.assertEqual(len(self.trace()), 2)  # the other checks still ran

    def test_a_missing_interpreter_blocks_and_names_the_check(self):
        copy = os.path.join(self.root, "copy.py")
        original = read(SCRIPT)
        text = original.replace('("python3", "-B"', '("no-such-interpreter-xyz", "-B"')
        self.assertNotEqual(text, original)
        with open(copy, "w") as handle:
            handle.write(text)
        out = self.run_it(b"x\n", script=copy)
        self.assertEqual(out.returncode, 1)
        self.assertIn("DocOps check cannot start", out.stdout.decode())

    def test_add_check_is_one_row_and_needs_no_hook_change(self):
        self.write("scripts/third.sh", '#!/usr/bin/env bash\ncat >/dev/null\necho THIRD >> "$(dirname "$0")/../trace.txt"\n')
        copy = os.path.join(self.root, "copy.py")
        text = read(SCRIPT).replace(
            'CHECKS = (\n', 'CHECKS = (\n    ("Third check", ("bash", "scripts/third.sh")),\n', 1)
        with open(copy, "w") as handle:
            handle.write(text)
        out = self.run_it(b"x\n", script=copy)
        self.assertEqual(out.returncode, 0)
        self.assertEqual(self.trace()[0], "THIRD")

    def test_bad_root_is_a_usage_error(self):
        out = subprocess.run([sys.executable, "-B", SCRIPT, "pre-push", "--root", self.root + "/nope"],
                             input=b"x\n", capture_output=True, check=False)
        self.assertEqual(out.returncode, 2)

    def test_unknown_command_is_a_usage_error(self):
        out = subprocess.run([sys.executable, "-B", SCRIPT, "bogus", "--root", self.root],
                             input=b"", capture_output=True, check=False)
        self.assertEqual(out.returncode, 2)


if __name__ == "__main__":
    unittest.main()
