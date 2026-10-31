"""Live tests from tests/test_dashboard_adapter_grasping.py (lane I, PEP 0011 §10.4: the gate runs fixtures only).

They read this machine's real data, so they run only in the non-gate live suite:

    VT_LIVE=1 python3 -m pytest -q tests/live/test_dashboard_adapter_grasping_real.py

Moved unchanged: RaceTest, LiveSmokeTest. Step 3.1 takes them on to vibetracks-bam with their track.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_dashboard_adapter_grasping import bench_sources, work_track
from test_grasp_bench_bridge_snapshot import ENRICHED, SPARSE, make_real_bench
from vibetracks.dashboard import registry
from vibetracks.dashboard.adapters import base, grasping
from vibetracks.sources import load_sources


REPO = Path(__file__).resolve().parents[2]   # tests/live/ -> the repo


#: True when every run row the page shows as clearing a gate carries the measurements that clearing needs.
def gate_claims_have_measurements(test: unittest.TestCase, track: dict) -> None:
    runs = [item for items in track["evidence"]["by_iteration"].values() for item in items if item["kind"] == "run"]
    for item in runs:
        if item["status"] in ("pass", "provisional"):
            test.assertIsNotNone(item["metrics"].get("top-1 (%)"), item)
            test.assertIsNotNone(item["metrics"].get("Wilson LB (%)"), item)
    for point in next(k for k in track["kpis"] if k["id"] == "envs_beaten")["values"]:
        if point["measured"] and point["value"]:
            beaten = [item for item in runs if item["status"] == "pass" and item["id"] in point["evidence"]]
            test.assertTrue(beaten, f"{point['value']} beaten with no passing run row beside it: {point}")


# WHY from the sources map and not a pinned path: the pinned worktree (grasping-agent-roadmap-ab12d8) was swept on
# Oct 6-10 and every live check here skipped silently; the map is what the dashboard itself reads.
LIVE_BENCH = Path(load_sources()["grasping_bench_dir"])


@unittest.skipUnless((LIVE_BENCH / ".venv" / "bin" / "python").exists(), f"no bench venv at {LIVE_BENCH}")
class RaceTest(unittest.TestCase):
    """Codex r3 finding 2 through the REAL adapter and the REAL bridge, on a verbatim copy of the live bench.

    The ledger holds one legacy sparse row (no value, no ci_lo); its enriched form clears toy/xy_rz on the frozen protocol.
    A writer swaps one form for the other just before the bench's subprocess starts, i.e. between the adapter's read and
    the bench's. On e0bd8e5 the adapter showed the sparse row (no Top-1, no Wilson LB) beside the bench's "toy/x
    beaten" for the enriched one (toy/x then; toy/xy_rz since toy/x became a v5 canary). The page may show either version, or no verdict, but never one beside the other.
    """

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.bench = make_real_bench(Path(self.tmp.name) / "bench")
        self.sources = bench_sources(self.bench)
        self.ledger = Path(self.sources["grasping_ledger"])
        self.sparse = json.dumps(SPARSE).encode("utf-8") + b"\n"
        self.enriched = json.dumps(ENRICHED).encode("utf-8") + b"\n"
        self.ledger.write_bytes(self.sparse)
        self.real_run = subprocess.run

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def build(self, rewrite) -> dict:
        """build_track with ``rewrite(call_number)`` run just before each bench subprocess (git calls untouched)."""

        calls = {"n": 0}

        def writer(args, *rest, **kwargs):
            if "-c" in args and str(args[0]).endswith("python"):
                calls["n"] += 1
                rewrite(calls["n"])
            return self.real_run(args, *rest, **kwargs)

        with mock.patch("vibetracks.benches.grasp_bench_bridge.subprocess.run", side_effect=writer):
            track = grasping.build_track(work_track(), dict(self.sources))
        self.assertEqual(base.problems(track), [])
        return track

    def kpi(self, track: dict, kpi_id: str) -> dict:
        return next(k for k in track["kpis"] if k["id"] == kpi_id)

    def test_the_two_forms_differ_in_the_bench_verdict(self) -> None:
        # The fixture must discriminate: undisturbed, the sparse row beats nothing and the enriched one beats toy/xy_rz.
        sparse = self.build(lambda n: None)
        self.ledger.write_bytes(self.enriched)
        enriched = self.build(lambda n: None)
        self.assertEqual(self.kpi(sparse, "envs_beaten")["values"][-1]["value"], 0.0)
        self.assertEqual(self.kpi(enriched, "envs_beaten")["values"][-1]["value"], 1.0)
        for track in (sparse, enriched):
            gate_claims_have_measurements(self, track)

    def test_a_row_enriched_after_the_read_never_shows_a_verdict_beside_the_sparse_row(self) -> None:
        def enrich_once(call: int) -> None:
            if call == 1:
                self.ledger.write_bytes(self.enriched)

        track = self.build(enrich_once)
        gate_claims_have_measurements(self, track)
        # The adapter read again and judged the enriched bytes it then displayed.
        last = self.kpi(track, "envs_beaten")["values"][-1]
        self.assertEqual(last["value"], 1.0, last)
        run = next(item for items in track["evidence"]["by_iteration"].values() for item in items if item["kind"] == "run")
        self.assertEqual((run["status"], run["metrics"]["top-1 (%)"]), ("pass", 98.3))
        self.assertEqual(track["source"]["bench_verdict"]["attempts"], 2)

    def test_a_ledger_that_keeps_moving_gives_no_verdict_rather_than_a_mixed_one(self) -> None:
        def flip(call: int) -> None:
            current = self.ledger.read_bytes()
            self.ledger.write_bytes(self.enriched if current == self.sparse else self.sparse)

        track = self.build(flip)
        gate_claims_have_measurements(self, track)
        north = self.kpi(track, track["north_star"])
        self.assertEqual(track["north_star"], "envs_beaten")
        for point in north["values"]:
            self.assertIsNone(point["value"], point)
            self.assertFalse(point["measured"])
            self.assertIn(grasping.LEDGER_CHANGED, point["note"])
        self.assertEqual(north["status"], {"word": "bench verdict unavailable", "tone": "warn"})


LIVE = load_sources()


LIVE_TRACK = next((t for t in registry.load_registry(REPO / "workspace") if t.id == "grasping"), None)


LIVE_SOURCES = {key: LIVE[key] for key in (LIVE_TRACK.sources if LIVE_TRACK else []) if key in LIVE}


LIVE_LEDGER = Path(LIVE_SOURCES.get("grasping_ledger", "/nonexistent"))


LIVE_PYTHON = Path(LIVE_SOURCES.get("grasping_bench_python", "/nonexistent"))


@unittest.skipUnless(LIVE_LEDGER.is_file() and LIVE_PYTHON.is_file(), f"grasp bench not on this machine: {LIVE_LEDGER}")
class LiveSmokeTest(unittest.TestCase):
    def test_live_ledger_builds_and_agrees_with_the_bench_gallery(self) -> None:
        track = grasping.build_track(LIVE_TRACK, dict(LIVE_SOURCES))
        self.assertEqual(base.problems(track), [])
        self.assertTrue(track["source"]["bench_verdict"]["ok"], track["source"]["bench_verdict"])
        self.assertTrue(track["iterations"])
        self.assertGreaterEqual(len(track["kpis"]), 4)
        beaten_kpi = next(k for k in track["kpis"] if k["id"] == "envs_beaten")
        # WHY the record column is left out: it carries values, not verdicts, so its north star is null by design
        judged = [v for v in beaten_kpi["values"] if not v["iteration"].startswith("record")]
        self.assertTrue(judged and all(v["value"] is not None for v in judged), beaten_kpi["values"])
        # Independent oracle: the bench's own gallery.env_verdict in the bench's own venv, written here and not
        # through the bridge, over exactly the rows the adapter read (the ledger may have grown since the build).
        run_ids = [item["id"] for items in track["evidence"]["by_iteration"].values() for item in items
                   if item["kind"] == "run"]
        script = ("import json, sys\nfrom grasp_bench import gallery, curriculum\nfrom grasp_bench.ledger import Ledger\n"
                  "wanted = set(json.load(sys.stdin))\n"
                  f"runs = [r for r in Ledger({str(LIVE_LEDGER.parent)!r}).load_runs() if r.run_id in wanted]\n"
                  "heads = gallery.headline_runs(runs)\n"
                  "print(json.dumps([e for e in curriculum.GATES if gallery.env_verdict(e, heads)[0]]))\n")
        env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
        # WHY fail and never skip from here on (audit 2026-10-04, finding 12): the prerequisites (ledger, venv) are
        # present, so an import error, a nonzero exit or a timeout is the oracle breaking, and a skip would let a warm
        # bridge cache keep this test green while nothing independent checks the north star any more.
        try:
            done = subprocess.run([str(LIVE_PYTHON), "-c", script], cwd=LIVE_PYTHON.parents[2],
                                  input=json.dumps(run_ids), capture_output=True, text=True, timeout=120, env=env,
                                  check=False)
        except (OSError, subprocess.SubprocessError) as error:
            self.fail(f"the bench's own gallery did not run although its venv and ledger exist: {error!r}")
        self.assertEqual(done.returncode, 0, f"the bench's own gallery exited {done.returncode}: {done.stderr}")
        lines = done.stdout.strip().splitlines()
        self.assertTrue(lines, f"the bench's own gallery printed nothing: {done.stderr}")
        gallery_beaten = json.loads(lines[-1])
        last = beaten_kpi["values"][-1]
        self.assertEqual(last["value"], float(len(gallery_beaten)))
        names = [env_id.split("/", 1)[1] for env_id in gallery_beaten]
        expected = ("beaten: " + ", ".join(names)) if names else "none beaten yet"
        self.assertEqual(last["note"].split(" · ")[0], expected)


if __name__ == "__main__":
    unittest.main()
