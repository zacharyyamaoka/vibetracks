"""Vibe Tracks' contract with data-ui (docs/peps/0013): the vendored kit, the .base files and the datasets.

Zach, 2026-10-26: "data-ui will continue to update… but at least the back end of data-ui, the dataset and .base,
should be fairly fixed." So this file holds three things, each able to fail:

1. **The copy is the pinned commit's, untouched.** Every vendored file matches its manifest sha256, the manifest
   matches VENDOR.json, and VENDOR.json names the commit and whether it is on data-ui's main.
2. **The .base files mean what Vibe Tracks relies on.** Read with data-ui's OWN reader (the vendored
   python/data_ui_base.py), every view, key and property this page needs is there, and every property a view names
   is one the dataset writes. The vendored kit still carries each key and hook the page uses (`compare.against` a
   property, `format.digits`, the chart's `vegaView`, the two class names dataui.css hides); a re-vendor that drops
   one is red here before anything ships.
3. **The dataset is built by its rules** (static/dataui.js run under node on hand-built documents): vt state's
   latest is the card's number even when newer rows exist, the 7-day base, runs never n, hollow by status and by the
   catalog's hollow_by (a noisy machine), "—" with a reason, a percent KPI in percent, float noise dropped, a lines
   KPI one card per line, a group its own section.

The behaviour of the drawn page against the producer's own numbers is tests/browser/track_kpis_dataui.mjs (Playwright;
run it after every re-vendor). Stdlib and node only.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
STATIC = REPO / "vibetracks" / "home" / "static"
KIT = STATIC / "vendor" / "data-ui"
BASE = STATIC / "track-kpis.base"


def reader():
    spec = importlib.util.spec_from_file_location("data_ui_base", KIT / "python" / "data_ui_base.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def build(doc: dict, track: dict) -> dict:
    """static/dataui.js's kpiDataset(doc, track), run by node."""
    code = ("const m = require(process.argv[1]); let s = ''; process.stdin.on('data', (b) => { s += b });"
            "process.stdin.on('end', () => { const a = JSON.parse(s); process.stdout.write(JSON.stringify(m.kpiDataset(a.doc, a.track))) })")
    out = subprocess.run(["node", "-e", code, str(STATIC / "dataui.js")], input=json.dumps({"doc": doc, "track": track}),
                         capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


class VendoredCopyTest(unittest.TestCase):
    def test_every_file_is_the_manifests_and_the_manifest_is_the_pins(self) -> None:
        record = json.loads((KIT / "VENDOR.json").read_text(encoding="utf-8"))
        manifest_bytes = (KIT / "manifest.json").read_bytes()
        self.assertEqual(hashlib.sha256(manifest_bytes).hexdigest(), record["manifest_sha256"])
        self.assertRegex(record["commit"], r"^[0-9a-f]{40}$")
        self.assertIn("on_main", record)
        files = json.loads(manifest_bytes)["files"]
        skipped = set(record["skipped"])
        kept = [n for n in files if not n.endswith(".map") and n not in skipped]
        self.assertGreater(len(kept), 5)
        for name in kept:
            with self.subTest(file=name):
                self.assertEqual(hashlib.sha256((KIT / name).read_bytes()).hexdigest(), files[name]["sha256"],
                                 f"{name} was edited in place: re-vendor with tools/vendor_data_ui.py, never patch")
        on_disk = {str(p.relative_to(KIT)) for p in KIT.rglob("*") if p.is_file()}
        self.assertEqual(on_disk - set(kept) - {"manifest.json", "VENDOR.json"}, set(), "files not in the manifest")


class BaseMeaningTest(unittest.TestCase):
    """The .base, read by data-ui's own reader: the keys and properties the page relies on."""

    DATASET = None

    @classmethod
    def setUpClass(cls) -> None:
        cls.doc = reader().loads(BASE.read_text(encoding="utf-8"))
        cls.views = {v["name"]: v for v in cls.doc["views"]}
        if shutil.which("node"):
            cls.DATASET = build({"catalog": {"kpis": [{"id": "a", "title": "A", "level": 0}]}, "series": [], "summary": {}}, {"id": "x"})

    def test_the_three_views(self) -> None:
        self.assertEqual({k: v["type"] for k, v in self.views.items()}, {"KPIs": "kpi", "Tests": "kpi", "History": "chart"})

    def test_kpi_views_read_vt_states_numbers(self) -> None:
        for name in ("KPIs", "Tests"):
            k = self.views[name]["kpi"]
            with self.subTest(view=name):
                # the newest row's cell as written (no summary: never recomputed), against vt state's 7-day base,
                # each card's direction from its own row, 3 significant figures
                self.assertEqual(k["value"], {"property": "value"})
                self.assertEqual(k["compare"], {"against": "base_7d", "better": "better"})
                self.assertEqual(k["spark"], {"x": "t", "y": "value"})
                self.assertEqual(k["format"], {"digits": 3})
                self.assertEqual(self.views[name]["groupBy"], {"property": "card"})
                self.assertNotIn("groupOrder", self.views[name], "a groupOrder makes card 1 a headline whose history cannot draw hollow by hollow_by")
        self.assertEqual(self.views["KPIs"]["filters"], 'section == "own"')
        self.assertEqual(self.views["Tests"]["filters"], 'section == "Tests"')

    def test_history_draws_hollow_by_mark(self) -> None:
        h = self.views["History"]
        self.assertEqual(h["filters"], 'role == "lead"')
        point = h["chart"]["layer"][1]
        self.assertEqual(point["encoding"]["fillOpacity"]["field"], "mark")
        self.assertEqual(point["encoding"]["fillOpacity"]["scale"], {"domain": ["filled", "hollow"], "range": [0.9, 0]})

    def test_the_heads_chrome_is_off_by_data_uis_own_keys(self) -> None:
        # CONTRACT §18 (data-ui): each view is a part of the track page, so no status line and no chart bar; said in
        # the .base with data-ui's first-class keys, never by Vibe Tracks' CSS reaching into the kit's class names
        for name in ("KPIs", "Tests", "History"):
            with self.subTest(view=name):
                self.assertIs(self.views[name]["status"], False)
        self.assertIs(self.views["History"]["controls"], False)
        css = (STATIC / "dataui.css").read_text(encoding="utf-8")
        self.assertNotRegex(css, r"\.dv-[a-z]", "dataui.css styles a data-ui class name: use a §18 key or a --data-* token")

    def test_every_property_a_view_names_is_one_the_dataset_writes(self) -> None:
        if not self.DATASET:
            self.skipTest("no node")
        props = set(self.DATASET["properties"])
        named = set(self.doc.get("properties") or {})
        for v in self.views.values():
            named.add((v.get("groupBy") or {}).get("property"))
            k = v.get("kpi") or {}
            named |= {k.get("value", {}).get("property"), k.get("compare", {}).get("against"), k.get("compare", {}).get("better"),
                      k.get("spark", {}).get("x"), k.get("spark", {}).get("y")}
            for layer in (v.get("chart") or {}).get("layer") or []:
                named |= {c.get("field") for c in layer.get("encoding", {}).values()}
            named |= set((v.get("hover") or {}).get("fields") or []) | {(v.get("hover") or {}).get("title")}
            named.add((v.get("filters") or " ").split(" ")[0])
        named.discard(None)
        self.assertEqual(named - props, set())

    def test_the_kit_still_carries_what_the_page_uses(self) -> None:
        core = (KIT / "data-ui.js").read_text(encoding="utf-8")
        kpi = (KIT / "views" / "kpi.js").read_text(encoding="utf-8")
        chart = (KIT / "views" / "chart.js").read_text(encoding="utf-8")
        css = (KIT / "data-ui.css").read_text(encoding="utf-8") + core
        for needle, where, why in [
            ("parseBase", core, "static/dataui.js parses the .base with it"),
            ("maximumSignificantDigits", core, "format.digits (sensible significant figures)"),
            ("vs ", kpi, "the delta names what it is against (7 d ago)"),
            ("computed from", kpi, "\"computed from N runs\" from the cell's n"),
            ("dv-kpi-none", kpi, "a missing value is \"—\" with its reason"),
            ("vegaView", chart, "the browser check reads the history's marks from Vega's scenegraph"),
            ("fillOpacity", chart, "hollow marks"),
            ("chrome()", core, "CONTRACT §18: <data-views> reads status / controls (the .base turns both off)"),
            ("dataset.controls", core, "CONTRACT §18: <data-views> mirrors controls on itself and on the view's slot"),
            ('data-controls="off"', chart, "CONTRACT §18: the chart folds its Encode / Rows bar under controls: off"),
            ("no-url", core, "the track page owns the URL hash"),
        ]:
            with self.subTest(needle=needle):
                self.assertIn(needle, where, f"the vendored data-ui no longer has {needle!r}: {why}")


@unittest.skipUnless(shutil.which("node"), "no node")
class DatasetRulesTest(unittest.TestCase):
    T = {"id": "trk", "title": "Trk", "headline": {"kpi": "lat"}}

    def doc(self, **kw):
        kpis = [
            {"id": "pass", "title": "Pass share", "level": 0, "format": "percent", "direction": "higher", "folder": "p"},
            {"id": "lat", "title": "Latency", "level": 1, "unit": "ms", "direction": "lower", "folder": "p", "target": 100},
            {"id": "none", "title": "Never read", "level": 1, "unit": "ms", "folder": "p"},
            {"id": "plat", "title": "Parity", "level": 1, "unit": "%", "folder": "p"},
            {"id": "deep", "title": "Level two", "level": 2, "folder": "p"},
            {"id": "green", "title": "Checks green", "level": 0, "group": "Tests", "folder": "s", "format": "percent"},
        ]
        series = [
            {"kpi": "lat", "t": "2026-10-01T00:00:00Z", "value": 120.0, "status": "measured", "labels": {"trust": "quiet"}},
            {"kpi": "lat", "t": "2026-10-02T00:00:00Z", "value": 300.0, "status": "measured", "labels": {"trust": "noisy"}},
            {"kpi": "lat", "t": "2026-10-03T00:00:00Z", "value": 110.0, "status": "estimate", "labels": {"trust": "quiet"}},
            {"kpi": "lat", "t": "2026-10-04T00:00:00Z", "value": 105.1, "status": "measured", "labels": {"trust": "quiet"}},
            {"kpi": "lat", "t": "2026-10-05T00:00:00Z", "value": 99.0, "status": "measured", "labels": {"trust": "quiet", "role": "candidate"}},
            {"kpi": "lat", "t": "2026-10-04T00:00:00Z", "value": 7.0, "status": "measured", "slice": {"scenario": "x"}},
            {"kpi": "lat", "t": "2026-10-04T00:00:00Z", "value": 50.0, "status": "measured", "labels": {"role": "reference"}},
            {"kpi": "pass", "t": "2026-10-04T00:00:00Z", "value": 0.1 + 0.2, "status": "measured"},
            {"kpi": "green", "t": "2026-10-04T00:00:00Z", "value": 1.0, "status": "measured"},
        ]
        summary = {
            "lat": {"latest": {"t": "2026-10-04T00:00:00Z", "value": 105.1, "status": "measured", "n": 25, "runs": 3}, "change": -14.899999999999991},
            "pass": {"latest": {"t": "2026-10-04T00:00:00Z", "value": 0.30000000000000004, "status": "measured", "n": 10}, "change": 0.1},
            "none": {"latest": None},
            "plat": {"latest": None, "lines_by": "platform", "lines": [
                {"value": "linux", "latest": {"t": "2026-10-04T00:00:00Z", "value": 92.0}, "change": 2.0,
                 "points": [{"t": "2026-10-03T00:00:00Z", "value": 90.0}, {"t": "2026-10-04T00:00:00Z", "value": 92.0}]},
                {"value": "mac", "latest": None, "why": "no mac run yet", "points": []}]},
            "green": {"latest": {"t": "2026-10-04T00:00:00Z", "value": 1.0, "status": "measured", "runs": 1}, "change": None},
        }
        doc = {"catalog": {"kpis": kpis, "marks": {"hollow_by": {"label": "trust", "values": ["noisy"]},
                                                   "legend": {"hollow": "noisy machine: read with care"}}},
               "series": series, "summary": summary}
        doc.update(kw)
        return doc

    def setUp(self) -> None:
        self.data = build(self.doc(), self.T)
        self.rows = self.data["rows"]

    def card(self, kpi, line=None):
        rows = [r for r in self.rows if r["kpi"] == kpi and r["line"] == line]
        return sorted(rows, key=lambda r: r["t"])

    def test_cards_in_the_heads_order_by_section(self) -> None:
        cards = [(c["section"], c["label"]) for c in self.data["cards"]]
        # vt state's headline (lat, an L1 here) leads; then L0 and L1 in catalog order; L2 is not a card; Tests apart
        self.assertEqual(cards, [("own", "Latency"), ("own", "Pass share"), ("own", "Never read"), ("own", "Parity · linux"),
                                 ("own", "Parity · mac"), ("Tests", "Checks green")])
        self.assertEqual(self.data["properties"]["card"]["labels"], {"1": "Latency", "2": "Pass share", "3": "Never read",
                                                                   "4": "Parity · linux", "5": "Parity · mac", "6": "Checks green"})
        self.assertEqual({r["role"] for r in self.card("lat")}, {"lead"})

    def test_the_cards_number_is_vt_states_latest_never_a_newer_row(self) -> None:
        lat = self.card("lat")
        self.assertEqual([r["v"] for r in lat], [120.0, 300.0, 110.0, 105.1], "the 10-05 candidate is newer than latest: left out")
        self.assertEqual(lat[-1]["value"]["value"], 105.1)
        self.assertNotIn(7.0, [r["v"] for r in lat], "a slice is never the KPI's reading")
        self.assertNotIn(50.0, [r["v"] for r in lat], "a reference is never a mark")

    def test_the_delta_is_vt_states_7_day_change(self) -> None:
        last = self.card("lat")[-1]
        self.assertEqual(last["base_7d"], 120.0, "105.1 − (−14.9) without float noise")
        self.assertEqual([r["base_7d"] for r in self.card("lat")[:-1]], [None, None, None])
        self.assertIsNone(self.card("green")[-1]["base_7d"], "no change from vt state: no delta")

    def test_runs_never_n(self) -> None:
        cell = self.card("lat")[-1]["value"]
        self.assertEqual(cell["n"], 3)
        self.assertIn("n = 25", cell["note"])
        self.assertNotIn("n", self.card("pass")[-1]["value"], "no runs in the bundle: no run count at all")

    def test_hollow_by_status_and_by_the_catalogs_hollow_by(self) -> None:
        self.assertEqual([r["mark"] for r in self.card("lat")], ["filled", "hollow", "hollow", "filled"])
        self.assertEqual(self.card("lat")[2]["value"]["basis"], "estimate")
        self.assertEqual(self.card("lat")[1]["value"]["basis"], "measured", "a noisy machine still measured: the basis stays true")

    def test_not_measured_is_a_dash_with_its_reason(self) -> None:
        none = self.card("none")
        self.assertEqual(len(none), 1)
        self.assertIsNone(none[0]["value"]["value"])
        self.assertTrue(none[0]["value"]["why"].startswith("not measured"))
        mac = self.card("plat", "mac")
        self.assertEqual(mac[-1]["value"], {"value": None, "why": "not measured: no mac run yet"})

    def test_percent_in_percent_and_float_noise_dropped(self) -> None:
        last = self.card("pass")[-1]
        self.assertEqual(last["value"]["value"], 30.0, "0.1 + 0.2 as a share is 30 %, not 30.000000000000004")
        self.assertEqual(last["value"]["unit"], "%")
        self.assertIn("stored as 0.3 (a share)", last["value"]["note"])
        self.assertEqual(last["base_7d"], 20.0)

    def test_a_lines_kpi_is_one_card_per_line(self) -> None:
        linux = self.card("plat", "linux")
        self.assertEqual([r["v"] for r in linux], [90.0, 92.0])
        self.assertEqual(linux[-1]["base_7d"], 90.0)

    def test_a_group_is_its_own_section_and_never_the_lead(self) -> None:
        green = self.card("green")
        self.assertEqual({r["section"] for r in green}, {"Tests"})
        self.assertEqual({r["role"] for r in green}, {"driver"})
        self.assertEqual(green[-1]["value"]["value"], 100.0)

    def test_the_base_matches_data_uis_runtime_shape(self) -> None:
        for r in self.rows:
            with self.subTest(row=r["id"]):
                self.assertIn("id", r)
                self.assertTrue(isinstance(r["value"], dict))
                self.assertIn(r["mark"], ("filled", "hollow"))
        self.assertEqual(len({r["id"] for r in self.rows}), len(self.rows), "row ids are unique")


if __name__ == "__main__":
    unittest.main()
