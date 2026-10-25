"""VT-076, several KPI lines in one chart: the contract (``lines_by``, ``line_values``) and ``vt state``'s per-line fold.

    python3 -m pytest -q tests/test_kpi_lines.py          (from the repo root)

Zach, Oct 23 (relayed by the ClaudeParty session): "we should support multiple lines in a KPI tracker... like I imagine
right now putting these 3 lines in one chart... so more compact than 3".

The ruler is ``fixtures/lines`` (``make_lines.py``): every expected number below was worked out by hand from the points
that script writes (its docstring says which rule each line exercises), never read back from ``vt state``. The golden
bundle (``fixtures/expected/bundle``, tests/test_state.py) declares no ``lines_by`` anywhere and still matches byte for
byte: that is the proof a KPI without ``lines_by`` is computed exactly as before.
"""

from __future__ import annotations

import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from vibetracks.core import brief, check, export, rules, schema, state
from vibetracks.spec.marks import proves

REPO = Path(__file__).resolve().parents[1]
LINES = REPO / "fixtures" / "lines"
CONTEXT = json.loads((LINES / "context.json").read_text(encoding="utf-8"))
NOW = rules.parse_ts(CONTEXT["now"])
FOLDER = Path("spaces/demo/producers/parity")


def context(root: Path = LINES) -> state.Context:
    spaces = [state.Space(name, root / value["path"], value["writer"]) for name, value in sorted(CONTEXT["spaces"].items())]
    return state.Context(now=NOW, host=CONTEXT["host"], host_name=CONTEXT["host_name"], person=CONTEXT["person"],
                         vt=CONTEXT["vt"], home=CONTEXT["home_space"], spaces=spaces, local_dir=None,
                         hosts=CONTEXT["hosts"])


def kpi(doc: dict, kid: str) -> dict:
    return next(k for k in doc["kpis"] if k["id"] == kid)


def by_value(row: dict) -> dict:
    return {line["value"]: line for line in row["lines"]}


class Scratch(unittest.TestCase):
    """A writable copy of fixtures/lines, so a test may change the producer's files without touching the fixture."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        shutil.copytree(LINES / "spaces", self.root / "spaces")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def doc(self) -> dict:
        return state.compute(context(self.root))["tracks"]["t-parity"]

    def catalog(self, change) -> None:
        path = self.root / FOLDER / "kpi_catalog.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        change(doc)
        path.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")

    def append(self, *points: dict) -> None:
        with (self.root / FOLDER / "kpi_series.jsonl").open("a", encoding="utf-8") as handle:
            for point in points:
                handle.write(json.dumps({"schema": "vt-kpi-point/1", **point}) + "\n")


@proves("VT-076", purpose="vt state writes each line's latest, best, 7-day change, trend and points into the track file")
class FoldTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.result = state.compute(context())
        cls.doc = cls.result["tracks"]["t-parity"]

    def test_each_line_holds_its_own_latest_best_change_and_trend(self) -> None:
        row = kpi(self.doc, "parity")
        self.assertEqual(row["lines_by"], "platform")
        self.assertEqual([line["value"] for line in row["lines"]], ["linux", "macos", "windows"])
        linux, macos = by_value(row)["linux"], by_value(row)["macos"]
        # linux: 72.0 on 10-01 is the latest point at or before the window's start (10-02 19:00Z): 88.4 - 72.0
        self.assertEqual((linux["latest"]["value"], linux["latest"]["t"]), (88.4, "2026-10-09T12:00:00Z"))
        self.assertEqual((linux["best"], linux["trend"]), (88.4, "improving"))
        self.assertAlmostEqual(linux["change"], 16.4)
        self.assertEqual(linux["latest"]["runs"], 1)
        # macos: no point before the window, so its first inside (81.0); -1.7 % is past the 1 % flat band
        self.assertEqual((macos["latest"]["value"], macos["best"], macos["trend"]), (79.6, 81.0, "worse"))
        self.assertAlmostEqual(macos["change"], -1.4)

    def test_a_declared_line_with_no_number_reads_not_measured_never_0(self) -> None:
        windows = by_value(kpi(self.doc, "parity"))["windows"]
        self.assertIsNone(windows["latest"])
        self.assertEqual(windows["points"], [], "its one point has a null value: never drawn, never 0")
        self.assertEqual((windows["best"], windows["change"], windows["trend"]), (None, None, None))
        self.assertEqual(windows["why"], "no measurement yet")

    def test_the_points_are_the_lines_counted_points_oldest_first_in_utc(self) -> None:
        linux = by_value(kpi(self.doc, "parity"))["linux"]
        self.assertEqual([p["value"] for p in linux["points"]], [72.0, 78.5, 83.0, 86.2, 88.4])
        self.assertEqual(linux["points"][0], {"t": "2026-10-01T10:00:00Z", "value": 72.0, "status": "measured"})
        self.assertNotIn("points_omitted", linux)

    def test_lines_without_line_values_come_in_first_point_order(self) -> None:
        row = kpi(self.doc, "build_s")
        self.assertEqual([line["value"] for line in row["lines"]], ["linux", "macos"])
        linux, macos = by_value(row)["linux"], by_value(row)["macos"]
        # lower is better: 412 -> 355 is -13.8 %, improving; 520 -> 515 is -0.96 %, inside the flat band
        self.assertEqual((linux["best"], linux["trend"], linux["change"]), (355.0, "improving", -57.0))
        self.assertEqual((macos["best"], macos["trend"], macos["change"]), (515.0, "flat", -5.0))

    def test_a_kpi_without_lines_by_carries_no_lines(self) -> None:
        row = kpi(self.doc, "tests_passed")
        self.assertFalse({"lines_by", "lines", "lines_omitted"} & set(row))
        self.assertEqual((row["latest"]["value"], row["best"], row["change"], row["trend"]), (190, 190, 10, "improving"))

    def test_the_row_and_the_headline_keep_the_headline_rule(self) -> None:
        # every parity point is sliced, so the KPI has no whole value: null, never the worst or the mean of its lines
        row = kpi(self.doc, "parity")
        self.assertEqual((row["latest"], row["best"], row["change"], row["trend"]), (None, None, None, None))
        summary = self.result["state"]["tracks"][0]
        self.assertEqual((summary["headline"]["kpi"], summary["headline"]["value"]), ("parity", None))

    def test_a_gate_on_a_lines_kpi_reads_as_its_worst_line(self) -> None:
        gate = self.doc["gates"][0]
        self.assertEqual(gate["lines"], [{"value": "linux", "pass": True, "t": "2026-10-09T12:00:00Z"},
                                         {"value": "macos", "pass": False, "t": "2026-10-08T15:00:00Z"},
                                         {"value": "windows", "pass": None, "t": None}])
        self.assertIs(gate["pass"], False)
        self.assertEqual(gate["t"], "2026-10-08T15:00:00Z", "the time a line failed, never linux's later pass")

    def test_the_destination_names_the_failing_line(self) -> None:
        cond = self.doc["destination"]["conditions"][0]
        self.assertIs(cond["met"], False)
        self.assertEqual(cond["why"], "gate.parity_floor last evaluated fail on macos (2026-10-08T15:00:00Z)")

    def test_gate_changes_are_logged_per_line(self) -> None:
        gates = [(e["ts"], e["text"]) for e in self.doc["timeline"] if e["kind"] == "gate"]
        self.assertEqual(gates, [("2026-10-08T15:00:00Z", "gate.parity_floor (platform macos) fail"),
                                 ("2026-10-05T10:00:00Z", "gate.parity_floor (platform linux) pass"),
                                 ("2026-10-04T15:00:00Z", "gate.parity_floor (platform macos) pass"),
                                 ("2026-10-01T10:00:00Z", "gate.parity_floor (platform linux) fail")])

    def test_two_passes_write_the_same_bytes(self) -> None:
        again = state.compute(context())
        self.assertEqual(state.bundle_files(again)["tracks/t-parity.json"],
                         state.bundle_files(self.result)["tracks/t-parity.json"])


@proves("VT-076", purpose="lines_by switches the per-line fold on and nothing else; lines are capped and stable")
class ChangedProducerTest(Scratch):
    def test_without_lines_by_the_kpi_and_its_gate_read_as_before(self) -> None:
        self.catalog(lambda c: [k.pop("lines_by", None) for k in c["kpis"]])
        doc = self.doc()
        self.assertFalse(any({"lines_by", "lines"} & set(k) for k in doc["kpis"]))
        gate = doc["gates"][0]
        # today's rule: the latest evaluation of the gate's id, whatever its slice (linux's pass at 10-09 12:00Z)
        self.assertNotIn("lines", gate)
        self.assertEqual((gate["pass"], gate["t"]), (True, "2026-10-09T12:00:00Z"))

    def test_a_line_never_evaluated_keeps_the_gate_unevaluated(self) -> None:
        self.append({"kpi": "gate.parity_floor", "t": "2026-10-09T13:00:00Z", "value": None, "pass": True,
                     "slice": {"platform": "macos"}})
        doc = self.doc()
        gate = doc["gates"][0]
        self.assertEqual([line["pass"] for line in gate["lines"]], [True, True, None])
        self.assertIsNone(gate["pass"], "windows has not been evaluated, so the gate has not passed yet")
        self.assertEqual(doc["destination"]["conditions"][0]["why"], "not evaluated yet on windows")

    def test_a_gate_passes_when_every_line_passes(self) -> None:
        self.catalog(lambda c: c["kpis"][0].update(line_values=["linux", "macos"]))
        self.append({"kpi": "gate.parity_floor", "t": "2026-10-09T13:00:00Z", "value": None, "pass": True,
                     "slice": {"platform": "macos"}})
        gate = self.doc()["gates"][0]
        # windows is still a line (its null point), so it is still not evaluated
        self.assertEqual([line["value"] for line in gate["lines"]], ["linux", "macos", "windows"])
        self.assertIsNone(gate["pass"])
        self.append({"kpi": "gate.parity_floor", "t": "2026-10-09T14:00:00Z", "value": None, "pass": True,
                     "slice": {"platform": "windows"}})
        gate = self.doc()["gates"][0]
        self.assertIs(gate["pass"], True)
        self.assertEqual(gate["t"], "2026-10-09T14:00:00Z")

    def test_a_new_line_takes_the_next_slot_and_never_repaints_the_others(self) -> None:
        self.append({"kpi": "build_s", "t": "2026-10-09T18:00:00Z", "value": 300.0, "slice": {"platform": "android"}})
        self.assertEqual([line["value"] for line in kpi(self.doc(), "build_s")["lines"]], ["linux", "macos", "android"])

    def test_lines_past_eight_are_counted_not_drawn(self) -> None:
        self.append(*({"kpi": "build_s", "t": f"2026-10-09T1{i}:30:00Z", "value": 100.0 + i,
                       "slice": {"platform": f"os{i}"}} for i in range(8)))
        row = kpi(self.doc(), "build_s")
        self.assertEqual(len(row["lines"]), rules.LINES_CAP)
        self.assertEqual(row["lines_omitted"], 10 - rules.LINES_CAP)
        self.assertEqual([line["value"] for line in row["lines"]][:3], ["linux", "macos", "os0"])

    def test_points_past_the_cap_keep_the_newest(self) -> None:
        extra = rules.LINE_POINTS_CAP + 5
        self.append(*({"kpi": "build_s", "t": f"2026-09-{1 + i // 24:02d}T{i % 24:02d}:00:00Z", "value": float(i),
                       "slice": {"platform": "linux"}} for i in range(extra)))
        linux = by_value(kpi(self.doc(), "build_s"))["linux"]
        self.assertEqual(len(linux["points"]), rules.LINE_POINTS_CAP)
        self.assertEqual(linux["points_omitted"], extra + 3 - rules.LINE_POINTS_CAP)
        self.assertEqual(linux["points"][-1]["value"], 355.0, "the newest point is kept")

    def test_reference_points_and_finer_slices_are_not_points_of_a_line(self) -> None:
        self.append({"kpi": "parity", "t": "2026-10-09T15:00:00Z", "value": 99.0, "labels": {"role": "reference"},
                     "slice": {"platform": "linux"}},
                    {"kpi": "parity", "t": "2026-10-09T16:00:00Z", "value": 10.0,
                     "slice": {"platform": "linux", "desktop": "3.1"}},
                    {"kpi": "parity", "t": "2026-10-09T17:00:00Z", "value": 50.0, "labels": {"role": "reference"},
                     "slice": {"platform": "beos"}})
        row = kpi(self.doc(), "parity")
        self.assertEqual([line["value"] for line in row["lines"]], ["linux", "macos", "windows"],
                         "a value only a reference point carries is no line")
        self.assertEqual(by_value(row)["linux"]["latest"]["value"], 88.4)

    def test_headline_role_applies_to_each_line(self) -> None:
        self.catalog(lambda c: c["kpis"][0].update(headline_role="release"))
        self.append({"kpi": "parity", "t": "2026-10-09T15:00:00Z", "value": 90.0, "labels": {"role": "release"},
                     "slice": {"platform": "linux"}})
        lines = by_value(kpi(self.doc(), "parity"))
        self.assertEqual([p["value"] for p in lines["linux"]["points"]], [90.0])
        self.assertIsNone(lines["macos"]["latest"])


@proves("VT-076", purpose="lines_by and line_values are additive vt-kpi-catalog/1 fields; the track file's lines validate")
class ContractTest(unittest.TestCase):
    def test_the_fixture_catalog_and_track_file_validate_strict(self) -> None:
        catalog = json.loads((LINES / FOLDER / "kpi_catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(schema.validator("vt-kpi-catalog-1").errors(catalog), [])
        doc = state.compute(context())["tracks"]["t-parity"]
        self.assertEqual([str(e) for e in schema.validator("vt-state-track-1").errors(doc)], [])

    def test_bad_lines_fields_are_refused(self) -> None:
        catalog = {"schema": "vt-kpi-catalog/1", "kpis": [{"id": "x", "level": 0}]}
        bad = [{"lines_by": 3}, {"lines_by": ""}, {"lines_by": "p", "line_values": ["a", "a"]},
               {"lines_by": "p", "line_values": [{"a": 1}]}]
        for extra in bad:
            with self.subTest(extra=extra):
                doc = {**catalog, "kpis": [{**catalog["kpis"][0], **extra}]}
                self.assertNotEqual(schema.validator("vt-kpi-catalog-1").errors(doc), [])
        ok = {**catalog, "kpis": [{**catalog["kpis"][0], "lines_by": "platform", "line_values": ["linux", 2, True]}]}
        self.assertEqual(schema.validator("vt-kpi-catalog-1").errors(ok), [])
        doc = state.compute(context())["tracks"]["t-parity"]
        broken = json.loads(json.dumps(doc))
        del broken["kpis"][0]["lines"][0]["points"]
        self.assertNotEqual(schema.validator("vt-state-track-1").errors(broken), [], "a line always carries its points")
        broken = json.loads(json.dumps(doc))
        broken["kpis"][0]["lines"][0]["points"][0]["value"] = None
        self.assertNotEqual(schema.validator("vt-state-track-1").errors(broken), [], "a drawn point is a number")

    def test_vt_check_strict_passes_the_fixture_space(self) -> None:
        with redirect_stdout(io.StringIO()):
            code, report, _ = check.run([str(LINES / "spaces" / "demo"), "--strict", "--now", CONTEXT["now"]])
        self.assertEqual(code, 0, [p.as_dict() for p in report.problems])
        self.assertEqual((report.count("error"), report.count("warning")), (0, 0), [p.as_dict() for p in report.problems])

    def test_the_summary_shows_each_line(self) -> None:
        summary = check.summarize(LINES / FOLDER, NOW)
        parity = next(k for k in summary["kpis"] if k["id"] == "parity")
        self.assertEqual([(line["value"], (line["latest"] or {}).get("value"), line["points"]) for line in parity["lines"]],
                         [("linux", 88.4, 5), ("macos", 79.6, 3), ("windows", None, 0)])
        text = check._format_summary(summary)
        self.assertIn("platform windows: not measured · 0 points", text)
        self.assertIn("the worst of its lines: linux pass, macos fail, windows not evaluated", text)


@proves("VT-076", purpose="the lines travel into a share's export and the brief names each line")
class ReadersTest(unittest.TestCase):
    def test_an_export_carries_the_lines_and_passes_the_allowlist(self) -> None:
        ctx = context()
        shares, _problems = export.load_shares(ctx)
        built = export.build(ctx, export.find_share(shares, "public"))
        self.assertEqual(built.findings, [], "the leak scan passes")
        doc = json.loads(built.files["tracks/t-parity.json"])
        row = kpi(doc, "parity")
        self.assertEqual([line["value"] for line in row["lines"]], ["linux", "macos", "windows"])
        self.assertEqual(len(by_value(row)["linux"]["points"]), 5)
        self.assertEqual([line["pass"] for line in doc["gates"][0]["lines"]], [True, False, None])
        self.assertEqual(export.outside(doc, export._track_spec(export.find_share(shares, "public"))), [])

    def test_the_brief_names_each_line_and_each_lines_verdict(self) -> None:
        doc = state.compute(context())["tracks"]["t-parity"]
        text, _data = brief.render(doc, computed={"at": CONTEXT["now"], "on": "ws", "source": "test"}, full=True)
        self.assertIn("L0 parity by platform: linux 88.4 % improving · macos 79.6 % worse · windows not measured", text)
        self.assertIn("[fail] gate.parity_floor", text)
        self.assertIn("· linux pass · macos fail · windows not evaluated", text)


if __name__ == "__main__":
    unittest.main()
