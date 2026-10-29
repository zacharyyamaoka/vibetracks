"""The RobotDx track's lag KPI: the newest ``bench/classic/*.json`` becomes the headline, no file means "no reading".

    python3 -m pytest -q tests/test_robotdx_classic.py          (from the repo root)

Zach, 2026-10-29: "being able to not lag out and stay current even under load from lots of data is super important ...
One metric I think is like how far behind the actual time stamp are you running. ideally its real time."

The ruler is ``fixtures/robotdx_classic`` (three synthetic bench files, its README says which is which). Every expected
number is read off those files by hand, never off the publisher: the headline must equal the newest file's
``loaded`` ``lag_ms.p95`` (820), and the fold is the real ``vt state`` over a one-track space, so "the headline" is
what the page shows.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from vibetracks.benches import robotdx_classic as bench
from vibetracks.core import rules, state

REPO = Path(__file__).resolve().parents[1]
FIXTURE = REPO / "fixtures" / "robotdx_classic" / "bench" / "classic"
HOST = "b55e9683-7854-4121-a56a-9bae7c3ab1da"
NOTE = """---
vibe-track: 1
vibe-id: robotdx
vibe-title: RobotDx
vibe-kpi: [producers/robotdx-classic]
vibe-headline: lag_p95_loaded_ms
---

# RobotDx
"""


class Space(unittest.TestCase):
    """A one-track space whose producer folder this test publishes into."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "space" / "tracks").mkdir(parents=True)
        (self.root / "space" / "space.yaml").write_text(
            f"schema: vt-space/1\nname: demo\ntitle: Demo\nowner: owner@example.com\nowner_hosts: [{HOST}]\n", encoding="utf-8")
        (self.root / "space" / "tracks" / "robotdx.md").write_text(NOTE, encoding="utf-8")
        self.out = self.root / "space" / "producers" / "robotdx-classic"
        self.empty = self.root / "bench" / "classic"
        self.empty.mkdir(parents=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def compute(self) -> dict:
        ctx = state.Context(now=rules.parse_ts("2026-10-29T19:00:00Z"), host=HOST, host_name="ws",
                            person="owner@example.com", vt="0.4.0", home="demo",
                            spaces=[state.Space("demo", self.root / "space", HOST)], local_dir=None, hosts={HOST: "ws"})
        return state.compute(ctx)

    def track(self) -> dict:
        return self.compute()["tracks"]["robotdx"]

    def headline(self) -> dict | None:
        """The row the Overview shows for the track: ``state.json``'s ``tracks[].headline``."""

        return next(t for t in self.compute()["state"]["tracks"] if t["id"] == "robotdx")["headline"]


class HeadlineTest(Space):
    def test_the_newest_bench_file_is_the_headline_and_it_is_the_loaded_lag_p95(self) -> None:
        bench.publish(bench.Source.from_folder(FIXTURE), self.out)
        head = self.headline()
        self.assertEqual((head["kpi"], head["value"]), ("lag_p95_loaded_ms", 820.0), "2026-10-29 beats 2026-10-27 (430)")
        self.assertEqual(head["t"], "2026-10-29T00:00:00+00:00", "the file name's date: the file carries no t")

    def test_a_folder_with_no_bench_file_reads_no_reading_never_zero(self) -> None:
        published = bench.publish(bench.Source.from_folder(self.empty), self.out)
        self.assertIsNone(published.newest)
        self.assertFalse((self.out / "kpi_series.jsonl").exists(), "nothing measured: nothing written")
        head = self.headline()
        self.assertTrue(head is None or head["value"] is None, f"no reading is null, never 0: {head}")

    def test_a_file_that_is_not_a_reading_is_skipped_and_never_read_as_zero(self) -> None:
        source = bench.Source.from_folder(FIXTURE)
        found, skipped = bench.readings(source)
        self.assertEqual([r.name for r in found], ["2026-10-27-0f0f0f0-run.json", "2026-10-29-abc1234-run.json"])
        self.assertEqual(skipped, ["2026-10-28-bad-run.json"])

    def test_the_headline_is_the_catalogs_declared_one_with_its_target(self) -> None:
        bench.publish(bench.Source.from_folder(FIXTURE), self.out)
        catalog = json.loads((self.out / "kpi_catalog.json").read_text(encoding="utf-8"))
        headline = next(k for k in catalog["kpis"] if k["id"] == bench.HEADLINE)
        self.assertEqual((headline["level"], headline["direction"], headline["target"], headline["unit"]),
                         (0, "lower", 250, "ms"))


class GatesTest(Space):
    def test_the_four_gates_are_judged_on_the_newest_loaded_run(self) -> None:
        bench.publish(bench.Source.from_folder(FIXTURE), self.out)
        gates = {g["id"]: g["pass"] for g in self.track()["gates"]}
        # newest file: lag 820 (>= 250), 7.5 long tasks a minute (> 0), frame p95 48.5 (>= 33), heard jitter 210 (>= 150)
        self.assertEqual(gates, {"lag_under_250ms": False, "no_long_tasks": False, "frame_under_33ms": False,
                                 "heard_jitter_under_150ms": False})

    def test_a_gate_follows_the_newest_run_not_the_best_one(self) -> None:
        only_old = bench.Source([f for f in bench.Source.from_folder(FIXTURE).files if "10-27" in f[0]])
        bench.publish(only_old, self.out)
        gates = {g["id"]: g["pass"] for g in self.track()["gates"]}
        # 10-27 alone: lag 430 fails, but 0 long tasks, frame p95 30 and jitter 100 pass; with 10-29 added all four fail
        self.assertEqual(gates, {"lag_under_250ms": False, "no_long_tasks": True, "frame_under_33ms": True,
                                 "heard_jitter_under_150ms": True})


class PublishTest(Space):
    def test_publishing_twice_changes_nothing(self) -> None:
        source = bench.Source.from_folder(FIXTURE)
        bench.publish(source, self.out)
        first = {p.name: p.read_bytes() for p in self.out.iterdir()}
        again = bench.publish(source, self.out)
        self.assertEqual((again.catalog_changed, again.appended), (False, 0))
        self.assertEqual({p.name: p.read_bytes() for p in self.out.iterdir()}, first)

    def test_units_follow_the_catalog_bytes_to_kb_and_mb(self) -> None:
        reading = bench.newest(bench.Source.from_folder(FIXTURE))
        assert reading is not None
        self.assertEqual((reading.values["sse_kb_per_min_loaded"], reading.values["heap_growth_mb_loaded"]), (4800.0, 12.5))

    def test_a_top_level_loaded_object_is_read_like_a_results_entry(self) -> None:
        text = json.dumps({"loaded": {"lag_ms": {"p95": 123.0}}})
        reading = bench.read_file("2026-10-30-xyz-run.json", text)
        assert reading is not None
        self.assertEqual(reading.values[bench.HEADLINE], 123.0)
        self.assertIsNone(reading.values["frame_p95_loaded_ms"], "absent in the file: null, never 0")

    def test_the_written_catalog_and_series_pass_the_strict_schemas(self) -> None:
        from vibetracks.core import schema  # noqa: PLC0415

        bench.publish(bench.Source.from_folder(FIXTURE), self.out)
        catalog = json.loads((self.out / "kpi_catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(schema.validator("vt-kpi-catalog-1").errors(catalog), [])
        points = schema.validator("vt-kpi-point-1")
        for line in (self.out / "kpi_series.jsonl").read_text(encoding="utf-8").splitlines():
            self.assertEqual(points.errors(json.loads(line)), [], line)


if __name__ == "__main__":
    unittest.main()
