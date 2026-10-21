"""Live tests from tests/test_dashboard_adapter_pyblocks.py (lane I, PEP 0011 §10.4: the gate runs fixtures only).

They read this machine's real data, so they run only in the non-gate live suite:

    VT_LIVE=1 python3 -m pytest -q tests/live/test_dashboard_adapter_pyblocks_real.py

Moved unchanged: LiveSmokeTest. Step 3.1 takes them on to vibetracks-bam with their track.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from test_dashboard_adapter_pyblocks import work_track
from vibetracks.dashboard.adapters import base, pyblocks


LIVE_BOARD = Path("/home/bam/pyblocks/reports/media/board")


@unittest.skipUnless((LIVE_BOARD / "b07c38b.json").is_file(), f"pyblocks board not on this machine: {LIVE_BOARD}")
class LiveSmokeTest(unittest.TestCase):
    """Pins numbers checked by hand against the real board files (history; those files do not change)."""

    def test_live_board(self) -> None:
        track = pyblocks.build_track(work_track(), {"pyblocks_board_dir": str(LIVE_BOARD),
                                                    "pyblocks_windows": str(LIVE_BOARD / "windows.jsonl")})
        self.assertEqual(base.problems(track), [])
        ids = [it["id"] for it in track["iterations"]]
        at = ids.index("b07c38b")
        kpis = {k["id"]: k["values"][at]["value"] for k in track["kpis"]}
        self.assertEqual(kpis["runnable_green"], 34)
        self.assertEqual(kpis["easy_green"], 16)
        self.assertEqual(kpis["adversarial_green"], 64)
        self.assertEqual(kpis["l0_runnable"], 55)
        self.assertEqual(kpis["l0_adversarial"], 131)
        self.assertEqual(kpis["fast_gate_passed"], 4570)
        self.assertEqual(kpis["fast_gate_known_red"], 128)
        first = ids.index("a4d8221")
        self.assertEqual(next(k for k in track["kpis"] if k["id"] == "runnable_green")["values"][first]["value"], 12)


if __name__ == "__main__":
    unittest.main()
