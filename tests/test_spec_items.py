"""Spec items (PEP 0019): one requirement record whose verb carries its importance, crossed with how it is verified.

    python3 -m pytest -q tests/test_spec_items.py          (from the repo root)

Zach, 2026-10-29: "Specs basically like lay out the design space from a top down level... All Feedback basically ends
up becoming a Specification, and that specficiaton should then get a test so we have it..." Every expected value below
was written by hand from the case or from the fixture's table (``fixtures/iterations/make_iterations.py``), never read
back from ``vt state``.

The result rule is mutation-tested: :class:`MutationTest` rewrites one line of ``vibetracks/core/spec_items.py`` at a
time (a fail that needs every test, a pass that needs one, a deferred item judged, a bound off by its edge, a shall
allowed a direction, a test not run read as a pass, the marker ignored, a should's objective read as pass), loads the
mutant as a module, and requires :data:`RESULT_CASES` to catch every one.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

from vibetracks.core import export, rules, schema, spec_items, state
from vibetracks.spec import marks

from .test_core_records import TwoMachines
from .test_vt_serve import Server

try:
    from jsonschema import Draft202012Validator as Oracle
except ImportError:  # pragma: no cover - the oracle is a test dependency only
    Oracle = None

REPO = Path(__file__).resolve().parents[1]
FIX = REPO / "fixtures" / "iterations"
CONTEXT = json.loads((FIX / "context.json").read_text(encoding="utf-8"))
NOW = rules.parse_ts(CONTEXT["now"])
HOST = CONTEXT["host"]
BUNDLE = REPO / "storybook" / "fixtures" / "bundle-iterations"
ME = {"person": "owner@example.com", "via": "cli"}


def context(space: Path = FIX / "spaces" / "demo") -> state.Context:
    return state.Context(now=NOW, host=HOST, host_name=CONTEXT["host_name"], person=CONTEXT["person"], vt=CONTEXT["vt"],
                         home="demo", spaces=[state.Space("demo", space, HOST)], local_dir=None, hosts=CONTEXT["hosts"])


def item(verb: str = "shall", verify: str = "test", **extra) -> dict:
    return {"id": "X-1.1", "statement": "The x shall y", "verb": verb, "verify": verify, "status": "active",
            "sources": [{"kind": "quote", "text": "x"}], "tests": [], **extra}


def ev(tests: dict | None = None, kpis: dict | None = None, marked: dict | None = None, alias: dict | None = None):
    return spec_items.Evidence(tests=tests or {}, kpis=kpis or {}, marked=marked or {}, alias=alias or {})


# ---------------------------------------------------------------- the result, every verb × method

T1, T2 = "unit:tests/a.py::A::t1", "unit:tests/a.py::A::t2"
LE = {"id": "ms", "op": "<=", "value": 250}
BETWEEN = {"id": "fps", "op": "between", "low": 30, "high": 60}
LT, GT, GE = {"id": "ms", "op": "<", "value": 250}, {"id": "ms", "op": ">", "value": 250}, {"id": "ms", "op": ">=", "value": 250}

#: (case, the item, the evidence, the result it must get)
RESULT_CASES = [
    ("shall · test: every linked test passes", item(tests=[T1, T2]), ev({T1: "pass", T2: "pass"}), "pass"),
    ("shall · test: one linked test fails", item(tests=[T1, T2]), ev({T1: "pass", T2: "fail"}), "fail"),
    ("shall · test: a fail beside a test not run is still a fail", item(tests=[T1, T2]), ev({T1: "fail"}), "fail"),
    ("shall · test: one passes, one has not run", item(tests=[T1, T2]), ev({T1: "pass"}), "unverified"),
    ("shall · test: none linked", item(), ev({T1: "pass"}), "unverified"),
    ("shall · test: linked by its marker", item(), ev({T1: "pass"}, marked={"X-1.1": [T1]}), "pass"),
    ("shall · test: by marker, and it fails", item(), ev({T1: "fail"}, marked={"X-1.1": [T1]}), "fail"),
    ("shall · test: named without its suite", item(tests=["tests/a.py::A::t1"]),
     ev({T1: "pass"}, alias={"tests/a.py::A::t1": T1}), "pass"),
    ("shall · kpi <=: within", item(verify="kpi", kpi=LE), ev(kpis={"ms": 250}), "pass"),
    ("shall · kpi <=: outside", item(verify="kpi", kpi=LE), ev(kpis={"ms": 251}), "fail"),
    ("shall · kpi <: at the bound is outside", item(verify="kpi", kpi=LT), ev(kpis={"ms": 250}), "fail"),
    ("shall · kpi >: above", item(verify="kpi", kpi=GT), ev(kpis={"ms": 251}), "pass"),
    ("shall · kpi >=: at the bound", item(verify="kpi", kpi=GE), ev(kpis={"ms": 250}), "pass"),
    ("shall · kpi between: the low edge is inside", item(verify="kpi", kpi=BETWEEN), ev(kpis={"fps": 30}), "pass"),
    ("shall · kpi between: the high edge is inside", item(verify="kpi", kpi=BETWEEN), ev(kpis={"fps": 60}), "pass"),
    ("shall · kpi between: below", item(verify="kpi", kpi=BETWEEN), ev(kpis={"fps": 24}), "fail"),
    ("shall · kpi: not measured", item(verify="kpi", kpi=LE), ev(), "unverified"),
    ("shall · kpi: measured null", item(verify="kpi", kpi=LE), ev(kpis={"ms": None}), "unverified"),
    ("shall · kpi: names none", item(verify="kpi"), ev(kpis={"ms": 1}), "unverified"),
    ("shall · kpi minimize: a shall needs a bound", item(verify="kpi", kpi={"id": "ms", "op": "minimize"}),
     ev(kpis={"ms": 1}), "unverified"),
    ("should · test: passes (a nice-to-have)", item("should", tests=[T1]), ev({T1: "pass"}), "pass"),
    ("should · test: fails", item("should", tests=[T1]), ev({T1: "fail"}), "fail"),
    ("should · kpi with a bound: a nice-to-have gate", item("should", "kpi", kpi=LE), ev(kpis={"ms": 300}), "fail"),
    ("should · kpi minimize: an objective, measured", item("should", "kpi", kpi={"id": "ms", "op": "minimize"}),
     ev(kpis={"ms": 12}), "measured"),
    ("should · kpi maximize: measured", item("should", "kpi", kpi={"id": "ms", "op": "maximize"}),
     ev(kpis={"ms": 12}), "measured"),
    ("should · kpi minimize: not measured", item("should", "kpi", kpi={"id": "ms", "op": "minimize"}), ev(),
     "unverified"),
    ("shall · analysis: through its KPI", item(verify="analysis", kpi=LE), ev(kpis={"ms": 10}), "pass"),
    ("shall · inspection: through its test", item(verify="inspection", tests=[T1]), ev({T1: "fail"}), "fail"),
    ("shall · demonstration: through its marked test", item(verify="demonstration"), ev({T1: "pass"},
                                                                                       marked={"X-1.1": [T1]}), "pass"),
    ("shall · inspection: no evidence", item(verify="inspection"), ev({T1: "pass"}), "unverified"),
    ("should · demonstration: no evidence", item("should", "demonstration"), ev(), "unverified"),
    ("deferred: never judged", item(status="deferred", tests=[T1]), ev({T1: "fail"}), "deferred"),
    ("deferred kpi: never judged", item(status="deferred", verify="kpi", kpi=LE), ev(kpis={"ms": 999}), "deferred"),
]


def result_cases(module) -> list[tuple[str, str, str]]:
    return [(name, want, module.result_of(spec, evidence)["result"]) for name, spec, evidence, want in RESULT_CASES]


class ResultTest(unittest.TestCase):
    def test_every_case(self) -> None:
        for name, want, got in result_cases(spec_items):
            with self.subTest(name):
                self.assertEqual(got, want)

    def test_a_measured_objective_carries_its_value_and_direction(self) -> None:
        out = spec_items.result_of(item("should", "kpi", kpi={"id": "ms", "op": "minimize"}), ev(kpis={"ms": 12.5}))
        self.assertEqual((out["value"], out["direction"], out["why"]), (12.5, "minimize", "ms is 12.5 (minimize)"))

    def test_the_why_names_what_decided_it(self) -> None:
        self.assertEqual(spec_items.result_of(item(tests=[T1, T2]), ev({T1: "pass", T2: "fail"}))["why"],
                         f"1 of 2 linked tests fails: {T2}")
        self.assertEqual(spec_items.result_of(item(verify="kpi", kpi=BETWEEN), ev(kpis={"fps": 24}))["why"],
                         "fps is 24, outside its bound (30 to 60)")
        self.assertIn("inspection", spec_items.result_of(item(verify="inspection"), ev())["why"])


#: (name, a line of spec_items.py, its replacement): each must turn a RESULT_CASES row red
MUTANTS = [
    ("a fail needs every test to fail", "    failing = [test for test, result in marks if result == \"fail\"]\n",
     "    failing = [test for test, result in marks if result == \"fail\"] if all(r == \"fail\" for _t, r in marks) else []\n"),
    ("one passing test is enough", "    waiting = [test for test, result in marks if result != \"pass\"]\n",
     "    waiting = [test for test, result in marks if result != \"pass\"] if not any(r == \"pass\" for _t, r in marks) else []\n"),
    ("a deferred item is judged", "    if item.get(\"status\") == \"deferred\":\n",
     "    if False:\n"),
    ("< reads as <=", "    return {\"<\": value < bound, \"<=\": value <= bound,",
     "    return {\"<\": value <= bound, \"<=\": value <= bound,"),
    ("between excludes its edges", "        return low <= value <= high\n", "        return low < value < high\n"),
    ("a shall may minimize", "        if item.get(\"verb\") == \"shall\":\n", "        if False:\n"),
    ("a test not run reads as a pass", "    marks = [(test, ev.tests.get(test, \"not_run\")) for test in tests]\n",
     "    marks = [(test, ev.tests.get(test, \"pass\")) for test in tests]\n"),
    ("the marker is ignored", "    return list(dict.fromkeys([*named, *ev.marked.get(item[\"id\"], [])]))\n",
     "    return list(dict.fromkeys(named))\n"),
    ("an objective reads as a pass", "        return {\"result\": \"measured\", \"why\":",
     "        return {\"result\": \"pass\", \"why\":"),
    ("an indirect method ignores its tests", "    if verify == \"test\" or (verify in INDIRECT and tests):\n",
     "    if verify == \"test\":\n"),
]


def mutant(old: str, new: str) -> types.ModuleType:
    source = Path(spec_items.__file__).read_text(encoding="utf-8")
    assert source.count(old) == 1, f"the mutation's line is not in spec_items.py exactly once: {old!r}"
    module = types.ModuleType("vibetracks.core._spec_items_mutant")
    module.__package__ = "vibetracks.core"
    sys.modules[module.__name__] = module      # dataclasses look their module up while the class is made
    try:
        exec(compile(source.replace(old, new), spec_items.__file__, "exec"), module.__dict__)  # noqa: S102
    finally:
        sys.modules.pop(module.__name__, None)
    return module


class MutationTest(unittest.TestCase):
    def test_every_mutant_is_caught(self) -> None:
        self.assertGreaterEqual(len(MUTANTS), 6)
        for name, old, new in MUTANTS:
            with self.subTest(name):
                wrong = [case for case, want, got in result_cases(mutant(old, new)) if want != got]
                self.assertTrue(wrong, f"the mutant '{name}' survived every case")

    def test_the_original_survives_its_own_ruler(self) -> None:
        same = mutant("RANK = {", "RANK = {")
        self.assertEqual([c for c, w, g in result_cases(same) if w != g], [])


# ---------------------------------------------------------------- the fold, the score, the lint, the ids


def rec(n: int, minute: int, kind: str, sid: str = "X-1.1", track: str = "t", **fields) -> dict:
    return {"schema": "vt-record/1", "id": f"rec-spec-{n:04d}", "ts": f"2026-10-09T12:{minute:02d}:00Z", "host": HOST,
            "type": "spec", "track": track, "by": ME, "kind": kind, "target": {"kind": "spec", "id": sid}, **fields}


ADD = {"statement": "The x shall y", "verb": "shall", "verify": "test", "sources": [{"kind": "quote", "text": "q"}]}


class FoldTest(unittest.TestCase):
    def fold(self, records: list[dict]) -> tuple[dict, list]:
        items, problems = spec_items.fold(records)
        return {sid: spec_items.view(i) for (_t, sid), i in items.items()}, problems

    def test_an_edit_sets_only_what_it_carries_and_the_latest_wins(self) -> None:
        views, _ = self.fold([rec(1, 0, "added", **ADD), rec(3, 9, "edited", statement="late"),
                              rec(2, 5, "edited", statement="early", status="deferred")])
        self.assertEqual((views["X-1.1"]["statement"], views["X-1.1"]["status"], views["X-1.1"]["verb"]),
                         ("late", "deferred", "shall"))

    def test_on_a_tie_the_record_read_later_wins(self) -> None:
        views, _ = self.fold([rec(1, 0, "added", **ADD), rec(2, 5, "edited", statement="first"),
                              rec(3, 5, "edited", statement="second")])
        self.assertEqual(views["X-1.1"]["statement"], "second")

    def test_withdrawn_is_off_the_list_and_false_puts_it_back(self) -> None:
        views, _ = self.fold([rec(1, 0, "added", **ADD), rec(2, 5, "edited", withdrawn=True)])
        self.assertIsNone(views["X-1.1"])
        views, _ = self.fold([rec(1, 0, "added", **ADD), rec(2, 5, "edited", withdrawn=True),
                              rec(3, 6, "edited", withdrawn=False)])
        self.assertEqual(views["X-1.1"]["statement"], "The x shall y")

    def test_a_second_add_of_one_id_is_said_and_never_merged(self) -> None:
        views, problems = self.fold([rec(1, 0, "added", **ADD), rec(2, 5, "added", **{**ADD, "statement": "Other"})])
        self.assertEqual(views["X-1.1"]["statement"], "The x shall y")
        self.assertEqual(len(problems), 1)
        self.assertIn("added twice", problems[0]["what"])

    def test_an_edit_of_an_id_never_added_is_ignored_and_said(self) -> None:
        views, problems = self.fold([rec(1, 0, "edited", statement="x")])
        self.assertEqual((views, len(problems)), ({}, 1))

    def test_another_type_or_a_bad_id_is_not_a_spec_item(self) -> None:
        self.assertEqual(self.fold([{**rec(1, 0, "added", **ADD), "type": "feedback"}, rec(2, 0, "added", "X-1", **ADD)]),
                         ({}, []))

    def test_tracks_are_kept_apart(self) -> None:
        items, _ = spec_items.fold([rec(1, 0, "added", **ADD), rec(2, 0, "added", track="u", **ADD)])
        self.assertEqual(sorted(items), [("t", "X-1.1"), ("u", "X-1.1")])


class ScoreTest(unittest.TestCase):
    def test_the_shall_percent_counts_active_shalls_only(self) -> None:
        rows = [{"verb": "shall", "status": "active", "result": "pass"},
                {"verb": "shall", "status": "active", "result": "fail"},
                {"verb": "shall", "status": "active", "result": "unverified"},
                {"verb": "shall", "status": "deferred", "result": "deferred"},
                {"verb": "should", "status": "active", "result": "fail"},
                {"verb": "should", "status": "active", "result": "measured", "kpi": {"id": "k", "op": "minimize"}}]
        self.assertEqual(spec_items.score_of(rows), {
            "shall_total": 3, "shall_passing": 1, "shall_failing": 1, "shall_unverified": 1, "shall_pct": 33.3,
            "should_total": 2, "should_passing": 0, "should_failing": 1, "should_objectives": 1, "deferred": 1})

    def test_no_shall_is_null_never_zero(self) -> None:
        self.assertIsNone(spec_items.score_of([{"verb": "should", "status": "active", "result": "pass"}])["shall_pct"])


class LintAndIdTest(unittest.TestCase):
    def test_the_attributes_a_machine_can_check(self) -> None:
        self.assertEqual(spec_items.lint_of(item(statement="The x shall y and shall z")),
                         ["not singular: one shall or should per statement"])
        self.assertEqual(spec_items.lint_of(item(statement="The x should y")), ["says should, but its verb is shall"])
        self.assertEqual(spec_items.lint_of(item("should", statement="The x shall y")), ["says shall, but its verb is should"])
        self.assertEqual(spec_items.lint_of(item(sources=[]))[-1][:9], "no source")
        self.assertEqual(spec_items.lint_of(item()), [])

    def test_mint_never_reuses_an_id(self) -> None:
        self.assertEqual(spec_items.mint("VT-076", []), "VT-076.1")
        self.assertEqual(spec_items.mint("VT-076", ["VT-076.1", "VT-076.10", "VT-077.12", "VT-076.1.2"]), "VT-076.11")
        self.assertEqual(spec_items.mint("robotdx", ["robotdx.3"]), "robotdx.4")

    def test_the_marker_and_the_core_agree_on_a_spec_items_form(self) -> None:
        self.assertEqual(marks.SPEC_ITEM_ID.pattern, spec_items.SPEC_ID.pattern)
        for good in ("VT-076.1", "VT-076.1.2", "robotdx.3"):
            self.assertTrue(spec_items.SPEC_ID.match(good), good)
        for bad in ("VT-076", "VT-076.", ".1", "a b.1", "VT-076.12345"):
            self.assertFalse(spec_items.SPEC_ID.match(bad), bad)
        self.assertEqual(marks.proves("VT-076.1", purpose="p")(lambda: None).__vibetracks_proves__, [("VT-076.1", "p")])
        with self.assertRaises(ValueError):
            marks.proves("sidebar", purpose="p")


# ---------------------------------------------------------------- vt state over the fixture

#: fixtures/iterations/make_iterations.py's table: id -> (verb, verify, status, result)
ITEMS = {
    "BB-010.1": ("shall", "test", "active", "pass"),
    "BB-010.2": ("shall", "test", "active", "pass"),
    "BB-010.3": ("shall", "kpi", "active", "pass"),
    "BB-010.4": ("should", "kpi", "active", "measured"),
    "BB-010.5": ("shall", "kpi", "active", "fail"),
    "BB-020.1": ("should", "test", "active", "pass"),
    "BB-020.2": ("shall", "inspection", "active", "unverified"),
    "BB-030.1": ("shall", "demonstration", "active", "pass"),
    "BB-030.2": ("shall", "test", "active", "unverified"),
    "BB-040.1": ("should", "test", "deferred", "deferred"),
}
TEST_A = "unit:tests/test_chart.py::Chart::test_one_dot_per_iteration"
TEST_D = "unit:tests/test_demo.py::Demo::test_records_the_flow"


class FixtureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.result = state.compute(context())
        cls.doc = cls.result["tracks"]["t-chart"]
        cls.items = {row["id"]: row for row in cls.doc["spec_items"]}
        cls.issues = {row["id"]: row for row in cls.result["state"]["issues"]["items"]}

    def test_every_item_and_its_result(self) -> None:
        self.assertEqual({i: (r["verb"], r["verify"], r["status"], r["result"]) for i, r in self.items.items()}, ITEMS)
        self.assertEqual(list(self.items), sorted(ITEMS), "in id order; the withdrawn BB-040.2 is off the list")

    def test_the_score(self) -> None:
        self.assertEqual(self.doc["spec_score"], {
            "shall_total": 7, "shall_passing": 4, "shall_failing": 1, "shall_unverified": 2, "shall_pct": 57.1,
            "should_total": 2, "should_passing": 1, "should_failing": 0, "should_objectives": 1, "deferred": 1})
        summary = next(t for t in self.result["state"]["tracks"] if t["id"] == "t-chart")
        self.assertEqual(summary["spec_score"], self.doc["spec_score"], "the summary carries it for Home")

    def test_tests_by_name_and_by_marker_with_where_they_ran(self) -> None:
        self.assertEqual(self.items["BB-010.1"]["tests"], [{"id": TEST_A, "result": "pass", "from": "item",
                                                            "sha": "a11ce0000005", "t": "2026-10-08T09:00:00Z"}])
        self.assertEqual(self.items["BB-030.1"]["tests"], [{"id": TEST_D, "result": "pass", "from": "marker",
                                                            "sha": "a11ce0000005", "t": "2026-10-08T09:00:00Z"}])

    def test_kpi_items_read_the_kpis_latest_counted_value(self) -> None:
        self.assertEqual(self.items["BB-010.3"]["kpi"], {"id": "chart_ms", "op": "<=", "value": 250, "latest": 205})
        self.assertEqual((self.items["BB-010.5"]["kpi"]["latest"], self.items["BB-010.5"]["why"]),
                         (24, "fps is 24, outside its bound (30 to 60)"))
        self.assertEqual((self.items["BB-010.4"]["value"], self.items["BB-010.4"]["direction"]), (812, "minimize"))

    def test_sources_list_the_feedback_that_became_the_item(self) -> None:
        self.assertEqual(self.items["BB-010.1"]["sources"], [
            {"kind": "quote", "text": "I want this concept of Iteration", "ref": "Daily Note Oct 29"},
            {"kind": "feedback", "ref": "fb-0000b002", "auto": True, "polarity": "positive",
             "title": "2026-10-07 Seeing every candidate as a dot is great"}])
        self.assertEqual(self.items["BB-010.2"]["sources"], [{"kind": "feedback", "ref": "fb-0000b001"}],
                         "a source said and a row that became it are one entry")
        self.assertEqual(self.items["BB-010.3"]["sources"][-1]["ref"], "chart:slow-draw", "a producer's row too")

    def test_who_added_who_edited_and_the_lint(self) -> None:
        self.assertEqual(self.items["BB-030.2"]["added_by"]["agent"], "claude-code")
        self.assertEqual(self.items["BB-010.1"]["edited"], {"ts": "2026-10-06T08:00:00Z", "by": "owner"})
        self.assertEqual(self.items["BB-010.1"]["statement"],
                         "The score chart shall draw one point per iteration, coloured by its verdict")
        self.assertEqual(self.items["BB-020.2"]["lint"], ["not singular: one shall or should per statement"])
        self.assertEqual([i for i, r in self.items.items() if r.get("lint")], ["BB-020.2"])

    def test_a_feedback_rows_proof_follows_its_spec_item(self) -> None:
        """PEP 0018's gap F-1, closed: the row is guarded by the item it became, through PEP 0016's lifecycle."""

        rows = {i: (r["became"], r["proof"]["state"]) for i, r in self.issues.items() if "became" in r}
        self.assertEqual(rows, {
            "fb-0000b001": ({"id": "BB-010.2", "result": "pass", "statement": "The score chart shall name its score on the "
                             "y axis"}, "closed"),
            "fb-0000b002": ({"id": "BB-010.1", "result": "pass", "statement": "The score chart shall draw one point per "
                             "iteration, coloured by its verdict"}, "green"),
            "chart:slow-draw": ({"id": "BB-010.3", "result": "pass", "statement": "The score chart shall draw 500 "
                                 "iterations within 250 ms"}, "green"),
            "fb-0000b003": ({"id": "BB-040.2", "result": None, "missing": True}, "unguarded")})
        self.assertEqual(self.issues["fb-0000b004"]["proof"]["state"], "unguarded", "no became: as PEP 0018 left it")
        self.assertNotIn("became", self.issues["fb-0000b004"])
        b001 = self.issues["fb-0000b001"]
        self.assertEqual((b001["proof"]["since"], b001["work"]["state"], b001["spec"][0]),
                         ("2026-10-09T09:00:00Z", "done", {"id": "BB-010.2", "title": "The score chart shall name its "
                                                            "score on the y axis", "from": "became"}))
        b002 = self.issues["fb-0000b002"]["proof"]
        self.assertEqual((b002["watching_day"], b002["notes"]),
                         (1, ["never seen red: no counted main run measured its spec item failing"]))
        self.assertEqual(self.issues["chart:slow-draw"]["proof"]["since"], "2026-10-08T13:30:00Z",
                         "a KPI item's proof reads the KPI's counted points")

    def test_the_documents_validate_with_both_validators(self) -> None:
        docs = [(json.loads(state.dumps_doc(self.result["state"])), "vt-state-1")]
        docs += [(json.loads(state.dumps_doc(d)), "vt-state-track-1") for d in self.result["tracks"].values()]
        for doc, name in docs:
            with self.subTest(name, track=doc.get("id")):
                self.assertEqual([str(e) for e in schema.validator(name).errors(doc)], [])
                if Oracle is not None:
                    strict = json.loads((REPO / "schemas" / f"{name}.schema.json").read_text(encoding="utf-8"))
                    self.assertEqual([e.message for e in Oracle(strict).iter_errors(doc)], [])

    def test_vt_check_strict_passes_the_fixture(self) -> None:
        done = subprocess.run([sys.executable, "-m", "vibetracks", "check", "--strict", str(FIX / "spaces" / "demo")],
                              capture_output=True, text=True, cwd=REPO, timeout=120)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("0 errors · 0 warnings", done.stdout)

    def test_the_story_bundle_is_this_computation(self) -> None:
        fresh = state.bundle_files(self.result)
        for rel in ("state.json", "tracks/t-chart.json", "tracks/t-plain.json"):
            with self.subTest(rel):
                self.assertEqual(fresh[rel], (BUNDLE / rel).read_text(encoding="utf-8"))


class UnchangedTest(unittest.TestCase):
    """A track or a space without any of PEP 0019: its files are byte for byte what they were."""

    def test_a_track_without_a_spec_carries_none_of_it(self) -> None:
        doc = state.compute(context())["tracks"]["t-plain"]
        self.assertFalse({"spec_items", "spec_score", "iterations"} & set(doc))
        self.assertNotIn("spec_score", doc["summary"])

    def test_every_other_story_bundle_is_byte_identical(self) -> None:
        sys.path.insert(0, str(REPO / "storybook" / "scripts"))
        try:
            import make_bundle  # noqa: PLC0415
        finally:
            sys.path.pop(0)
        for path, root, out in make_bundle.SETS:
            if out.name == "bundle-iterations":
                continue
            fresh = make_bundle.files(path, root, out)
            for rel, text in fresh.items():
                with self.subTest(bundle=out.name, file=rel):
                    self.assertEqual(text, (out / rel).read_text(encoding="utf-8"))
                    self.assertNotIn('"spec_items"', text)
                    self.assertNotIn('"iterations"', text)


# ---------------------------------------------------------------- the contracts


RECORD = {"schema": "vt-record/1", "id": "rec-000001", "ts": "2026-10-09T10:00:00Z", "host": HOST, "type": "spec",
          "track": "arm", "by": ME, "kind": "added", "target": {"kind": "spec", "id": "VT-076.1"},
          "statement": "The KPI chart shall draw one line per platform", "verb": "shall", "verify": "test",
          "tests": ["tests/test_x.py::X::test_lines"], "sources": [{"kind": "feedback", "ref": "fb-0000abcd"}]}


class SchemaTest(unittest.TestCase):
    def check(self, name: str, doc: dict, valid: bool) -> None:
        self.assertEqual(schema.validator(name).errors(doc) == [], valid, schema.validator(name).errors(doc))
        if Oracle is not None:
            strict = json.loads((REPO / "schemas" / f"{name}.schema.json").read_text(encoding="utf-8"))
            self.assertEqual(not list(Oracle(strict).iter_errors(doc)), valid)

    def test_a_spec_record(self) -> None:
        self.check("vt-record-1", RECORD, True)
        edit = {k: v for k, v in RECORD.items() if k not in ("statement", "verb", "verify", "tests", "sources")}
        self.check("vt-record-1", {**edit, "kind": "edited", "status": "deferred"}, True)
        self.check("vt-record-1", {**edit, "kind": "edited", "kpi": {"id": "fps", "op": "between", "low": 30, "high": 60}},
                   True)
        self.check("vt-record-1", {**edit, "kind": "edited", "kpi": {"id": "ms", "op": "minimize"}}, True)
        self.check("vt-record-1", {**edit, "kind": "edited", "withdrawn": True}, True)
        for broken in ({"verb": "must"}, {"verify": "vibes"}, {"kind": "filed"}, {"target": {"kind": "spec", "id": "VT-076"}},
                       {"target": {"kind": "issue", "id": "VT-076.1"}}, {"statement": ""}, {"status": "future"},
                       {"kpi": {"id": "ms", "op": "<="}}, {"kpi": {"id": "ms", "op": "between", "low": 1}},
                       {"sources": [{"kind": "note"}]}, {"sources": [{"kind": "quote", "ref": "x"}]},
                       {"sources": [{"kind": "tweet", "ref": "x"}]}, {"tests": ["x" * 501]}, {"description": "x" * 4001}):
            with self.subTest(broken=broken):
                self.check("vt-record-1", {**RECORD, **broken}, False)
        self.check("vt-record-1", {k: v for k, v in RECORD.items() if k != "verify"}, False)

    def test_feedback_may_name_the_spec_item_it_became(self) -> None:
        fb = {**{k: v for k, v in RECORD.items() if k not in ("statement", "verb", "verify", "tests", "sources")},
              "type": "feedback", "kind": "filed", "target": {"kind": "issue", "id": "fb-0000abcd"}}
        self.check("vt-record-1", {**fb, "became": "VT-076.1"}, True)
        self.check("vt-record-1", {**fb, "became": None}, True)
        self.check("vt-record-1", {**fb, "kind": "override", "target": {"kind": "issue", "id": "p:1"}, "became": "VT-1.1"}, True)
        self.check("vt-record-1", {**fb, "became": "VT-076"}, False)
        self.check("vt-record-1", {**fb, "became": 3}, False)

    def test_a_notes_objective_and_its_edit(self) -> None:
        note = {"vibe-track": 1, "vibe-id": "arm", "vibe-title": "Arm"}
        self.check("vt-track-1", {**note, "vibe-objective": "VT-076.4"}, True)
        self.check("vt-track-1", {**note, "vibe-objective": {"kpis": [{"id": "ms", "weight": 2, "direction": "minimize"},
                                                                       {"id": "fps"}]}}, True)
        for broken in ("VT-076", {"kpis": []}, {"kpis": [{"id": "ms", "weight": 0}]}, {"kpis": [{"id": "ms", "x": 1}]},
                       {"kpis": [{"id": "ms", "direction": "lower"}]}):
            with self.subTest(broken=broken):
                self.check("vt-track-1", {**note, "vibe-objective": broken}, False)
        self.assertIn("vibe-objective", schema.load("vt-record-1")["properties"]["key"]["enum"])


# ---------------------------------------------------------------- the feature tree and the marker


class TreeTest(unittest.TestCase):
    """A real spec run of a test marked with a spec item's id: the run's row names the item (what vt state links it
    by), and the feature tree places the test under the item's feature, saying no problem about the id."""

    def test_a_check_proving_a_spec_item_sits_under_its_feature(self) -> None:
        from vibetracks.spec.tree import build_tree, walk  # noqa: PLC0415

        from .test_spec_tree import SpecRepo, git  # noqa: PLC0415

        repo = SpecRepo()
        self.addCleanup(repo.close)
        repo.checks.write_text(
            "import unittest\n\nfrom vibetracks.spec.marks import proves\n\n\n"
            "class Items(unittest.TestCase):\n"
            "    @proves(\"DM-3.1\", purpose=\"A card dropped on Done writes the note\")\n"
            "    def test_item(self):\n        self.assertTrue(True)\n\n"
            "    @proves(\"track.2\", purpose=\"A requirement of the track itself\")\n"
            "    def test_track_item(self):\n        self.assertTrue(True)\n", encoding="utf-8")
        git(repo.root, "add", "-A")
        git(repo.root, "commit", "-q", "-m", "items")
        done = repo.run()
        rows = [json.loads(line) for line in (Path(done["out"]) / done["rows"][0]["items"]["path"]).read_text().splitlines()]
        self.assertEqual({r["title"]: r["features"] for r in rows}, {"test_item": ["DM-3.1"], "test_track_item": ["track.2"]})
        tree = build_tree(repo.config())
        dm3 = next(n for n in walk(tree["root"]) if n["id"] == "feature:DM-3")
        self.assertEqual([(c["title"], c["purpose"]) for c in dm3["children"] if c["kind"] == "check"],
                         [("test_item", "A card dropped on Done writes the note")])
        self.assertFalse([p for p in tree["problems"] if "DM-3.1" in p or "track.2" in p])


# ---------------------------------------------------------------- act/feedback became


class ActTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        # WHY a copy: an edit of a feedback row writes its note (PEP 0023)
        self.space = Path(folder.name) / "demo"
        shutil.copytree(FIX / "spaces" / "demo", self.space)
        self.server = Server(Path(folder.name), spaces=[f"demo={self.space}"])
        self.addCleanup(self.server.close)
        shutil.rmtree(self.server.bundle)
        shutil.copytree(BUNDLE, self.server.bundle)

    def test_became_alone_on_a_row_and_on_a_producers_row(self) -> None:
        note = next(p for p in (self.space / "feedback").glob("*.md") if "id: fb-0000b004\n" in p.read_text(encoding="utf-8"))
        status, body = self.server.act("feedback", {"track": "t-chart", "id": "fb-0000b004", "became": "BB-030.2"})
        self.assertEqual(status, 202, body)
        self.assertIn("became: BB-030.2\n", note.read_text(encoding="utf-8"))
        status, body = self.server.act("feedback", {"track": "t-chart", "polarity": "negative", "observed": "x", "desired": "y"})
        self.assertEqual(status, 202, body)
        status, body = self.server.act("feedback", {"track": "t-chart", "id": "chart:slow-draw", "became": None})
        self.assertEqual(status, 202, body)
        record = next(r for r in self.server.spooled() if r["id"] == body["record"])
        self.assertEqual((record["kind"], record["became"]), ("override", None))
        self.assertEqual(schema.validator("vt-record-1").errors(record), [])

    def test_refused(self) -> None:
        for payload, want in (({"track": "t-chart", "id": "fb-0000b004", "became": "BB-040.2"}, 404),
                              ({"track": "t-chart", "id": "fb-0000b004", "became": "BB-999.1"}, 404),
                              ({"track": "t-chart", "id": "fb-0000b004", "became": "not an id"}, 400),
                              ({"track": "t-chart", "id": "fb-0000b004", "became": 3}, 400)):
            with self.subTest(payload=payload):
                status, body = self.server.act("feedback", payload)
                self.assertEqual(status, want, body)
        self.assertEqual(self.server.spooled(), [])


# ---------------------------------------------------------------- the share's export


class ExportTest(unittest.TestCase):
    def test_spec_items_travel_without_who_or_a_host_path(self) -> None:
        share = export.Share("demo", "pub", {"audience": {"public": True}, "tracks": ["t-chart"]}, Path("x"))
        with tempfile.TemporaryDirectory() as raw:
            space = Path(raw) / "demo"
            shutil.copytree(FIX / "spaces" / "demo", space)
            records = space / "records" / HOST / "2026-10-03.jsonl"
            lines = [json.loads(line) for line in records.read_text(encoding="utf-8").splitlines()]
            lines[0]["sources"].append({"kind": "note", "ref": "/home/someone/vault/Chart.md"})
            records.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
            built = export.build(context(space), share)
        self.assertEqual(built.findings, [], "the leak scan and the strict schemas pass the export")
        doc = json.loads(built.files["tracks/t-chart.json"])
        self.assertEqual([i["id"] for i in doc["spec_items"]], sorted(ITEMS))
        self.assertFalse([i for i in doc["spec_items"] if "added_by" in i or "edited" in i])
        self.assertEqual(doc["spec_items"][0]["sources"][1], {"kind": "note", "ref": "(a file on the owner's machine)"})
        self.assertEqual([i["verdict"] for i in doc["iterations"]["items"]][:3], ["failed", "failed", "kept"])
        self.assertFalse([i for i in doc["iterations"]["items"] if "by" in i])
        summary = json.loads(built.files["state.json"])["tracks"][0]
        self.assertEqual(summary["spec_score"]["shall_pct"], 57.1)


# ---------------------------------------------------------------- vt spec, end to end


class CliTest(TwoMachines):
    def test_add_edit_defer_activate_withdraw_list_and_became(self) -> None:
        shall = self.ws.json("spec", "arm", "add", "--shall", "The arm shall stop within 2 mm", "--verify", "test",
                             "--feature", "ARM-001", "--test", "tests/test_arm.py::Arm::test_stop",
                             "--source", "quote:Stop within 2 mm", agent="s-1")
        self.assertEqual((shall["type"], shall["kind"], shall["target"], shall["verb"], shall["by"]["sid"]),
                         ("spec", "added", {"kind": "spec", "id": "ARM-001.1"}, "shall", "fake:s-1"))
        should = self.ws.json("spec", "arm", "add", "--should", "The arm should move as fast as possible", "--verify",
                              "kpi", "--kpi", "cycle_s minimize", "--source", "note:Arm design (2026-10-01)")
        self.assertEqual((should["target"]["id"], should["kpi"]), ("arm.1", {"id": "cycle_s", "op": "minimize"}))
        gate = self.ws.json("spec", "arm", "add", "--shall", "The arm shall reach in 0.5 to 2 s", "--verify", "kpi",
                            "--kpi", "reach_s between 0.5 2", "--feature", "ARM-001", "--source", "url:https://example.com")
        self.assertEqual((gate["target"]["id"], gate["kpi"]), ("ARM-001.2", {"id": "reach_s", "op": "between", "low": 0.5,
                                                                             "high": 2}))
        edited = self.ws.json("spec", "arm", "edit", "ARM-001.1", "--statement", "The arm shall stop within 1 mm")
        self.assertEqual((edited["kind"], edited["statement"]), ("edited", "The arm shall stop within 1 mm"))
        self.assertNotIn("verb", edited, "an edit carries only what it sets")
        self.assertEqual(self.ws.json("spec", "arm", "defer", "arm.1")["status"], "deferred")
        self.assertEqual(self.ws.json("spec", "arm", "activate", "arm.1")["status"], "active")
        self.assertEqual(self.ws.json("spec", "arm", "withdraw", "ARM-001.2")["withdrawn"], True)
        fb = self.ws.json("feedback", "arm", "add", "--negative", "--observed", "It overshoots", "--desired", "Stop dead")
        rid = fb["target"]["id"]
        self.ws.json("feedback", "arm", "edit", rid, "--became", "ARM-001.1")
        self.assertIn("became: ARM-001.1\n", Path(fb["path"]).read_text(encoding="utf-8"))
        both = self.ws.json("spec", "arm", "add", "--shall", "The arm shall hold 1 kg", "--verify", "test", "--from-feedback", rid)
        self.assertEqual(both["sources"], [{"kind": "feedback", "ref": rid}])
        self.assertIn(f"became: {both['target']['id']}\n", Path(fb["path"]).read_text(encoding="utf-8"))
        for bad in (("spec", "arm", "add", "--verify", "test", "--source", "quote:x"),                    # no statement
                    ("spec", "arm", "add", "--shall", "x", "--source", "quote:x"),                        # no method
                    ("spec", "arm", "add", "--shall", "The arm shall x", "--verify", "test"),             # no source
                    ("spec", "arm", "add", "--shall", "x", "--should", "y", "--verify", "test", "--source", "quote:x"),
                    ("spec", "arm", "add", "--shall", "x", "--verify", "kpi", "--kpi", "a minimize", "--source", "quote:x"),
                    ("spec", "arm", "add", "--shall", "x", "--verify", "kpi", "--source", "quote:x"),     # no KPI
                    ("spec", "arm", "add", "--shall", "x", "--verify", "test", "--source", "tweet:x"),
                    ("spec", "arm", "add", "--shall", "x", "--verify", "test", "--source", "quote:x", "--id", "arm.1"),
                    ("spec", "arm", "edit", "ARM-001.2", "--statement", "x"),                              # withdrawn
                    ("spec", "arm", "edit", "ARM-001.1"),                                                  # nothing set
                    ("spec", "arm", "defer", "ZZ-1.1"),
                    ("spec", "arm", "defer", "arm.1", "--statement", "x"),                                # no fields
                    ("spec", "arm", "add", "--shall", "The arm shall x", "--verify", "test",              # no such row
                     "--from-feedback", "fb-0000ffff"),
                    ("feedback", "arm", "edit", rid, "--became", "ARM-001.2"),                             # withdrawn
                    ("feedback", "arm", "edit", rid, "--became", "nope")):
            with self.subTest(bad=bad):
                done = self.ws.vt(*bad)
                self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.drain(self.ws)
        check = self.ws.vt("check", "--strict", str(self.work))
        self.assertEqual(check.returncode, 0, check.stdout)
        doc = json.loads(self.ws.ok("state", "--json"))
        listed = json.loads(self.ws.ok("spec", "arm", "list", "--json"))
        items = {i["id"]: i for i in listed["spec_items"]}
        self.assertEqual({i: (r["verb"], r["result"]) for i, r in items.items()},
                         {"ARM-001.1": ("shall", "unverified"), "arm.1": ("should", "unverified"),
                          "arm.2": ("shall", "unverified")})
        self.assertEqual(items["arm.2"]["sources"], [{"kind": "feedback", "ref": rid}], "said once, never twice")
        self.assertEqual(items["ARM-001.1"]["sources"], [{"kind": "quote", "text": "Stop within 2 mm"}],
                         "the row became arm.2 later, so it is no longer ARM-001.1's source")
        self.assertEqual(listed["spec_score"]["shall_total"], 2)
        rows = {r["id"]: r for r in (doc.get("issues") or {}).get("items", [])}
        self.assertEqual(rows[rid]["became"]["id"], "arm.2", "the later --from-feedback is the row's became")
        text = self.ws.ok("spec", "arm", "list")
        self.assertIn("0 of 2 shalls pass", text)


if __name__ == "__main__":
    unittest.main()
