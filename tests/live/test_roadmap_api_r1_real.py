"""Live tests from tests/test_roadmap_api_r1.py (lane I, PEP 0011 §10.4: the gate runs fixtures only).

They read this machine's real data, so they run only in the non-gate live suite:

    VT_LIVE=1 python3 -m pytest -q tests/live/test_roadmap_api_r1_real.py

Moved unchanged: V03RealWorkspaceTest, V07CodexReproductionTest. Step 3.1 takes them on to vibetracks-bam with their track.
"""

from __future__ import annotations

import json
import os
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

from test_roadmap_api_r1 import SCHEMA, WORKSPACE
from test_roadmap_live import clear_caches, get, get_json
from vibetracks.roadmap import api
from vibetracks.roadmap.projector import grasping as grasping_projector


class V07CodexReproductionTest(unittest.TestCase):
    """The real grasp bench through this machine's default sources, with no registry; skipped where it is absent."""

    def setUp(self) -> None:
        clear_caches()
        self.addCleanup(clear_caches)
        patcher = mock.patch.dict(os.environ, {"VIBETRACKS_WORKSPACE": "/nonexistent-vibetracks-workspace"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_codex_reproduction_ledger_protocol_metadata_is_403(self) -> None:
        """Codex V07: a ledger row's ``protocol.extra_metadata`` naming /etc/hostname, through the real grasping projector."""

        sources = api.load_sources()
        live = api.projector_for("grasping")
        if live is None or not live[0].present(live[1]):
            self.skipTest(f"the grasping loop is not on this machine ({sources.get('grasp_bench_dir')})")
        if not os.path.isfile("/etc/hostname"):
            self.skipTest("/etc/hostname does not exist here")
        ledger = Path(live[1].get("grasp_bench_out") or Path(live[1]["grasp_bench_dir"]) / "out") / "ledger" / "runs.jsonl"
        if not (ledger.is_file() and ledger.read_bytes().strip()):
            # WHY: the injection rides on ledger rows; with none (the Oct 10 evidence rebuild) nothing could reach the doc.
            self.skipTest(f"the grasping loop's ledger has no rows yet ({ledger})")
        injected = {"path": "/etc/hostname", "abs": "/etc/hostname"}
        real_read = grasping_projector.read_ledger

        def read_ledger(*args, **kwargs):  # the projector reads rows and their line digests together (Codex A01)
            rows, digests = real_read(*args, **kwargs)
            for row in rows:
                protocol = row.get("protocol") if isinstance(row.get("protocol"), dict) else {}
                row["protocol"] = {**protocol, "extra_metadata": dict(injected)}
            return rows, digests

        with mock.patch.object(grasping_projector, "read_ledger", read_ledger):
            status, body = get("/doc", "track=grasping")
            self.assertEqual(status, 200, body[:500])
            self.assertIn('"extra_metadata": {\n', body.decode("utf-8"), "the injected row reached the document")
            status, evidence = get_json("/evidence", f"track=grasping&path={quote('/etc/hostname', safe='')}")
        self.assertEqual(status, 403, evidence)


class V03RealWorkspaceTest(unittest.TestCase):
    """The dashboard's own workspace registry, with this machine's default sources (Codex V03)."""

    def setUp(self) -> None:
        clear_caches()
        self.addCleanup(clear_caches)
        patcher = mock.patch.dict(os.environ, {"VIBETRACKS_WORKSPACE": str(WORKSPACE)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def check(self, track: str) -> None:
        live = api.projector_for(track)
        self.assertIsNotNone(live, f"workspace/tracks/{track}.md registers no projector")
        if not live[0].present(live[1]):
            self.skipTest(f"the {track} loop's sources are not on this machine")
        status, body = get("/doc", f"track={track}")
        self.assertEqual(status, 200, body[:500])
        document = json.loads(body)
        self.assertEqual((document["schema"], document["loop"]), (SCHEMA, track))
        self.assertFalse([warning for warning in document["warnings"] if warning.startswith("stale")], document["warnings"])

    def test_grasping(self) -> None:
        self.check("grasping")

    def test_detection(self) -> None:
        self.check("detection")


if __name__ == "__main__":
    unittest.main()
