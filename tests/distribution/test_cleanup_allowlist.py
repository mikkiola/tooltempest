"""The allowlist of scripts/worktree_cleanup.sh names every installed file of MANIFEST.txt.

test_cleanup_script.py shows the same through the whole script, but only on macOS. This test runs the
`allow` function alone, so it fails on every platform when a new payload file is not allowlisted.
"""
import os
import re
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class AllowlistTests(unittest.TestCase):
    def test_every_manifest_file_is_allowed(self):
        with open(os.path.join(ROOT, "scripts", "worktree_cleanup.sh"), encoding="utf-8") as handle:
            function = re.search(r"^allow\(\) \{.*?^\}", handle.read(), re.M | re.S).group(0)
        with open(os.path.join(ROOT, "MANIFEST.txt"), encoding="utf-8") as handle:
            paths = [l.strip() for l in handle if l.startswith(("scripts/", "schemas/", "docs/tooltempest/"))]
        self.assertIn("scripts/codecheck_push.py", paths)
        done = subprocess.run(["bash", "-c", function + '\nfor p in "$@"; do allow "$p" || echo "$p"; done', "-"] + paths,
                              capture_output=True, text=True, check=True)
        self.assertEqual("", done.stdout)


if __name__ == "__main__":
    unittest.main()
