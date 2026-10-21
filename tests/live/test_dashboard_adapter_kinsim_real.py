"""Live tests from tests/test_dashboard_adapter_kinsim.py (lane I, PEP 0011 §10.4: the gate runs fixtures only).

They read this machine's real data, so they run only in the non-gate live suite:

    VT_LIVE=1 python3 -m pytest -q tests/live/test_dashboard_adapter_kinsim_real.py

Moved unchanged: KinsimLiveSmokeTest. Step 3.1 takes them on to vibetracks-bam with their track.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from test_dashboard_adapter_kinsim import kpi, work_track
from vibetracks.dashboard.adapters import base, kinsim


LIVE_HOME = Path("~/.local/share/bam_curriculum").expanduser()


@unittest.skipUnless((LIVE_HOME / "status.json").is_file(), "no live kinsim loop home on this machine")
class KinsimLiveSmokeTest(unittest.TestCase):
    def test_live_track_matches_the_fold(self) -> None:
        from vibetracks.sources import load_sources

        keys = list(kinsim.READS)
        paths = load_sources()
        track = kinsim.build_track(work_track(keys), {key: paths[key] for key in keys})
        self.assertEqual(base.problems(track), [])
        status = json.loads((LIVE_HOME / "status.json").read_text())
        green_done = sum(1 for r in status["rungs"] if r["status"] in ("green", "done"))
        last = kpi(track, "rungs_green")["values"][-1]
        if last["iteration"] == f"W{status['wave']}":
            self.assertEqual(last["value"], green_done)
        self.assertGreaterEqual(len(track["kpis"]), 4)
        self.assertTrue(all(Path(entry["path"]).is_file() for entry in track["media"].values()))


if __name__ == "__main__":
    unittest.main()
