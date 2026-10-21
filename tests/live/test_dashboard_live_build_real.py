"""Live tests from tests/test_dashboard_live_build.py (lane I, PEP 0011 §10.4: the gate runs fixtures only).

They read this machine's real data, so they run only in the non-gate live suite:

    VT_LIVE=1 python3 -m pytest -q tests/live/test_dashboard_live_build_real.py

Moved unchanged: RealWorkspaceTest. Step 3.1 takes them on to vibetracks-bam with their track.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from test_dashboard_live_build import DESCRIPTOR, WORKSPACE, note
from vibetracks.dashboard import build as build_module
from vibetracks.dashboard.adapters import base


class RealWorkspaceTest(unittest.TestCase):
    """The checked-in registry with the real adapters: five rows, rig's deployments drawn live by the rig adapter,
    and the snapshot fallback for a declared child no adapter draws."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.projection = build_module.LiveBuilder(WORKSPACE, cls.tmp.name).build()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def test_five_top_level_tracks(self) -> None:
        top = [t for t in self.projection["tracks"] if t["parent"] is None]
        self.assertEqual([t["id"] for t in top], ["kinsim", "rig", "grasping", "detection", "pyblocks"])
        self.assertEqual(top[1]["title"], "Sim to Real & Trajectory Tracking")
        self.assertTrue(self.projection["source"]["live"])
        for track in top:
            self.assertIn("freshness", track)
            self.assertEqual(base.problems(track), [])

    def test_rig_children_are_drawn_live_by_the_rig_adapter(self) -> None:
        children = [t for t in self.projection["tracks"] if t["parent"] is not None]
        self.assertEqual([(t["id"], t["parent"], t["kind"]) for t in children],
                         [("can12", "rig", "deployment"), ("can16", "rig", "deployment")])
        rig = next(t for t in self.projection["tracks"] if t["id"] == "rig")
        # WHY skip on the files' absence and not on "rig not reporting": with the loop's files present, a rig that
        # does not report is the failure this test exists to catch (the audit's finding 12, generalised).
        from vibetracks.sources import load_sources
        if not os.path.isfile(load_sources().get("rig_loop_status", "")):
            self.skipTest("the rig loop's files are not on this machine")
        self.assertTrue(rig["reporting"], rig["state"])
        for child in children:
            self.assertTrue(child["reporting"], child["state"])
            self.assertEqual((child["source"]["kind"], child["source"]["live"]), ("live", True))
            self.assertIsNone(self.projection["source"]["snapshot"])  # nothing fell back to the snapshot
            self.assertTrue(child["kpis"])
            self.assertEqual(child["freshness"], rig["freshness"])  # a deployment reads its parent loop's liveness
            self.assertEqual(base.problems(child), [])

    def test_children_needs_you_is_not_reported(self) -> None:
        for child in (t for t in self.projection["tracks"] if t["parent"] is not None):
            with self.subTest(child=child["id"]):
                self.assertEqual(child["needs_you_count"], {"open": None, "blocking": None})
                self.assertEqual(child["needs_you"], [])

    def test_a_child_no_adapter_draws_falls_back_to_the_snapshot_and_says_so(self) -> None:
        # The fallback the rig used before its adapter drew can12/can16: still the path for any declared child an
        # adapter does not return, and a dated snapshot must never read fresh.
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws"
            (ws / "tracks").mkdir(parents=True)
            (ws / "Agent work.vtdash").write_text(json.dumps({"registry": "Work tracks.vibetrack"}), encoding="utf-8")
            (ws / "Work tracks.vibetrack").write_text(DESCRIPTOR, encoding="utf-8")
            (ws / "tracks" / "r.md").write_text(note("rigx", "Rig", "pyblocks", sources="[]", children="[can12, can16]"),
                                                encoding="utf-8")
            projection = build_module.LiveBuilder(ws, self.tmp.name).build()
        children = [t for t in projection["tracks"] if t["parent"] == "rigx"]
        self.assertEqual([t["id"] for t in children], ["can12", "can16"])
        self.assertTrue(projection["source"]["snapshot"])
        for child in children:
            self.assertEqual(child["source"]["kind"], "snapshot")
            self.assertFalse(child["source"]["live"])
            self.assertTrue(child["freshness"]["stale"])  # a 10-03 snapshot is never fresh
            self.assertTrue(child["kpis"])
            self.assertEqual(base.problems(child), [])
            self.assertEqual(child["needs_you_count"], {"open": None, "blocking": None}, "the snapshot's 0/0 is not a source")
            self.assertEqual(child["needs_you"], [])

    def test_every_media_reference_is_in_the_allowlist(self) -> None:
        media = self.projection["media"]
        self.assertTrue(media)
        for track in self.projection["tracks"]:
            for ref in build_module._media_ids(track):
                self.assertIn(ref, media, f"{track['id']} -> {ref}")
        for entry in media.values():
            self.assertTrue(Path(entry["path"]).is_file(), entry["path"])


if __name__ == "__main__":
    unittest.main()
