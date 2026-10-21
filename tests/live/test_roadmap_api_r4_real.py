"""Live tests from tests/test_roadmap_api_r4.py (lane I, PEP 0011 §10.4: the gate runs fixtures only).

They read this machine's real data, so they run only in the non-gate live suite:

    VT_LIVE=1 python3 -m pytest -q tests/live/test_roadmap_api_r4_real.py

Moved unchanged: Y01RealSnapshotsTest. Step 3.1 takes them on to vibetracks-bam with their track.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from test_roadmap_api_r4 import _RealSources
from test_roadmap_live import get_json
from vibetracks.roadmap import api


class Y01RealSnapshotsTest(_RealSources):
    def check_parent(self, track: str, key: str) -> None:
        stored = Path(api.load_sources()["roadmap_docs_dir"]) / f"{track}.json"
        if not stored.is_file():
            self.skipTest(f"no stored {track} snapshot here ({stored}); the fixture case covers it")
        projector, sources = api.projector_for(track)
        self.assertTrue(api._owned(json.loads(stored.read_text(encoding="utf-8")), projector, sources),
                        f"the real {track} snapshot must stay eligible under the default sources")
        self.sources_file.write_text(json.dumps({key: str(Path(sources[key]).parent)}), encoding="utf-8")
        projector, parent_sources = api.projector_for(track)
        self.assertFalse(projector.present(parent_sources))
        self.assertEqual(get_json("/doc", f"track={track}"), (404, {"error": "no roadmap reported yet"}))

    def test_codex_reproduction_kinsim(self) -> None:
        self.check_parent("kinsim", "kinsim_curriculum_dir")

    def test_codex_reproduction_rig(self) -> None:
        self.check_parent("rig", "rig_loop_dir")


if __name__ == "__main__":
    unittest.main()
