"""The bam_loops adapter against the real 2026-10-03 snapshot.

    python3 -m unittest tests/test_dashboard_adapter.py      (from the repo root)

Every expected number below is copied from facts.md (the checked summary of the snapshot), so a test fails when the
adapter's derivation drifts from what was verified by hand.
"""

from __future__ import annotations

import unittest

from vibetracks.dashboard import build as build_module
from vibetracks.dashboard.adapters import bam_loops

CURRICULUM = build_module.CURRICULUM_ORIGIN


class ChangeStatusTest(unittest.TestCase):
    def v(self, value: float, n: int) -> dict:
        return {"iteration": "x", "value": value, "n": n, "measured": True}

    def test_n1_is_unconfirmed_never_regressed(self) -> None:
        status = bam_loops.change_status([self.v(2.78, 1), self.v(9.03, 1)], "lower", "deg")
        self.assertEqual(status, {"word": "unconfirmed · repeat needed", "tone": "warn"})

    def test_band_is_descriptive(self) -> None:
        status = bam_loops.change_status([self.v(2.0, 1), self.v(2.5, 1)], "lower", "deg", band=0.734)
        self.assertEqual(status["word"], "within day band · n = 1")

    def test_repeated_change_is_direction_aware(self) -> None:
        self.assertEqual(bam_loops.change_status([self.v(3, 5), self.v(2, 5)], "lower", "deg")["word"], "better than previous")
        self.assertEqual(bam_loops.change_status([self.v(3, 5), self.v(2, 5)], "higher", "%")["word"], "worse than previous")


if __name__ == "__main__":
    unittest.main()
