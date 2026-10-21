"""Live tests from tests/test_dashboard_media_served.py (lane I, PEP 0011 §10.4: the gate runs fixtures only).

They read this machine's real data, so they run only in the non-gate live suite:

    VT_LIVE=1 python3 -m pytest -q tests/live/test_dashboard_media_served_real.py

Moved unchanged: LiveProjectionMediaIsServedTest. Step 3.1 takes them on to vibetracks-bam with their track.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from test_dashboard_media_served import REPO, _Served


WORKSPACE = REPO / "workspace"


class LiveProjectionMediaIsServedTest(unittest.TestCase):
    """The checked-in registry with the real adapters, served live: every media id it emits on this machine serves.

    A loop whose files are not on this machine lists no media, so the walk is meaningful wherever the files exist and
    vacuous (never red) where they do not.
    """

    def test_every_live_media_id_matches_and_serves_under_its_rev(self) -> None:
        with tempfile.TemporaryDirectory() as home:
            backend = _Served(Path(home), WORKSPACE)
            try:
                projection = backend.projection()
                self.assertTrue(projection["source"]["live"])
                checked = backend.assert_every_media_id_serves(self, projection)
            finally:
                backend.close()
        if checked == 0:
            self.skipTest("no loop on this machine lists media")


if __name__ == "__main__":
    unittest.main()
