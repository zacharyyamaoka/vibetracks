"""Live tests from tests/test_dashboard_needs_truth.py (lane I, PEP 0011 §10.4: the gate runs fixtures only).

They read this machine's real data, so they run only in the non-gate live suite:

    VT_LIVE=1 python3 -m pytest -q tests/live/test_dashboard_needs_truth_real.py

Moved unchanged: LiveTruthTest. Step 3.1 takes them on to vibetracks-bam with their track.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from test_dashboard_needs_truth import SOURCE_NOTE
from vibetracks.dashboard import needs
from vibetracks.sources import load_sources


_SOURCES = load_sources()


@unittest.skipUnless(Path(_SOURCES.get("grasping_curriculum", "/nonexistent")).is_file()
                     and Path(_SOURCES.get("detection_plan_note", "/nonexistent")).is_file(),
                     "the grasp bench or the detection plan note is not on this machine")
class LiveTruthTest(unittest.TestCase):
    def test_live_grasping(self) -> None:
        doc = needs.build_track("grasping", _SOURCES, title="Grasping")
        triage = Path(_SOURCES.get("grasping_triage") or "/nonexistent").expanduser()
        if triage.is_file():
            # WHY (lane commit 47aeda6, Oct 11): the loop's own triage.json wins over roadmap_v4.json needs_you
            self.assertEqual(doc["source"]["adapter"], "grasp_triage")
            self.assertIn(str(triage), doc["source"]["paths"])
            self.assertLessEqual(len(doc["items"]), 3)
            return
        roadmap = Path(_SOURCES.get("grasping_roadmap_v4", "/nonexistent"))
        if roadmap.is_file():
            # WHY (coordinator, 2026-10-10): the loop's decisions come from roadmap_v4.json, at most three, verbatim
            asked = {n["id"]: n for n in json.loads(roadmap.read_text(encoding="utf-8"))["needs_you"]}
            self.assertEqual(doc["source"]["adapter"], "grasp_roadmap")
            self.assertLessEqual(len(doc["items"]), 3)
            self.assertEqual({item["local_id"] for item in doc["items"]}, set(list(asked)[:3]))
            for item in doc["items"]:
                with self.subTest(item=item["local_id"]):
                    need = asked[item["local_id"]]
                    self.assertEqual(item["ask"], need["q"])
                    self.assertEqual(item["default"]["text_md"], need.get("default") or "")
                    self.assertEqual([block["id"] for block in item["blocks"]], need.get("blocks") or [])
                    self.assertEqual(item["blocking_now"], any(block["kind"] == "rung" for block in item["blocks"]))
            return
        text = Path(_SOURCES["grasping_curriculum"]).read_text(encoding="utf-8")
        self.assertIn(SOURCE_NOTE, doc["source"]["note"])
        self.assertEqual(doc["counts"]["blocking_now"], 0)
        for item in doc["items"]:
            with self.subTest(item=item["local_id"]):
                self.assertEqual({block["kind"] for block in item["blocks"]}, {"cell"})
                self.assertFalse(item["blocking_now"])
                model_id, phrase = item["ask"].split(" · ", 1)
                self.assertEqual(model_id, item["local_id"])
                for part in phrase.split(" / "):
                    self.assertIn(part, text)

    def test_live_detection(self) -> None:
        doc = needs.build_track("detection", _SOURCES, title="Detection")
        note = Path(_SOURCES["detection_plan_note"]).read_text(encoding="utf-8")
        for item in doc["items"]:
            with self.subTest(item=item["local_id"]):
                self.assertIn(item["ask"], note)
                self.assertGreater(len(item["ask"]), len(f"**{item['title']}**"), "more than the bold lead")


if __name__ == "__main__":
    unittest.main()
