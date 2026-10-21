"""Live tests from tests/test_dashboard_needs_counts.py (lane I, PEP 0011 §10.4: the gate runs fixtures only).

They read this machine's real data, so they run only in the non-gate live suite:

    VT_LIVE=1 python3 -m pytest -q tests/live/test_dashboard_needs_counts_real.py

Moved unchanged: LiveCountsTest. Step 3.1 takes them on to vibetracks-bam with their track.
"""

from __future__ import annotations

import contextlib
import io
import tempfile
import unittest

from test_dashboard_needs_counts import WORKSPACE, assert_needs_kpis_equal_needs, served
from vibetracks.dashboard import build as build_module
from vibetracks.dashboard import needs
from vibetracks.sources import load_sources


class LiveCountsTest(unittest.TestCase):
    """The real loops' files: the projection and /needs agree for every registry track, whatever the numbers are."""

    def test_projection_equals_needs_for_every_track(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stderr(io.StringIO()):
            projection = build_module.LiveBuilder(WORKSPACE, tmp).build()
        sources = load_sources()
        for track in (t for t in projection["tracks"] if t["kind"] == "loop"):
            with self.subTest(track=track["id"]):
                doc = served(track["id"], sources)
                self.assertEqual(track["needs_you_count"], needs.needs_you_count(doc))
                checked = assert_needs_kpis_equal_needs(self, track, doc)
                if track["id"] in ("kinsim", "rig") and track["reporting"]:
                    self.assertGreaterEqual(checked, 1, f"{track['id']} has a questions KPI row to check")
        pyblocks = next(t for t in projection["tracks"] if t["id"] == "pyblocks")
        self.assertEqual(pyblocks["needs_you_count"], {"open": None, "blocking": None})


if __name__ == "__main__":
    unittest.main()
