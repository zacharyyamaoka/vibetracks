"""Live tests from tests/test_grasp_bench_bridge.py (lane I, PEP 0011 §10.4: the gate runs fixtures only).

They read this machine's real data, so they run only in the non-gate live suite:

    VT_LIVE=1 python3 -m pytest -q tests/live/test_grasp_bench_bridge_real.py

Moved unchanged: LiveBenchTest. Step 3.1 takes them on to vibetracks-bam with their track.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_grasp_bench_bridge import raw_lines
from vibetracks.benches import grasp_bench_bridge
from vibetracks.sources import load_sources


# WHY from the sources map and not a pinned path: the pinned worktree (grasping-agent-roadmap-ab12d8) was swept on
# Oct 6-10 and every live check here skipped silently; the map is what the dashboard itself reads.
LIVE_BENCH = Path(load_sources()["grasping_bench_dir"])


LIVE_PYTHON = LIVE_BENCH / ".venv" / "bin" / "python"


LIVE_OUT = Path(load_sources()["grasping_out_dir"])


LIVE_LEDGER = LIVE_OUT / "ledger" / "runs.jsonl"


REPORT_BY_THE_BENCH_ITSELF = r'''
import json
from grasp_bench import curriculum, gallery
from grasp_bench.ledger import Ledger
runs = Ledger(__import__("sys").argv[1]).load_runs()
heads = gallery.headline_runs(runs)
print(json.dumps({"beaten": sorted(env for env in curriculum.GATES if gallery.env_verdict(env, heads)[0]),
                  "rows": len(runs), "headline": sorted(heads)}))
'''


@unittest.skipUnless(LIVE_PYTHON.exists() and LIVE_LEDGER.is_file(), f"no bench venv at {LIVE_PYTHON} or ledger at {LIVE_LEDGER}")
class LiveBenchTest(unittest.TestCase):
    def test_the_verdict_is_what_the_bench_reports_itself(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            cache = Path(folder) / "cache"
            result = grasp_bench_bridge.verdict(LIVE_BENCH, out_dir=LIVE_OUT, cache_dir=cache)
            self.assertIsNone(result["error"], result["error"])

            env = {name: value for name, value in os.environ.items()
                   if name not in ("VIRTUAL_ENV", "PYTHONPATH", "PYTHONHOME")}
            done = subprocess.run([str(LIVE_PYTHON), "-I", "-c", REPORT_BY_THE_BENCH_ITSELF, str(LIVE_OUT / "ledger")], cwd=LIVE_BENCH, env=env,
                                  capture_output=True, text=True, check=True)
            own = json.loads(done.stdout.strip().splitlines()[-1])
            self.assertEqual(sorted(env_id for env_id, env_row in result["envs"].items() if env_row["beaten"]),
                             own["beaten"])
            self.assertEqual(sorted(result["headline"]), own["headline"])
            self.assertEqual(len(result["runs"]), own["rows"])
            self.assertTrue(result["runs"])
            for run_id, run in result["runs"].items():
                self.assertIsInstance(run["gap"], str, run_id)
                self.assertIsInstance(run["frozen"], bool)
                self.assertIsInstance(run["privileged"], bool)
            for env_row in result["envs"].values():
                self.assertTrue(env_row["best_run"] is None or env_row["best_run"] in result["runs"])
            self.assertTrue(all(run_id in result["runs"] for run_id in result["headline"].values()))

            # WHY read after the call and compare only indices that existed: the ledger is append-only and live.
            lines = raw_lines(LIVE_LEDGER)
            checked = 0
            for run_id, run in result["runs"].items():
                if int(run_id) < len(lines):
                    self.assertEqual(run["line_sha256"], hashlib.sha256(lines[int(run_id)]).hexdigest(), run_id)
                    checked += 1
            self.assertEqual(checked, len(result["runs"]), "every judged row was still in the file")

            self.assertTrue((cache / grasp_bench_bridge.VERDICT_CACHE_NAME).is_file())
            again = grasp_bench_bridge.verdict(LIVE_BENCH, out_dir=LIVE_OUT, cache_dir=cache)
            self.assertEqual(again, result)


if __name__ == "__main__":
    unittest.main()
