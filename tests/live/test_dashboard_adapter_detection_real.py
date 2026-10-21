"""Live tests from tests/test_dashboard_adapter_detection.py (lane I, PEP 0011 §10.4: the gate runs fixtures only).

They read this machine's real data, so they run only in the non-gate live suite:

    VT_LIVE=1 python3 -m pytest -q tests/live/test_dashboard_adapter_detection_real.py

Moved unchanged: DetectionLiveSmokeTest. Step 3.1 takes them on to vibetracks-bam with their track.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from test_dashboard_adapter_detection import work_track
from vibetracks.dashboard.adapters import base, detection
from vibetracks.sources import load_sources


LIVE_QUEUE = Path("/home/bam/spectralwaste-segmentation/logs/queue.log")


@unittest.skipUnless(LIVE_QUEUE.is_file(), f"live queue log missing: {LIVE_QUEUE}")
class DetectionLiveSmokeTest(unittest.TestCase):
    def test_live_track_is_sound_and_reads_the_july_queue(self) -> None:
        paths = load_sources()
        track = detection.build_track(work_track(), {key: paths[key] for key in detection.READS})
        self.assertEqual(base.problems(track), [])
        first = track["iterations"][0]
        self.assertEqual(first["id"], "01")
        self.assertIn("invalid · NaN loss", first["marker"])
        runs = {kpi["id"]: kpi for kpi in track["kpis"]}
        self.assertEqual(runs["run_test_miou"]["values"][0]["value"], 33.98)
        reproduced = [value["value"] for value in runs["h1_reproduced"]["values"] if value["value"] is not None]
        if reproduced:  # needs the untracked ladder_data.py for the ±tolerance
            self.assertGreaterEqual(reproduced[-1], 2)


if __name__ == "__main__":
    unittest.main()
