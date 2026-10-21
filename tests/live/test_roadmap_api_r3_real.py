"""Live tests from tests/test_roadmap_api_r3.py (lane I, PEP 0011 §10.4: the gate runs fixtures only).

They read this machine's real data, so they run only in the non-gate live suite:

    VT_LIVE=1 python3 -m pytest -q tests/live/test_roadmap_api_r3_real.py

Moved unchanged: X01RealSnapshotsTest. Step 3.1 takes them on to vibetracks-bam with their track.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_roadmap_api_r3 import UNRELATED_HOME
from test_roadmap_live import clear_caches, get_json
from vibetracks.roadmap import api


class X01RealSnapshotsTest(unittest.TestCase):
    """The real stored snapshots against this machine's default sources; skipped where they or their loops are absent."""

    def setUp(self) -> None:
        clear_caches()
        self.addCleanup(clear_caches)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.sources_file = Path(temporary.name) / "sources.json"  # absent: the defaults
        patcher = mock.patch.dict(os.environ, {"VIBETRACKS_WORKSPACE": "/nonexistent-vibetracks-workspace",
                                               "VIBETRACKS_SOURCES": str(self.sources_file)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def stored(self, track: str) -> dict:
        path = Path(api.load_sources()["roadmap_docs_dir"]) / f"{track}.json"
        if not path.is_file():
            self.skipTest(f"no stored {track} snapshot here ({path})")
        return json.loads(path.read_text(encoding="utf-8"))

    def test_the_real_stored_snapshots_stay_eligible(self) -> None:
        for track in ("kinsim", "rig"):
            with self.subTest(track=track):
                document = self.stored(track)
                projector, sources = api.projector_for(track)
                self.assertTrue(api._owned(document, projector, sources), (track, document.get("roots")))

    def test_codex_reproduction_an_unrelated_kinsim_home_never_serves_the_real_snapshot(self) -> None:
        document = self.stored("kinsim")
        self.sources_file.write_text(json.dumps({"kinsim_home": UNRELATED_HOME}), encoding="utf-8")
        projector, sources = api.projector_for("kinsim")
        if not projector.present(sources):
            self.skipTest("the kinsim curriculum is not on this machine")
        with mock.patch("vibetracks.roadmap.api.project_kinsim", side_effect=RuntimeError("injected failure")):
            status, body = get_json("/doc", "track=kinsim")
        self.assertEqual(status, 503, body)
        self.assertNotIn(document["roots"]["data_home"], json.dumps(body))


if __name__ == "__main__":
    unittest.main()
