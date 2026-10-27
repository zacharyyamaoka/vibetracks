"""A KPI's distribution (``histogram`` on a catalog KPI, ``hist`` on its points), and a producer folder's ``group`` and
``activity`` (PEP 0011 §2.2, items 7-9).

    python3 -m pytest -q tests/test_kpi_hist.py          (from the repo root)

Zach, Oct 27: "I can see like a distribution histogram for how long things actually are taking! And then maybe like a
line chart of the median ... or the p95 value". The first producer is ClaudeParty's live timings (claude-hub
lib/200x/liveTimingsKpi.js): the app's own telemetry, written whenever it is used, beside a sandboxed bench.

The ruler is ``fixtures/hist`` (``make_hist.py``, its docstring says which rule each part exercises); every expected
value below is written there by hand, never read back from ``vt state``. The page's drawing of ``hist`` is the story
``Pages/Track · KPI histogram`` (storybook).
"""

from __future__ import annotations

import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from vibetracks.core import check, rules, schema, state

REPO = Path(__file__).resolve().parents[1]
HIST = REPO / "fixtures" / "hist"
CONTEXT = json.loads((HIST / "context.json").read_text(encoding="utf-8"))
NOW = rules.parse_ts(CONTEXT["now"])
LIVE = Path("spaces/demo/producers/live")


def context(root: Path = HIST) -> state.Context:
    spaces = [state.Space(name, root / value["path"], value["writer"]) for name, value in sorted(CONTEXT["spaces"].items())]
    return state.Context(now=NOW, host=CONTEXT["host"], host_name=CONTEXT["host_name"], person=CONTEXT["person"],
                         vt=CONTEXT["vt"], home=CONTEXT["home_space"], spaces=spaces, local_dir=None,
                         hosts=CONTEXT["hosts"])


def summary(result: dict) -> dict:
    return next(t for t in result["state"]["tracks"] if t["id"] == "t-speed")


class Scratch(unittest.TestCase):
    """A writable copy of fixtures/hist, so a test may change the live producer's files without touching the fixture."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        shutil.copytree(HIST / "spaces", self.root / "spaces")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def result(self) -> dict:
        return state.compute(context(self.root))

    def catalog(self, change) -> None:
        path = self.root / LIVE / "kpi_catalog.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        change(doc)
        path.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")

    def check(self) -> check.Report:
        with redirect_stdout(io.StringIO()):
            _code, report, _ = check.run([str(self.root / "spaces" / "demo"), "--strict", "--now", CONTEXT["now"]])
        return report


class ContractTest(unittest.TestCase):
    def test_vt_check_strict_passes_the_fixture_space(self) -> None:
        with redirect_stdout(io.StringIO()):
            code, report, _ = check.run([str(HIST / "spaces" / "demo"), "--strict", "--now", CONTEXT["now"]])
        self.assertEqual(code, 0, [p.as_dict() for p in report.problems])
        self.assertEqual((report.count("error"), report.count("warning")), (0, 0), [p.as_dict() for p in report.problems])

    def test_the_fields_are_additive_and_typed(self) -> None:
        catalog = json.loads((HIST / LIVE / "kpi_catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(schema.validator("vt-kpi-catalog-1").errors(catalog), [])
        base = {"schema": "vt-kpi-catalog/1", "kpis": [{"id": "x", "level": 0}]}
        for bad in [{"group": ""}, {"group": 3}, {"activity": "no"}, {"kpis": [{"id": "x", "level": 0, "histogram": {"scale": "cubic"}}]}]:
            with self.subTest(bad=bad):
                self.assertNotEqual(schema.validator("vt-kpi-catalog-1").errors({**base, **bad}), [])
        point = {"schema": "vt-kpi-point/1", "kpi": "x", "t": "2026-10-09T18:50:00Z", "value": 1.0}
        self.assertEqual(schema.validator("vt-kpi-point-1").errors({**point, "hist": {"edges": [1, 2], "counts": [3]}}), [])
        for bad in [{"edges": [1, 2]}, {"edges": [1], "counts": []}, {"edges": [1, 2], "counts": [-1]},
                    {"edges": [1, 2], "counts": [1.5]}, {"edges": [1, 2], "counts": [1], "under": -1}]:
            with self.subTest(hist=bad):
                self.assertNotEqual(schema.validator("vt-kpi-point-1").errors({**point, "hist": bad}), [])

    def test_a_hist_the_schema_cannot_judge_is_named_by_vt_check(self) -> None:
        self.assertIsNone(check.hist_problem({"edges": [400, 500, 600], "counts": [1, 2]}))
        self.assertEqual(check.hist_problem({"edges": [400, 500, 500], "counts": [1, 2]}), "edges ascend")
        self.assertEqual(check.hist_problem({"edges": [400, 500, 600], "counts": [1, 2, 3]}), "3 edges make 2 bins, not 3")
        self.assertEqual(check.hist_problem({"edges": [400, True], "counts": [1]}), "every edge is a number")


class HistInVtState(Scratch):
    def test_the_points_reach_the_page_as_written(self) -> None:
        """vt state computes nothing from hist: the page reads the producer's series through its ref, hist and all."""

        doc = self.result()["tracks"]["t-speed"]
        refs = [r for r in doc["refs"]["kpi"] if r["folder"] == "producers/live"]
        self.assertEqual(len(refs), 1)
        self.assertTrue(refs[0]["series"].endswith("producers/live/kpi_series.jsonl"))
        open_ms = next(k for k in doc["kpis"] if k["id"] == "open_ms")
        self.assertEqual([(line["value"], line["latest"]["value"]) for line in open_ms["lines"]], [("p50", 480), ("p95", 2400)])

    def test_a_malformed_hist_fails_vt_check_strict(self) -> None:
        path = self.root / LIVE / "kpi_series.jsonl"
        lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        lines[0]["hist"]["counts"].append(1)
        path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
        problems = [p.as_dict() for p in self.check().problems]
        self.assertEqual([p["what"] for p in problems], ["hist: 7 edges make 6 bins, not 7"], problems)


class GroupTest(Scratch):
    def test_the_live_folders_kpis_carry_its_group_and_the_benchs_none(self) -> None:
        doc = self.result()["tracks"]["t-speed"]
        self.assertEqual({k["id"]: k.get("group") for k in doc["kpis"]},
                         {"open_ms": "Live timings", "open_ms_p50": "Live timings", "build_s": None})
        self.assertEqual([str(e) for e in schema.validator("vt-state-track-1").errors(doc)], [])

    def test_a_grouped_folder_never_gives_the_track_its_headline_unless_named(self) -> None:
        head = summary(self.result())["headline"]
        self.assertEqual((head["kpi"], head["value"]), ("build_s", 380.0), "live is listed first, its level 0 heads only its group")
        self.catalog(lambda doc: doc.pop("group"))
        head = summary(self.result())["headline"]
        self.assertEqual((head["kpi"], head["value"]), ("open_ms", None), "without its group, the first folder's level 0 is the headline")
        note = self.root / "spaces" / "demo" / "tracks" / "t-speed.md"
        self.catalog(lambda doc: doc.update(group="Live timings"))
        note.write_text(note.read_text(encoding="utf-8").replace("vibe-stall-hours: 200\n", "vibe-stall-hours: 200\nvibe-headline: open_ms_p50\n"), encoding="utf-8")
        head = summary(self.result())["headline"]
        self.assertEqual((head["kpi"], head["value"]), ("open_ms_p50", 480), "vibe-headline may name a grouped KPI")


class ActivityTest(Scratch):
    def test_a_telemetry_write_is_never_the_tracks_activity(self) -> None:
        result = self.result()
        s = summary(result)
        self.assertEqual(s["state"]["word"], "idle")
        self.assertIn("2026-10-05 10:00Z (a producer write)", s["state"]["why"])
        self.assertEqual(s["answer"]["moving"]["word"], "still")
        self.assertEqual(s["last_producer_write"], "2026-10-05T10:00:00Z")
        timeline = result["tracks"]["t-speed"]["timeline"]
        self.assertFalse([e for e in timeline if "open@" in e["text"]], "its runs are no timeline entries")
        newest = result["state"].get("newest_activity") or {}
        self.assertNotIn("18:50", json.dumps(newest))

    def test_the_same_folder_without_the_flag_is_activity_as_before(self) -> None:
        self.catalog(lambda doc: doc.pop("activity"))
        result = self.result()
        s = summary(result)
        self.assertEqual((s["state"]["word"], s["state"]["rule"]), ("working", "recent"), s["state"]["why"])
        self.assertEqual(s["last_producer_write"], "2026-10-09T18:50:00Z")
        self.assertEqual(s["answer"]["moving"]["word"], "moving")
        self.assertTrue([e for e in result["tracks"]["t-speed"]["timeline"] if "open@" in e["text"]])


if __name__ == "__main__":
    unittest.main()
