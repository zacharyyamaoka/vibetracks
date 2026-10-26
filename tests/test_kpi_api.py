"""Runs in, KPIs out (docs/peps/0005): the vt-kpi/1 loader, the aggregates, the /kpi routes, the ruckig importer, /media.

The aggregate oracles are worked out by hand in the comments beside them; the route tests read the committed synthetic
fixture (``tests/fixtures/kpi``, written by ``scripts/make_kpi_fixture.py``) through ``handle`` exactly as the old
dashboard page's mount called it (method, subpath, parsed query, headers), against a temporary workspace whose notes
bind it with ``vibe-kpi``.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from vibetracks.kpi import aggregate
from vibetracks.kpi.api import handle, handle_media
from vibetracks.kpi.loader import kpi_set, when

REPO = Path(__file__).resolve().parents[1]
FIXTURE = REPO / "tests" / "fixtures" / "kpi" / "synthetic"
RUCKIG = REPO / "tests" / "fixtures" / "kpi" / "ruckig_history_sample.jsonl"


def note(track_id: str, kpi: str | None, kind: str = "worktrack") -> str:
    line = f"vibe-kpi: {json.dumps(kpi)}\n" if kpi else ""
    return (f"---\nvibe-track: {kind}\nvibe-id: {track_id}\nvibe-title: {track_id}\nvibe-status: running\n"
            f"vibe-priority: 1\nvibe-sources: []\n{line}---\n\n# {track_id}\n\nA test track.\n")


def call(route: str, **query: str):
    status, headers, body = handle("GET", route, {k: [v] for k, v in query.items()}, {})
    return status, json.loads(b"".join(body))


def media(path: str, track: str = "syn", headers: dict | None = None):
    status, out_headers, body = handle_media("GET", "", {"track": [track], "path": [path]}, headers or {})
    return status, out_headers, b"".join(body)


def series_points(kpi: str) -> list[dict]:
    rows = [json.loads(line) for line in (FIXTURE / "kpi_series.jsonl").read_text().splitlines() if line.strip()]
    return [p for p in rows if p["kpi"] == kpi and not p.get("slice") and (p.get("labels") or {}).get("role") != "reference"]


class AggregateOracleTest(unittest.TestCase):
    """Three runs, two envs; every expected number below is worked by hand."""

    RUNS = [
        {"run_id": "A", "facets": {"env": "x"}, "metrics": {"attempts": 10, "successes": 7, "compute_s_sum": 25.0}},
        {"run_id": "B", "facets": {"env": "x"}, "metrics": {"attempts": 10, "successes": 5, "compute_s_sum": 15.0}},
        {"run_id": "C", "facets": {"env": "y"}, "metrics": {"attempts": 5, "successes": 1, "compute_s_sum": 10.0}},
    ]
    KPIS = {
        "sr": {"id": "sr", "aggregate": {"op": "ratio", "num": "successes", "den": "attempts", "times": 1, "stratify_by": "env"}},
        "sr_pooled": {"id": "sr_pooled", "aggregate": {"op": "ratio", "num": "successes", "den": "attempts"}},
        "cm": {"id": "cm", "aggregate": {"op": "ratio", "num": "compute_s_sum", "den": "attempts", "times": 1, "stratify_by": None}},
        "sppm": {"id": "sppm", "aggregate": {"op": "quotient", "num": "sr", "den": "cm", "times": 60}},
        "sppm_pooled": {"id": "sppm_pooled", "aggregate": {"op": "quotient", "num": "sr_pooled", "den": "cm", "times": 60}},
        "p95": {"id": "p95"},
    }

    def test_ratio(self) -> None:
        # (7 + 5 + 1) / (10 + 10 + 5) = 13 / 25 = 0.52
        self.assertAlmostEqual(aggregate.evaluate("sr_pooled", self.KPIS, self.RUNS).value, 0.52, places=12)
        # (25 + 15 + 10) / 25 = 2.0
        self.assertAlmostEqual(aggregate.evaluate("cm", self.KPIS, self.RUNS).value, 2.0, places=12)

    def test_stratified_ratio(self) -> None:
        # env x: 12 / 20 = 0.6; env y: 1 / 5 = 0.2; equal-weighted mean (0.6 + 0.2) / 2 = 0.4 (pooled would be 0.52)
        result = aggregate.evaluate("sr", self.KPIS, self.RUNS)
        self.assertAlmostEqual(result.value, 0.4, places=12)
        self.assertEqual(result.n_runs, 3)
        self.assertAlmostEqual(result.parts["strata"]["x"], 0.6, places=12)
        self.assertAlmostEqual(result.parts["strata"]["y"], 0.2, places=12)

    def test_quotient(self) -> None:
        # 60 × 0.4 / 2.0 = 12.0, and pooled 60 × 0.52 / 2.0 = 15.6
        self.assertAlmostEqual(aggregate.evaluate("sppm", self.KPIS, self.RUNS).value, 12.0, places=10)
        self.assertAlmostEqual(aggregate.evaluate("sppm_pooled", self.KPIS, self.RUNS).value, 15.6, places=10)
        # on env y alone: 60 × 0.2 / (10 / 5) = 6.0
        self.assertAlmostEqual(aggregate.evaluate("sppm", self.KPIS, self.RUNS[2:]).value, 6.0, places=10)

    def test_missing_is_none_never_zero(self) -> None:
        self.assertIsNone(aggregate.evaluate("sr", self.KPIS, []).value)
        zero = [{"run_id": "Z", "facets": {}, "metrics": {"attempts": 0, "successes": 0, "compute_s_sum": 0.0}}]
        self.assertIsNone(aggregate.evaluate("sppm", self.KPIS, zero).value)
        # a run lacking the numerator is left out of the ratio, not counted as 0 successes: 12 / 20 = 0.6
        partial = self.RUNS[:2] + [{"run_id": "D", "facets": {"env": "x"}, "metrics": {"attempts": 10}}]
        self.assertAlmostEqual(aggregate.evaluate("sr_pooled", self.KPIS, partial).value, 0.6, places=12)
        with self.assertRaises(aggregate.NoAggregate):
            aggregate.evaluate("p95", self.KPIS, self.RUNS)

    def test_slice_by(self) -> None:
        rows = aggregate.slice_by("sppm", self.KPIS, self.RUNS, "env")
        # x: 60 × 0.6 / (40 / 20) = 18.0; y: 60 × 0.2 / 2.0 = 6.0
        self.assertEqual([(r["value"], round(r["kpi_value"], 10), r["n_runs"]) for r in rows], [("x", 18.0, 2), ("y", 6.0, 1)])


class KpiRoutesTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(os.path.realpath(temporary.name))
        space = self.tmp / "workspace"
        (space / "tracks").mkdir(parents=True)
        for name in ("Agent work.vtdash", "Work tracks.vibetrack"):
            shutil.copy(REPO / "workspace" / name, space / name)
        # A producer whose root holds a symlink that escapes it.
        self.prod = self.tmp / "prod"
        (self.prod / "kpi").mkdir(parents=True)
        shutil.copy(FIXTURE / "kpi_catalog.json", self.prod / "kpi" / "kpi_catalog.json")
        (self.tmp / "outside").mkdir()
        shutil.copy(FIXTURE / "media" / "scene-1.png", self.tmp / "outside" / "secret.png")
        os.symlink(self.tmp / "outside" / "secret.png", self.prod / "escape.png")
        shutil.copy(FIXTURE / "media" / "scene-2.png", self.prod / "inside.png")
        notes = {"syn": str(FIXTURE), "plain": None, "ruck": f"ruckig-history:{RUCKIG}", "link": str(self.prod / "kpi"),
                 "both": [str(FIXTURE), f"ruckig-history:{RUCKIG}"]}
        for track_id, kpi in notes.items():
            # ruck is a home-only note (vibe-track: activity), as workspace/tracks/ruckig.md is: no adapter.
            text = note(track_id, kpi if isinstance(kpi, str) or kpi is None else None,
                        "activity" if track_id == "ruck" else "worktrack")
            if isinstance(kpi, list):
                text = text.replace("vibe-sources: []\n", "vibe-sources: []\nvibe-kpi: " + json.dumps(kpi) + "\n")
            (space / "tracks" / f"{track_id}.md").write_text(text, encoding="utf-8")
        patcher = mock.patch.dict(os.environ, {"VIBETRACKS_WORKSPACE": str(space)})
        patcher.start()
        self.addCleanup(patcher.stop)

    # ---------------------------------------------------------------- loading
    def test_loading_the_fixture(self) -> None:
        ks = kpi_set([str(FIXTURE)])
        self.assertEqual(sorted(ks.kpis), ["compute_mean_s", "compute_p95_s", "sppm", "success_rate"])
        self.assertEqual(len(ks.runs), 120)
        self.assertEqual(len(series_points("sppm")), 40)
        self.assertEqual(ks.problems, [])
        self.assertEqual(ks.roots, [FIXTURE.parent])
        self.assertIs(kpi_set([str(FIXTURE)]), ks, "an unchanged source is served from the mtime cache")

    def test_doc(self) -> None:
        status, doc = call("/doc", track="syn")
        self.assertEqual(status, 200)
        self.assertEqual(doc["track"], "syn")
        self.assertEqual({p["kpi"] for p in doc["series"]}, {"sppm", "success_rate", "compute_mean_s", "compute_p95_s",
                                                             "gate.success_floor"})
        latest = series_points("sppm")[-1]
        self.assertEqual(doc["summary"]["sppm"]["latest"]["value"], latest["value"])
        self.assertEqual(doc["summary"]["sppm"]["n_points"], 40)
        self.assertEqual(doc["summary"]["sppm"]["reference"]["labels"]["role"], "reference")
        best = max(p["value"] for p in series_points("sppm"))
        self.assertEqual(doc["summary"]["sppm"]["best"]["value"], best)
        self.assertIsNone(next(p for p in doc["series"] if p["kpi"] == "compute_p95_s" and p["value"] is None)["value"])

    # ---------------------------------------------------------------- lane K2
    def test_doc_etag_and_304(self) -> None:
        status, headers, body = handle("GET", "/doc", {"track": ["syn"]}, {})
        self.assertEqual(status, 200)
        etag = headers["ETag"]
        self.assertRegex(etag, r'^"[0-9a-f]{40}"$')
        self.assertEqual(headers["Cache-Control"], "no-cache")
        for sent in (etag, f"W/{etag}", f'"other", {etag}', "*"):
            status, again, body = handle("GET", "/doc", {"track": ["syn"]}, {"If-None-Match": sent})
            self.assertEqual((status, b"".join(body), again["ETag"]), (304, b"", etag), sent)
        # the header is read case-insensitively, as the server hands over http.client headers
        self.assertEqual(handle("GET", "/doc", {"track": ["syn"]}, {"if-none-match": etag})[0], 304)
        self.assertEqual(handle("GET", "/doc", {"track": ["syn"]}, {"If-None-Match": '"stale"'})[0], 200)
        # another query is another document
        self.assertNotEqual(handle("GET", "/doc", {"track": ["syn"], "kpis": ["compute_p95_s"]}, {})[1]["ETag"], etag)

    def test_doc_etag_changes_with_the_sources(self) -> None:
        copy = self.tmp / "copy"
        shutil.copytree(FIXTURE, copy)
        space = Path(os.environ["VIBETRACKS_WORKSPACE"])
        (space / "tracks" / "copy.md").write_text(note("copy", str(copy)), encoding="utf-8")
        status, headers, _ = handle("GET", "/doc", {"track": ["copy"]}, {})
        etag = headers["ETag"]
        self.assertEqual(handle("GET", "/doc", {"track": ["copy"]}, {"If-None-Match": etag})[0], 304)
        series = copy / "kpi_series.jsonl"
        series.write_text(series.read_text() + "\n", encoding="utf-8")
        os.utime(series, ns=(series.stat().st_atime_ns, series.stat().st_mtime_ns + 1_000_000_000))
        status, headers, body = handle("GET", "/doc", {"track": ["copy"]}, {"If-None-Match": etag})
        self.assertEqual(status, 200)
        self.assertNotEqual(headers["ETag"], etag)
        self.assertGreater(len(b"".join(body)), 0)

    def test_doc_activity_is_every_run_with_a_time(self) -> None:
        _, doc = call("/doc", track="syn")
        runs = [json.loads(l) for l in (FIXTURE / "runs_table.jsonl").read_text().splitlines() if l.strip()]
        timed = [r for r in runs if r.get("t")]
        self.assertEqual(len(doc["activity"]), len(timed))
        self.assertEqual({a["run_id"] for a in doc["activity"]}, {r["run_id"] for r in timed})
        self.assertEqual([when(a["t"]) for a in doc["activity"]], sorted(when(a["t"]) for a in doc["activity"]))
        first = next(a for a in doc["activity"] if a["run_id"] == timed[0]["run_id"])
        self.assertEqual(first["lane"], timed[0]["facets"]["lane"])
        self.assertIsNone(first["counted"], "the fixture's runs carry no counted facet: unknown, never False")
        _, ruck = call("/doc", track="ruck")
        self.assertEqual(len(ruck["activity"]), 10)

    def test_reference_follows_the_catalogs_primary_model(self) -> None:
        _, doc = call("/doc", track="syn")
        sppm = next(k for k in doc["catalog"]["kpis"] if k["id"] == "sppm")
        self.assertEqual(sppm["reference"]["primary"], "M1.oracle_exact")
        self.assertIs(sppm["reference"]["is_bound"], False)
        self.assertEqual(sppm["reference_lines"], [{"value": 30.0, "label": "one robot at a 2 s cycle"}])
        rate = next(k for k in doc["catalog"]["kpis"] if k["id"] == "success_rate")
        self.assertIs(rate["reference"]["is_bound"], True)
        # the fixture writes the published oracle (M1.oracle) after the exact one at the same time: the summary's
        # reference is still the primary model's point
        refs = [p for p in doc["series"] if p["kpi"] == "sppm" and not p.get("slice") and p["labels"]["role"] == "reference"]
        self.assertEqual(refs[-1]["labels"]["model"], "M1.oracle")
        self.assertEqual(doc["summary"]["sppm"]["reference"]["labels"]["model"], "M1.oracle_exact")
        # the slow oracle: its computation time is far off the champion's axis (the chart's edge label, lane K2)
        oracle_compute = doc["summary"]["compute_mean_s"]["reference"]["value"]
        self.assertGreater(oracle_compute, 10 * doc["summary"]["compute_mean_s"]["best"]["value"])

    def test_a_bench_version_slice_is_a_slice_never_the_whole_bench(self) -> None:
        _, doc = call("/doc", track="syn")
        sealed = [p for p in doc["series"] if (p.get("slice") or {}).get("bench_version")]
        self.assertEqual({p["kpi"] for p in sealed}, {"sppm", "success_rate"})
        self.assertEqual({p["source"]["bench_version"] for p in sealed}, {"v2"})
        # it lands during bench v3, yet the summary's latest is the whole bench's (v3) and so is every best
        latest = series_points("sppm")[-1]
        self.assertEqual(doc["summary"]["sppm"]["latest"]["bench_version"], "v3")
        self.assertEqual(doc["summary"]["sppm"]["latest"]["value"], latest["value"])
        self.assertEqual(doc["summary"]["sppm"]["n_points"], 40)
        # whole-bench points change bench_version exactly twice (v1 → v2 → v3): the chart's two separators
        versions = [p["source"]["bench_version"] for p in series_points("sppm")]
        self.assertEqual([v for k, v in enumerate(versions) if k == 0 or v != versions[k - 1]], ["v1", "v2", "v3"])

    def test_404_without_vibe_kpi_and_for_unknown_track(self) -> None:
        self.assertEqual(call("/doc", track="plain")[0], 404)
        self.assertEqual(call("/doc", track="nope")[0], 404)
        self.assertEqual(call("/doc")[0], 400)

    # ---------------------------------------------------------------- slice
    def test_slice_whole_population_equals_the_latest_series_point(self) -> None:
        for kpi in ("sppm", "success_rate", "compute_mean_s"):
            latest = series_points(kpi)[-1]
            status, body = call("/slice", track="syn", kpi=kpi, ids=",".join(latest["source"]["run_ids"]))
            self.assertEqual(status, 200)
            self.assertAlmostEqual(body["whole"]["kpi_value"], latest["value"], places=9, msg=kpi)
            self.assertEqual(body["whole"]["n_runs"], len(latest["source"]["run_ids"]))
        # the same through a time window holding exactly those runs
        latest = series_points("sppm")[-1]
        runs = [json.loads(l) for l in (FIXTURE / "runs_table.jsonl").read_text().splitlines()]
        times = [r["t"] for r in runs if r["run_id"] in latest["source"]["run_ids"]]
        status, body = call("/slice", track="syn", kpi="sppm", **{"from": min(times, key=when), "to": latest["t"]})
        self.assertAlmostEqual(body["whole"]["kpi_value"], latest["value"], places=9)

    def test_slice_by_env_and_by_an_item_facet(self) -> None:
        latest = series_points("success_rate")[-1]
        ids = ",".join(latest["source"]["run_ids"])
        status, body = call("/slice", track="syn", kpi="success_rate", by="env", ids=ids)
        self.assertEqual(status, 200)
        runs = {json.loads(l)["run_id"]: json.loads(l) for l in (FIXTURE / "runs_table.jsonl").read_text().splitlines()}
        expected = {runs[i]["facets"]["env"]: runs[i]["metrics"]["successes"] / runs[i]["metrics"]["attempts"]
                    for i in latest["source"]["run_ids"]}
        self.assertEqual({r["value"]: round(r["kpi_value"], 12) for r in body["rows"]},
                         {k: round(v, 12) for k, v in expected.items()})
        status, body = call("/slice", track="syn", kpi="success_rate", by="object_class", ids=ids)
        self.assertEqual((status, body["basis"]), (200, "items"))
        items = [json.loads(l) for i in latest["source"]["run_ids"]
                 for l in (FIXTURE / "items" / f"{i}.jsonl").read_text().splitlines()]
        self.assertEqual(sorted(r["value"] for r in body["rows"]), sorted({i["facets"]["object_class"] for i in items}))

    def test_422_for_a_kpi_without_aggregate(self) -> None:
        self.assertEqual(call("/slice", track="syn", kpi="compute_p95_s", by="env")[0], 422)
        self.assertEqual(call("/slice", track="syn", kpi="nope")[0], 404)

    # ---------------------------------------------------------------- runs, items, facets
    def test_runs_and_items(self) -> None:
        latest = series_points("sppm")[-1]
        status, body = call("/runs", track="syn", ids=",".join(latest["source"]["run_ids"]))
        self.assertEqual(status, 200)
        self.assertEqual({r["run_id"] for r in body["runs"]}, set(latest["source"]["run_ids"]))
        run = body["runs"][0]
        self.assertTrue(run["media"][0]["url"].startswith("../media?track=syn&path=%2F"))
        self.assertEqual(call("/runs", track="syn", **{"f.env": "clutter6d/hard"})[1]["total"], 40)
        status, items = call("/items", track="syn", run=run["run_id"], limit="5")
        self.assertEqual(status, 200)
        self.assertEqual(items["total"], run["metrics"]["attempts"])
        self.assertEqual(len(items["items"]), 5)
        first = items["items"][0]
        self.assertIn(first["success"], (True, False))
        self.assertIsInstance(first["compute_s"], float)
        self.assertIn("object_class", first["facets"])
        self.assertTrue(first["link"].startswith("https://example.invalid/bench/#/runs/"))
        self.assertEqual(call("/items", track="syn", run="nope")[0], 404)

    def test_facets(self) -> None:
        status, body = call("/facets", track="syn")
        self.assertEqual(status, 200)
        self.assertIn("M1.oracle_exact", body["facets"]["model"])
        entry = body["facets"]["env"]["graspnet1b/seen"]
        self.assertTrue(entry["image"].startswith("../media?track=syn&path="))
        page = parse_qs(urlsplit(entry["page"]).query)["path"][0]
        status, headers, data = media(page)
        self.assertEqual((status, headers["Content-Type"]), (200, "text/html"))

    # ---------------------------------------------------------------- the ruckig importer
    def test_ruckig_importer(self) -> None:
        ks = kpi_set([f"ruckig-history:{RUCKIG}"])
        self.assertEqual(len(ks.runs), 10)
        points = [p for p in ks.series if p["kpi"] == "wp_duration_ratio_geomean"]
        self.assertEqual(len(points), 10)
        self.assertEqual([p["labels"]["tier"] for p in points][:3], ["quick", "quick", "full"])
        self.assertEqual(points[0]["labels"]["lane"], "waypoint-lane")
        self.assertEqual(ks.kpis["wp_duration_ratio_geomean"]["level"], 0)
        self.assertEqual(ks.kpis["wp_calc_time_ratio"]["scale"], "log")
        self.assertEqual(ks.kpis["wp_win_rate"]["level"], 2)
        gate = ks.gates["gate.wp_duration_ratio_geomean"]
        self.assertEqual(gate["bound"], {"op": "<=", "value": 1.0})
        self.assertEqual(ks.catalog["marks"]["hollow_by"], {"label": "tier", "values": ["quick"]})
        # events: the first run of each lane at a new commit, a dirty tree being its own commit. Waypoint lane (rows 0-3)
        # aaaa, aaaa* (dirty), bbbb, bbbb; kernel lane (rows 4-6) cccc, cccc, dddd; main (rows 7-9) eeee ×3: six events.
        events = [p["labels"].get("event") for p in points]
        self.assertEqual([e for e in events if e], ["aaaa1111", "aaaa1111*", "bbbb2222", "cccc3333", "dddd4444", "eeee5555"])
        evaluations = [p for p in ks.series if p["kpi"] == "gate.wp_duration_ratio_geomean"]
        self.assertEqual([p["pass"] for p in evaluations], [False] * 9 + [True])
        status, body = call("/items", track="ruck", run=ks.runs[0]["run_id"])
        self.assertEqual(body["total"], 5)
        valid = next(i for i in body["items"] if i["item_id"] == "p2p_valid")
        self.assertIs(valid["success"], True)
        status, doc = call("/doc", track="ruck")
        self.assertEqual({p["kpi"] for p in doc["series"]} - {"wp_duration_ratio_geomean", "wp_calc_time_ratio",
                                                              "p2p_calc_time_ratio"},
                         {"gate.wp_duration_ratio_geomean", "gate.wp_calc_time_ratio", "gate.p2p_calc_time_ratio"})
        self.assertEqual(call("/slice", track="ruck", kpi="wp_calc_time_ratio")[0], 422)

    def test_two_sources_merge(self) -> None:
        status, doc = call("/doc", track="both")
        self.assertEqual(status, 200)
        self.assertEqual(doc["counts"]["runs"], 130)
        self.assertIn("sppm", doc["summary"])
        self.assertIn("wp_calc_time_ratio", doc["summary"])

    # ---------------------------------------------------------------- /media
    def test_media_serves_a_fixture_png_with_range(self) -> None:
        png = FIXTURE / "media" / "scene-1.png"
        raw = png.read_bytes()
        status, headers, body = media(str(png))
        self.assertEqual((status, headers["Content-Type"], body), (200, "image/png", raw))
        status, headers, body = media(str(png), headers={"Range": "bytes=0-7"})
        self.assertEqual((status, body, headers["Content-Range"]), (206, raw[:8], f"bytes 0-7/{len(raw)}"))
        self.assertEqual(media(str(png), headers={"range": "bytes=-4"})[2], raw[-4:])
        self.assertEqual(media(str(png), headers={"Range": f"bytes={len(raw)}-"})[0], 416)
        self.assertEqual(media(str(self.prod / "inside.png"), track="link")[0], 200)

    def test_media_refuses_traversal_outside_and_symlink_escape(self) -> None:
        png = FIXTURE / "media" / "scene-1.png"
        traversal = f"{FIXTURE}/media/../../../../tests/fixtures/kpi/synthetic/media/scene-1.png"
        self.assertEqual(media(traversal)[0], 403)
        self.assertEqual(media("/etc/hostname")[0], 403)
        self.assertEqual(media(str(self.tmp / "outside" / "secret.png"), track="link")[0], 403)
        status, _, body = media(str(self.prod / "escape.png"), track="link")
        self.assertEqual(status, 403)
        self.assertIn("outside", json.loads(body)["error"])
        self.assertEqual(media("media/scene-1.png")[0], 403, "a relative path is refused")
        self.assertEqual(media(str(png), track="plain")[0], 404)
        self.assertEqual(media(str(FIXTURE / "kpi_catalog.json"))[0], 403, "a data file is not media")


if __name__ == "__main__":
    unittest.main()
