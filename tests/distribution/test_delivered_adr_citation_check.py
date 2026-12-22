"""Runs the delivered test of `scripts/check-adr-citation.sh` (ADR-0026) in the `distribution` CI job.

The test file itself lives in `scripts/` and is part of the distributed file set, so that a consumer can
run it where the materializer installs it. Importing the class here makes `unittest discover` of this
directory collect it; `dist_helpers` puts `scripts/` on `sys.path`.
"""
import unittest

import dist_helpers  # noqa: F401  (side effect: scripts/ on sys.path)
from test_adr_citation_check import AdrCitationCheckTests  # noqa: F401

if __name__ == "__main__":
    unittest.main()
