"""PEP 0014: the Overview's datasets and its .base, built in the page (static/dataui.js) and run here by node.

    python3 -m pytest -q tests/test_overview_datasets.py          (from the repo root)

The rulers (each a pure function the page and the stories call):
- ``kpiRowsDataset``: one row per header and per KPI in the layout's order; a KPI no producer writes is a row that says
  "not measured yet" with its why, never 0; numbers are vt state's (latest, 7-day change), a percent in percent;
- ``moveRows``: a KPI lands where it is dropped and takes that group (Other: it leaves the layout); a group moves only
  between groups; a move that changes nothing is null;
- ``layoutValue``: the note's vibe-kpi-layout for those rows, valid against the strict vt-track/1 schema, and resolving
  (core/kpi_layout.resolve) to the order the rows show: what a drag saves is what the page will draw;
- ``overviewBase``: V1, V2 and V3 place the template's views on data-ui's grid, and data-ui's own Python reader reads
  the template.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import unittest
from pathlib import Path

from vibetracks.core import kpi_layout, schema

REPO = Path(__file__).resolve().parents[1]
STATIC = REPO / "vibetracks" / "home" / "static"
FIXTURE = json.loads((REPO / "storybook" / "fixtures" / "overview" / "t-claim.json").read_text(encoding="utf-8"))
TRACK = json.loads((REPO / "storybook" / "fixtures" / "bundle" / "tracks" / "t-claim.json").read_text(encoding="utf-8"))

RUN = """
const m = require(process.argv[1]); let s = '';
process.stdin.on('data', (b) => { s += b });
process.stdin.on('end', () => { const a = JSON.parse(s); process.stdout.write(JSON.stringify(m[a.fn](...a.args))) })
"""


def js(fn: str, *args):
    out = subprocess.run(["node", "-e", RUN, str(STATIC / "dataui.js")], input=json.dumps({"fn": fn, "args": list(args)}),
                         capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def doc() -> dict:
    """The KPI document the page assembles from the bundle (kpi-chart.js assemble), as far as the builders read it."""
    kpis = [{"id": k["id"], "title": k.get("title"), "level": k["level"], "unit": k.get("unit"), "direction": k.get("direction"),
             "target": k.get("target"), "folder": k["folder"], "group": k.get("group")} for k in TRACK["kpis"]]
    summary = {k["id"]: {"latest": k.get("latest"), "change": k.get("change")} for k in TRACK["kpis"]}
    return {"catalog": {"kpis": kpis, "marks": {}}, "series": [], "summary": summary}


TRACK_SUMMARY = {"id": "t-claim", "title": "Claim fixture", "headline": {"kpi": "sppm", "track": None}}


class RowsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.data = js("kpiRowsDataset", doc(), TRACK_SUMMARY, FIXTURE["kpi_layout"])
        cls.rows = cls.data["rows"]

    def test_headers_and_kpis_in_the_layouts_order(self) -> None:
        self.assertEqual([(r["kind"], r["kpi"] or r["label"]) for r in self.rows], [
            ("group", "Throughput"), ("kpi", "success_rate"), ("kpi", "sppm"), ("kpi", "picks_per_hour"),
            ("group", "Speed"), ("subgroup", "Compute"), ("kpi", "compute_mean_s"),
            ("group", "Other"), ("kpi", "compute_p95_s")])
        self.assertEqual([r["rank"] for r in self.rows], list(range(1, len(self.rows) + 1)))
        self.assertEqual([r["kpi"] for r in self.rows if r["hero"]], ["success_rate"])
        self.assertEqual([r["kpi"] for r in self.rows if r["other"] and r["kind"] == "kpi"], ["compute_p95_s"])

    def test_not_measured_yet_is_never_zero(self) -> None:
        row = next(r for r in self.rows if r["kpi"] == "picks_per_hour")
        self.assertTrue(row["missing"])
        self.assertIsNone(row["value"]["value"])
        self.assertEqual(row["label"], "Picks per hour")
        self.assertIn("no producer of this track writes picks_per_hour", row["why"])
        self.assertIsNone(row["change"])

    def test_numbers_are_vt_states(self) -> None:
        by = {k["id"]: k for k in TRACK["kpis"]}
        sppm = next(r for r in self.rows if r["kpi"] == "sppm")
        self.assertAlmostEqual(sppm["value"]["value"], by["sppm"]["latest"]["value"], places=9)
        self.assertAlmostEqual(sppm["change"], by["sppm"]["change"], places=9)
        self.assertEqual(sppm["better"], "higher")


class MoveTest(unittest.TestCase):
    def setUp(self) -> None:
        self.rows = js("kpiRowsDataset", doc(), TRACK_SUMMARY, FIXTURE["kpi_layout"])["rows"]
        self.row_id = {r["kpi"] or r["label"]: r["id"] for r in self.rows}

    def order(self, rows) -> list[str]:
        return [r["kpi"] or r["label"] for r in rows]

    def test_a_kpi_lands_where_it_is_dropped_and_takes_that_group(self) -> None:
        out = js("moveRows", self.rows, self.row_id["compute_mean_s"], {"before": self.row_id["success_rate"]})
        self.assertEqual(self.order(out)[:3], ["Throughput", "compute_mean_s", "success_rate"])
        moved = next(r for r in out if r["kpi"] == "compute_mean_s")
        self.assertEqual((moved["group"], moved["subgroup"]), ("throughput", None))
        out = js("moveRows", self.rows, self.row_id["sppm"], {"into": self.row_id["Compute"]})
        moved = next(r for r in out if r["kpi"] == "sppm")
        self.assertEqual((moved["group"], moved["subgroup"]), ("speed", "speed/compute"))
        self.assertEqual(self.order(out)[4:7], ["Compute", "compute_mean_s", "sppm"])

    def test_dropped_in_other_it_leaves_the_layout_and_out_of_other_it_joins(self) -> None:
        out = js("moveRows", self.rows, self.row_id["sppm"], {"into": self.row_id["Other"]})
        self.assertTrue(next(r for r in out if r["kpi"] == "sppm")["other"])
        value = js("layoutValue", out, 1)
        self.assertNotIn("sppm", json.dumps(value))
        back = js("moveRows", self.rows, self.row_id["compute_p95_s"], {"after": self.row_id["compute_mean_s"]})
        joined = next(r for r in back if r["kpi"] == "compute_p95_s")
        self.assertEqual((joined["other"], joined["subgroup"]), (False, "speed/compute"))

    def test_a_group_moves_between_groups_only_and_a_no_op_is_null(self) -> None:
        out = js("moveRows", self.rows, self.row_id["Speed"], {"before": self.row_id["Throughput"]})
        self.assertEqual(self.order(out)[:4], ["Speed", "Compute", "compute_mean_s", "Throughput"])
        self.assertIsNone(js("moveRows", self.rows, self.row_id["Speed"], {"before": self.row_id["sppm"]}))
        self.assertIsNone(js("moveRows", self.rows, self.row_id["sppm"], {"after": self.row_id["success_rate"]}))
        self.assertIsNone(js("moveRows", self.rows, self.row_id["Speed"], {"into": self.row_id["Other"]}))

    def test_what_a_drag_saves_resolves_to_what_the_page_shows(self) -> None:
        out = js("moveRows", self.rows, self.row_id["compute_mean_s"], {"before": self.row_id["success_rate"]})
        value = js("layoutValue", out, 1)
        probe = {"vibe-track": 1, "vibe-id": "t-claim", "vibe-title": "T", "vibe-kpi-layout": value}
        self.assertEqual(schema.validator("vt-track-1", "strict").errors(probe), [])
        resolved = kpi_layout.resolve(value, TRACK["kpis"], [("producers/syn", "Synthetic grasp bench (fixture)")])
        self.assertEqual(resolved["hero"], ["compute_mean_s"])
        self.assertEqual(js("signature", resolved), js("signature", value))
        self.assertEqual(value["groups"][0]["kpis"][3], {"id": "picks_per_hour", "title": "Picks per hour", "note": "ideally high"})


class BaseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        spec = importlib.util.spec_from_file_location("data_ui_base", STATIC / "vendor" / "data-ui" / "python" / "data_ui_base.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        cls.template = module.loads((STATIC / "track-overview.base").read_text(encoding="utf-8"))

    def panels(self, variant: str, **opts) -> list[tuple]:
        base = js("overviewBase", self.template, FIXTURE["kpi_layout"], variant, opts)
        names = {v["name"] for v in base["views"]}
        for p in base["layout"]["panels"]:
            self.assertIn(p["view"], names)
        return [(p["view"], p["w"]) for p in base["layout"]["panels"]]

    def test_the_template_has_the_views_each_variant_places(self) -> None:
        self.assertEqual({v["name"]: v["type"] for v in self.template["views"]}, {
            "Most important": "vt-kpi-hero", "KPIs by area": "vt-kpi-groups", "Cards": "vt-kpi-groups", "Not in a group": "vt-kpi-groups"})
        self.assertEqual(set(self.template["datasets"]), {"kpis", "rows"})

    def test_v1_v2_v3(self) -> None:
        self.assertEqual(self.panels("rows"), [("Most important", 12), ("KPIs by area", 12)])
        self.assertEqual(self.panels("cards"), [("Most important", 12), ("Throughput", 6), ("Speed", 6), ("Not in a group", 12)])
        self.assertEqual(self.panels("split", split=4), [("Most important", 4), ("KPIs by area", 8)])
        self.assertEqual(self.panels("split", split=11), [("Most important", 8), ("KPIs by area", 4)])
        no_hero = dict(FIXTURE["kpi_layout"], hero=[])
        base = js("overviewBase", self.template, no_hero, "split", {"split": 5})
        self.assertEqual([(p["view"], p["w"]) for p in base["layout"]["panels"]], [("KPIs by area", 12)])


class FixtureTest(unittest.TestCase):
    def test_the_stories_layouts_are_the_resolvers(self) -> None:
        out = subprocess.run(["python3", str(REPO / "storybook" / "scripts" / "make_overview_fixture.py"), "--check"],
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)


if __name__ == "__main__":
    unittest.main()
