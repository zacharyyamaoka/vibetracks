"""The live-data half of tests/test_grasp_bench_bridge_witnesses.py, moved out of the gate (lane I, PEP 0011 §10.4, P8:
the gate runs fixtures only).

This one test runs the LIVE grasp bench (its venv, its src/grasp_bench) and runs only in the non-gate live suite:

    VT_LIVE=1 python3 -m pytest -q tests/live/test_grasp_bench_bridge_witnesses_real.py

It moved unchanged out of VerdictV2WitnessTest; 3.1 moves it on to vibetracks-bam with grasping.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from test_grasp_bench_bridge_witnesses import Doctored
from vibetracks.benches import grasp_bench_bridge
from vibetracks.sources import load_sources

# WHY from the sources map and not a pinned path: the pinned worktree (grasping-agent-roadmap-ab12d8) was swept on
# Oct 6-10 and every live check here skipped silently; the map is what the dashboard itself reads.
LIVE_BENCH = Path(load_sources()["grasping_bench_dir"])
LIVE_PYTHON = LIVE_BENCH / ".venv" / "bin" / "python"


class VerdictV2LiveWitnessTest(unittest.TestCase):
    @unittest.skipUnless(LIVE_PYTHON.exists(), f"no bench venv at {LIVE_PYTHON}")
    def test_the_pinned_set_is_what_a_real_run_of_the_live_bench_imports(self) -> None:
        seen: list[dict[str, Any]] = []

        def keep(doc: dict[str, Any], code: Path) -> dict[str, Any]:
            seen.append(doc)
            return doc

        with tempfile.TemporaryDirectory() as folder:
            # WHY an empty ledger in a scratch out root: the import graph is the code's, not the data's, so this pin is
            # checked against a real run of the live bench even while its own ledger is being rebuilt.
            out = Path(folder) / "out"
            (out / "ledger").mkdir(parents=True)
            (out / "ledger" / "runs.jsonl").write_bytes(b"")
            doctored = Doctored(keep, (LIVE_BENCH / "src" / "grasp_bench").resolve())
            with mock.patch.object(grasp_bench_bridge.subprocess, "run", side_effect=doctored):
                result = grasp_bench_bridge.verdict(LIVE_BENCH, out_dir=out, cache_dir=Path(folder) / "cache")
        self.assertIsNone(result["error"], result["error"])
        # WHY a subset and not equality: a new import in the bench is still stamped for the cache and placed inside
        # src/grasp_bench; only losing a pinned witness (or importing it from elsewhere) refuses the verdict.
        self.assertLessEqual(set(grasp_bench_bridge.REQUIRED_MODULES), set(seen[0]["modules"]))
        self.assertEqual(set(grasp_bench_bridge.REQUIRED_MODULES),
                         {"__init__", "contracts", "curriculum", "gallery", "grasp", "ledger", "registry", "runner",
                          "stats"})


if __name__ == "__main__":
    unittest.main()
