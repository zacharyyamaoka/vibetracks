"""Live tests from tests/test_dashboard_adapter_rig.py (lane I, PEP 0011 §10.4: the gate runs fixtures only).

They read this machine's real data, so they run only in the non-gate live suite:

    VT_LIVE=1 python3 -m pytest -q tests/live/test_dashboard_adapter_rig_real.py

Moved unchanged: RigAdapterLiveSmokeTest. Step 3.1 takes them on to vibetracks-bam with their track.
"""

from __future__ import annotations

import json
import os
import unittest

from vibetracks.dashboard.adapters import base, rig
from vibetracks.dashboard.registry import WorkTrack


LIVE_STATUS = "/home/bam/bam_ws/.claude/worktrees/rig-loop-work-continue-cb3c52/src/dev/bam_rig_loop/loop-status.json"


@unittest.skipUnless(os.path.isfile(LIVE_STATUS), "the live rig loop folder is not on this machine")
class RigAdapterLiveSmokeTest(unittest.TestCase):
    def test_live_track_reports_real_kpis(self) -> None:
        from vibetracks.sources import load_sources

        paths = load_sources()
        keys = list(rig.READS)
        sources = {key: paths[key] for key in keys}
        work_track = WorkTrack(id="rig", title="Sim to Real", status="running", priority=2, owner=None, adapter="rig",
                               sources=keys, roadmap=None, children=["can12", "can16"], note_path="/tmp/rig.md", revision="r")
        track = rig.build_track(work_track, sources)
        self.assertEqual(base.problems(track), [])
        self.assertNotEqual(track["state"]["word"], base.NOT_REPORTING)
        with open(paths["rig_ladder"], encoding="utf-8") as handle:
            ladder = json.load(handle)
        green = sum(1 for axis in ladder["axes"] for rung in axis["rungs"] if rung["status"] == "green")
        rungs = next(k for k in track["kpis"] if k["id"] == "rungs_green")
        self.assertEqual(rungs["values"][-1]["value"], green)
        self.assertTrue(any(v["measured"] for k in track["kpis"] for v in k["values"]))
        for child in rig.build_children(work_track, sources):
            self.assertEqual(base.problems(child), [], child["id"])


if __name__ == "__main__":
    unittest.main()
