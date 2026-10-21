"""Live tests from tests/test_roadmap_live.py (lane I, PEP 0011 §10.4: the gate runs fixtures only).

They read this machine's real data, so they run only in the non-gate live suite:

    VT_LIVE=1 python3 -m pytest -q tests/live/test_roadmap_live_real.py

Moved unchanged: RealLoopsSmokeTest. Step 3.1 takes them on to vibetracks-bam with their track.
"""

from __future__ import annotations

import json
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from test_roadmap_live import SCHEMA, clear_caches, get
from vibetracks.sources import load_sources


class RealLoopsSmokeTest(unittest.TestCase):
    """The real loops on this machine, read through the default sources map; skipped where they are absent."""

    def setUp(self) -> None:
        clear_caches()
        self.addCleanup(clear_caches)

    def check(self, track: str, present: Path) -> None:
        if not present.is_file():
            self.skipTest(f"the {track} loop is not on this machine ({present})")
        before = datetime.now(timezone.utc).replace(microsecond=0)
        started = time.monotonic()
        status, body = get("/doc", f"track={track}")
        elapsed = time.monotonic() - started
        self.assertEqual(status, 200, body[:500])
        document = json.loads(body)
        self.assertEqual((document["schema"], document["loop"]), (SCHEMA, track))
        generated = datetime.fromisoformat(document["generated_at"])
        self.assertTrue(before <= generated <= datetime.now(timezone.utc) + timedelta(seconds=1), document["generated_at"])
        self.assertFalse([warning for warning in document["warnings"] if warning.startswith("stale")], document["warnings"])
        started = time.monotonic()
        self.assertEqual(get("/doc", f"track={track}")[1], body)
        cached = time.monotonic() - started
        print(f"\n[roadmap live] {track}: projected in {elapsed:.1f}s, served from the cache in {cached * 1000:.0f}ms")

    def test_kinsim(self) -> None:
        self.check("kinsim", Path(load_sources()["kinsim_curriculum_dir"]) / "curriculum.json")

    def test_rig(self) -> None:
        self.check("rig", Path(load_sources()["rig_loop_dir"]) / "ladder.json")


if __name__ == "__main__":
    unittest.main()
