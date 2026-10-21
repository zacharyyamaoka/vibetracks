"""Live tests from tests/test_roadmap_citations.py (lane I, PEP 0011 §10.4: the gate runs fixtures only).

It reads the kinsim dashboard's own corpus from a checkout on this machine, so it runs only in the non-gate live suite:

    VT_LIVE=1 python3 -m pytest -q tests/live/test_roadmap_citations_real.py

Moved unchanged out of CorpusTest. Step 3.1 takes it on to vibetracks-bam with kinsim.
"""

from __future__ import annotations

import unittest
from pathlib import Path

#: The kinsim dashboard's corpus, the rule's origin: this package's copy must be it, byte for byte, when it is there.
SOURCE_CORPUS = Path("/home/bam/bam_ws/.claude/worktrees/roadmap-dashboard-api/src/dev/bam_kinsim_dashboard"
                     "/tests/api/citation_corpus.json")
PACKAGE_CORPUS = Path(__file__).resolve().parents[2] / "vibetracks" / "roadmap" / "citation_corpus.json"


class CorpusFileTest(unittest.TestCase):
    @unittest.skipUnless(SOURCE_CORPUS.exists(), "the kinsim dashboard's corpus is not on this machine")
    def test_the_corpus_file_is_byte_identical_to_the_dashboards(self):
        self.assertEqual(PACKAGE_CORPUS.read_bytes(), SOURCE_CORPUS.read_bytes())


if __name__ == "__main__":
    unittest.main()
