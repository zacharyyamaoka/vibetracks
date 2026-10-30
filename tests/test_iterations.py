"""Iterations (PEP 0019): a candidate plus its evaluation under a frozen ruler, ``G<gen>-<variant>``, its verdict computed.

    python3 -m pytest -q tests/test_iterations.py          (from the repo root)

Zach, 2026-10-29: "Iterations should have like a id that always increments GEN1-1 and the secondary Id can be like the
version of it", "what if you have like parralel branches? thats fine you can show multilpe results per like iteration
step", and the Evo chart's colours read as shalls and shoulds (the sharpened callout he accepted): failed breaks a
shall, kept is a new best, discarded is feasible and not better. Every expected value below was written by hand from
the case or from the fixture's table (``fixtures/iterations/make_iterations.py``), never read back from ``vt state``.

The verdict rule is mutation-tested (:class:`MutationTest`): one line of ``vibetracks/core/iterations.py`` at a time
(a failed candidate judged on its score, a tie kept, the direction ignored, the first feasible not kept, a failed one
moving the best, an unscored one kept, the best reported as the candidate's own), each caught by :data:`VERDICT_CASES`;
the numbering's mutants by :data:`ASSIGN_CASES`.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from vibetracks.core import iterations, rules, schema, state

from .test_core_records import TwoMachines
from .test_spec_items import FIX, context

try:
    from jsonschema import Draft202012Validator as Oracle
except ImportError:  # pragma: no cover - the oracle is a test dependency only
    Oracle = None

REPO = Path(__file__).resolve().parents[1]
UTC = timezone.utc
HOST = "b55e9683-7854-4121-a56a-9bae7c3ab1da"
C = {n: f"a11ce000000{n}" for n in range(1, 6)}


# ---------------------------------------------------------------- the verdicts

S = iterations.Scored


def ok(objective, pct=100.0):
    return S([], pct, objective)


def broken(objective, *shalls):
    return S(list(shalls) or ["X-1.1"], 50.0, objective)


#: (case, direction, the scores in order, the verdicts, the best so far after each)
VERDICT_CASES = [
    ("a candidate that breaks a shall is failed, whatever its score", "maximize", [broken(1.0)], ["failed"], [None]),
    ("the first feasible scored candidate is kept", "maximize", [broken(9), ok(50)], ["failed", "kept"], [None, 50]),
    ("strictly better is kept; an equal score is discarded", "maximize", [ok(60), ok(60), ok(70)],
     ["kept", "discarded", "kept"], [60, 60, 70]),
    ("minimize: lower is better", "minimize", [ok(240), ok(230), ok(250), ok(230)],
     ["kept", "kept", "discarded", "discarded"], [240, 230, 230, 230]),
    ("a failed candidate never moves the best", "maximize", [ok(50), broken(99), ok(40)],
     ["kept", "failed", "discarded"], [50, 50, 50]),
    ("not scored is discarded and moves nothing", "maximize", [ok(None), ok(10)], ["discarded", "kept"], [None, 10]),
    ("lexicographic: a better objective never buys back a broken shall", "minimize", [ok(240), broken(190), ok(230)],
     ["kept", "failed", "kept"], [240, 240, 230]),
    ("negative sums compare as numbers", "maximize", [ok(-5), ok(-3), ok(-4)], ["kept", "kept", "discarded"],
     [-5, -3, -3]),
    ("feasible with every shall unverified still competes", "maximize", [S([], 0.0, 0.0), S([], 0.0, 0.0)],
     ["kept", "discarded"], [0.0, 0.0]),
]


def verdict_cases(module) -> list[tuple[str, object, object]]:
    out = []
    for name, direction, scores, verdicts, best in VERDICT_CASES:
        try:
            rows = module.verdicts(scores, direction)
            got = ([r["verdict"] for r in rows], [r["best_so_far"] for r in rows])
        except Exception as exc:  # noqa: BLE001 - a mutant that crashes is caught too
            got = f"raised {type(exc).__name__}"
        out.append((name, (verdicts, best), got))
    return out


class VerdictTest(unittest.TestCase):
    def test_every_case(self) -> None:
        for name, want, got in verdict_cases(iterations):
            with self.subTest(name):
                self.assertEqual(got, want)

    def test_the_why_names_the_shalls_and_the_numbers(self) -> None:
        rows = iterations.verdicts([broken(1, "A-1.1", "A-1.2", "A-1.3", "A-1.4"), ok(240), ok(230), ok(235)], "minimize")
        self.assertEqual([r["why"] for r in rows], [
            "breaks 4 shalls: A-1.1, A-1.2, A-1.3 and 1 more", "the first feasible candidate, at 240",
            "230 beats the best so far, 240", "235 is not better than the best so far, 230"])
        self.assertEqual([r["best_index"] for r in rows], [None, 1, 2, 2])


# ---------------------------------------------------------------- the numbering


def cand(key: str, minute: int, source: str = "record", **extra) -> iterations.Candidate:
    when = datetime(2026, 10, 9, 12, minute, tzinfo=UTC)
    return iterations.Candidate(key=key, t=when, t_text=rules.fmt_ts(when), source=source, **extra)


#: (case, candidates, [(key, id, parent id)] in order)
ASSIGN_CASES = [
    ("serial commits on main: one generation each, each the previous one's child",
     [cand("main:a", 0, "main"), cand("main:b", 1, "main"), cand("main:c", 2, "main")],
     [("main:a", "G1-1", None), ("main:b", "G2-1", "G1-1"), ("main:c", "G3-1", "G2-1")]),
    ("parallel variants of one parent share a generation, numbered in order",
     [cand("main:a", 0, "main"), cand("x", 1, parent="main:a"), cand("y", 2, parent="main:a"), cand("z", 3, parent="main:a")],
     [("main:a", "G1-1", None), ("x", "G2-1", "G1-1"), ("y", "G2-2", "G1-1"), ("z", "G2-3", "G1-1")]),
    ("a sibling shares its sibling's generation and parent",
     [cand("main:a", 0, "main"), cand("x", 1, parent="main:a"), cand("y", 2, sibling_of="x")],
     [("main:a", "G1-1", None), ("x", "G2-1", "G1-1"), ("y", "G2-2", "G1-1")]),
    ("the generation always increments for a serial candidate, after any variant",
     [cand("main:a", 0, "main"), cand("x", 1, parent="main:a"), cand("y", 2, parent="main:a"), cand("main:b", 3, "main"),
      cand("w", 4, parent="x")],
     [("main:a", "G1-1", None), ("x", "G2-1", "G1-1"), ("y", "G2-2", "G1-1"), ("main:b", "G3-1", "G1-1"),
      ("w", "G3-2", "G2-1")]),
    ("a serial declared candidate's parent is the one before it",
     [cand("main:a", 0, "main"), cand("x", 1, parent="main:a"), cand("y", 2)],
     [("main:a", "G1-1", None), ("x", "G2-1", "G1-1"), ("y", "G3-1", "G2-1")]),
    ("a parent that is not earlier: read as serial",
     [cand("main:a", 0, "main"), cand("x", 1, parent="nope")],
     [("main:a", "G1-1", None), ("x", "G2-1", "G1-1")]),
    ("time order, whatever order they came in; on one instant the main line first",
     [cand("y", 5), cand("main:b", 3, "main"), cand("main:a", 3, "main"), cand("x", 3)],
     [("main:a", "G1-1", None), ("main:b", "G2-1", "G1-1"), ("x", "G3-1", "G2-1"), ("y", "G4-1", "G3-1")]),
    ("one instant: the order said, never the key",
     [cand("zz", 3, order=0), cand("aa", 3, order=1)],
     [("zz", "G1-1", None), ("aa", "G2-1", "G1-1")]),
]


def assign_cases(module) -> list[tuple[str, object, object]]:
    out = []
    for name, cands, want in ASSIGN_CASES:
        fresh = [module.Candidate(**{f: getattr(c, f) for f in ("key", "t", "t_text", "source", "parent", "sibling_of",
                                                                 "order")})
                 for c in cands]
        try:
            ordered = module.assign(fresh)
            ids = {c.key: c.id for c in ordered}
            got = [(c.key, c.id, ids.get(c.parent_key) if c.parent_key else None) for c in ordered]
        except Exception as exc:  # noqa: BLE001
            got = f"raised {type(exc).__name__}"
        out.append((name, want, got))
    return out


class AssignTest(unittest.TestCase):
    def test_every_case(self) -> None:
        for name, want, got in assign_cases(iterations):
            with self.subTest(name):
                self.assertEqual(got, want)

    def test_a_parent_that_is_not_earlier_is_said(self) -> None:
        ordered = iterations.assign([cand("x", 1, parent="nope")])
        self.assertEqual(ordered[0].problems, ["its parent nope is not an earlier iteration of this track: read as serial"])


# ---------------------------------------------------------------- the objective and the ruler


class ObjectiveTest(unittest.TestCase):
    def test_each_kind(self) -> None:
        pct = {"kind": "shall_pct", "terms": []}
        one = {"kind": "kpi", "terms": [{"id": "ms", "weight": 1, "direction": "minimize"}]}
        two = {"kind": "weighted", "terms": [{"id": "ms", "weight": 2, "direction": "minimize"},
                                             {"id": "fps", "weight": 0.5, "direction": "maximize"}]}
        self.assertEqual(iterations.objective_of(pct, 57.1, {"ms": 9}), 57.1)
        self.assertEqual(iterations.objective_of(one, 57.1, {"ms": 230}), 230, "one KPI: its value, its own direction")
        self.assertEqual(iterations.objective_of(two, None, {"ms": 230, "fps": 50}), -435.0, "-2×230 + 0.5×50")
        self.assertIsNone(iterations.objective_of(two, None, {"ms": 230}), "a term not measured: no partial sum")
        self.assertIsNone(iterations.objective_of(one, None, {}))
        self.assertIsNone(iterations.objective_of(one, None, {"ms": True}), "a boolean is not a measurement")


def spec(sid: str, verb: str = "shall", **extra) -> dict:
    return {"id": sid, "statement": f"{sid} statement", "verb": verb, "verify": "test", "status": "active",
            "tests": [], **extra}


class RulerTest(unittest.TestCase):
    def test_the_default_is_the_shall_percent(self) -> None:
        ruler = iterations.ruler_of(None, [spec("A-1.1"), spec("A-1.2", "should"), spec("A-1.3", status="deferred")], {})
        self.assertEqual((ruler["objective"]["kind"], ruler["objective"]["direction"], ruler["shall"], ruler["should"],
                          ruler["problems"]), ("shall_pct", "maximize", ["A-1.1"], ["A-1.2"], []))

    def test_one_spec_item_a_should_with_a_direction(self) -> None:
        items = [spec("A-1.1"), spec("A-1.2", "should", verify="kpi", kpi={"id": "ms", "op": "minimize"})]
        ruler = iterations.ruler_of("A-1.2", items, {})
        self.assertEqual((ruler["objective"]["kind"], ruler["objective"]["terms"], ruler["objective"]["direction"]),
                         ("spec", [{"id": "ms", "weight": 1, "direction": "minimize"}], "minimize"))
        for bad in ("A-1.1", "A-9.9"):
            with self.subTest(bad=bad):
                fallback = iterations.ruler_of(bad, items, {})
                self.assertEqual(fallback["objective"]["kind"], "shall_pct")
                self.assertEqual(len(fallback["problems"]), 1)

    def test_kpis_with_weights_and_the_catalogs_direction(self) -> None:
        ruler = iterations.ruler_of({"kpis": [{"id": "ms", "weight": 2}, {"id": "fps", "direction": "maximize"},
                                              {"id": "mystery"}]}, [], {"ms": "lower", "fps": None})
        self.assertEqual(ruler["objective"]["terms"], [{"id": "ms", "weight": 2, "direction": "minimize"},
                                                       {"id": "fps", "weight": 1, "direction": "maximize"}])
        self.assertEqual((ruler["objective"]["kind"], ruler["objective"]["title"]), ("weighted", "2×ms + 1×fps"))
        self.assertEqual(len(ruler["problems"]), 1, "a term with no direction anywhere is left out, and said")

    def test_the_hash_moves_with_what_scores_and_never_with_words(self) -> None:
        base = [spec("A-1.1", tests=["t1"]), spec("A-1.2", verify="kpi", kpi={"id": "ms", "op": "<=", "value": 250})]
        first = iterations.ruler_of(None, base, {})["hash"]
        reworded = [{**base[0], "statement": "Other words"}, base[1]]
        rebound = [base[0], {**base[1], "kpi": {"id": "ms", "op": "<=", "value": 200}}]
        retested = [{**base[0], "tests": ["t1", "t2"]}, base[1]]
        self.assertEqual(iterations.ruler_of(None, reworded, {})["hash"], first)
        self.assertEqual(iterations.ruler_of(None, base, {}, {"ms": "Renamed"})["hash"], first)
        self.assertNotEqual(iterations.ruler_of(None, rebound, {})["hash"], first)
        self.assertNotEqual(iterations.ruler_of(None, retested, {})["hash"], first)
        self.assertNotEqual(iterations.ruler_of({"kpis": [{"id": "ms", "direction": "minimize"}]}, base, {})["hash"], first)


# ---------------------------------------------------------------- the mutants


#: (name, a line of iterations.py, its replacement, the table that must catch it)
MUTANTS = [
    ("a good objective buys back a broken shall", "        if score.failing:\n",
     "        if score.failing and score.objective is None:\n", "verdict"),
    ("a tie is kept", "    return value > best if direction == \"maximize\" else value < best\n",
     "    return value >= best if direction == \"maximize\" else value <= best\n", "verdict"),
    ("the direction is ignored", "    return value > best if direction == \"maximize\" else value < best\n",
     "    return value > best\n", "verdict"),
    ("the first feasible is not kept", "        elif best is None or better(score.objective, best[1], direction):\n",
     "        elif best is not None and better(score.objective, best[1], direction):\n", "verdict"),
    ("an unscored candidate is kept", "        elif score.objective is None:\n", "        elif False:\n", "verdict"),
    ("the best so far is the candidate's own", "        row[\"best_so_far\"] = best[1] if best is not None else None\n",
     "        row[\"best_so_far\"] = score.objective\n", "verdict"),
    ("a failed candidate is merely discarded", "            row = {\"verdict\": \"failed\", \"why\":",
     "            row = {\"verdict\": \"discarded\", \"why\":", "verdict"),
    ("a child stays in its parent's generation", "            gen, cand.parent_key = parent.gen + 1, parent.key\n",
     "            gen, cand.parent_key = parent.gen, parent.key\n", "assign"),
    ("every variant is 1", "        per_gen[gen] = per_gen.get(gen, 0) + 1\n", "        per_gen[gen] = 1\n", "assign"),
    ("a sibling is the next generation", "            gen, cand.parent_key = sibling.gen, sibling.parent_key\n",
     "            gen, cand.parent_key = sibling.gen + 1, sibling.parent_key\n", "assign"),
    ("a main commit's parent is whatever came before", "            before = previous_main if cand.source == \"main\" else previous\n",
     "            before = previous\n", "assign"),
    ("file order instead of time order",
     "    ordered = sorted(candidates, key=lambda c: (c.t, SOURCE_RANK.get(c.source, 2), c.order, c.key))\n",
     "    ordered = list(candidates)\n", "assign"),
]


def mutant(old: str, new: str) -> types.ModuleType:
    source = Path(iterations.__file__).read_text(encoding="utf-8")
    assert source.count(old) == 1, f"the mutation's line is not in iterations.py exactly once: {old!r}"
    module = types.ModuleType("vibetracks.core._iterations_mutant")
    module.__package__ = "vibetracks.core"
    sys.modules[module.__name__] = module
    try:
        exec(compile(source.replace(old, new), iterations.__file__, "exec"), module.__dict__)  # noqa: S102
    finally:
        sys.modules.pop(module.__name__, None)
    return module


class MutationTest(unittest.TestCase):
    def test_every_mutant_is_caught(self) -> None:
        self.assertGreaterEqual(sum(1 for m in MUTANTS if m[3] == "verdict"), 6)
        for name, old, new, table in MUTANTS:
            with self.subTest(name):
                cases = verdict_cases if table == "verdict" else assign_cases
                wrong = [case for case, want, got in cases(mutant(old, new)) if want != got]
                self.assertTrue(wrong, f"the mutant '{name}' survived every case")

    def test_the_original_survives_its_own_ruler(self) -> None:
        same = mutant("VERDICTS = (", "VERDICTS = (")
        self.assertEqual([c for c, w, g in verdict_cases(same) + assign_cases(same) if w != g], [])


# ---------------------------------------------------------------- what a producer and a record say


class InputsTest(unittest.TestCase):
    def test_a_producers_latest_line_wins_and_its_first_time_stands(self) -> None:
        lines = [{"id": "cfg-a", "t": "2026-10-07T15:00:00Z", "kpis": {"ms": 230}},
                 {"id": "cfg-b", "t": "2026-10-07T15:10:00Z"},
                 {"id": "cfg-a", "t": "2026-10-07T16:00:00Z", "kpis": {"ms": 210}},
                 {"id": "bad id", "t": "2026-10-07T16:00:00Z"}, {"id": "cfg-c"}, {"id": "cfg-d", "t": "yesterday"}]
        got = {line["id"]: (line["_first_t"], line.get("kpis")) for line in iterations.latest_lines(lines)}
        self.assertEqual(got, {"cfg-a": ("2026-10-07T15:00:00Z", {"ms": 210}), "cfg-b": ("2026-10-07T15:10:00Z", None)})

    def test_declared_candidates_fold_latest_wins_and_a_withdraw(self) -> None:
        def rec(n, minute, kind, **fields):
            return {"schema": "vt-record/1", "id": f"rec-it-{n:04d}", "ts": f"2026-10-09T12:{minute:02d}:00Z", "host": HOST,
                    "type": "iteration", "track": "t", "by": {"person": "o@example.com"}, "kind": kind,
                    "target": {"kind": "iteration", "id": "it-0000aaaa"}, **fields}

        folded = iterations.fold_records([rec(1, 0, "added", commits=["abcdef1"], title="a"),
                                          rec(3, 9, "edited", title="late"), rec(2, 5, "edited", title="early"),
                                          rec(4, 9, "added", title="a second add is ignored")])
        entry = folded[("t", "it-0000aaaa")]
        self.assertEqual((entry.fields["title"], entry.fields["commits"], entry.first["id"]),
                         ("late", ["abcdef1"], "rec-it-0001"))
        self.assertEqual(iterations.fold_records([rec(1, 0, "edited", title="x")]), {}, "an edit of nothing is nothing")

    def test_commit_names(self) -> None:
        self.assertTrue(iterations.same_commit("a11ce0000004", "a11ce00"))
        self.assertTrue(iterations.same_commit("A11CE00", "a11ce0000004ffff"))
        self.assertFalse(iterations.same_commit("a11ce00", "a11ce01"))
        self.assertFalse(iterations.same_commit("a11ce", "a11ce0000004"), "fewer than 7 digits names nothing")


# ---------------------------------------------------------------- vt state over the fixture

#: fixtures/iterations/make_iterations.py's iteration table: (id, key, parent, verdict, shall %, chart_ms, best so far)
TABLE = [
    ("G1-1", f"main:{C[1]}", None, "failed", 14.3, 410, None),
    ("G2-1", f"main:{C[2]}", "G1-1", "failed", 42.9, 380, None),
    ("G3-1", f"main:{C[3]}", "G2-1", "kept", 71.4, 240, 240),
    ("G4-1", f"main:{C[4]}", "G3-1", "kept", 71.4, 230, 230),
    ("G5-1", "producers/rig#cfg-a", "G4-1", "kept", 57.1, 210, 210),
    ("G5-2", "producers/rig#cfg-b", "G4-1", "discarded", 57.1, 225, 210),
    ("G5-3", "producers/rig#cfg-c", "G4-1", "failed", 42.9, 190, 210),
    ("G6-1", f"main:{C[5]}", "G4-1", "failed", 42.9, 260, 210),
    ("G6-2", "it-0000c0de", "G5-1", "kept", 57.1, 205, 205),
]


def table(doc: dict) -> list[tuple]:
    return [(i["id"], i["key"], i["parent"], i["verdict"], i["score"]["shall_pct"], i["score"]["objective"],
             i["best_so_far"]) for i in doc["iterations"]["items"]]


def space_copy(test: unittest.TestCase) -> Path:
    folder = Path(tempfile.mkdtemp(prefix="vt-iterations-")).resolve()
    test.addCleanup(shutil.rmtree, folder, True)
    shutil.copytree(FIX / "spaces" / "demo", folder / "demo")
    return folder / "demo"


def append(path: Path, *lines: dict) -> None:
    with path.open("a", encoding="utf-8") as handle:
        for line in lines:
            handle.write(json.dumps(line) + "\n")


class FixtureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.result = state.compute(context())
        cls.doc = cls.result["tracks"]["t-chart"]
        cls.block = cls.doc["iterations"]

    def test_every_iteration_its_verdict_and_the_best_so_far(self) -> None:
        self.assertEqual(table(self.doc), TABLE)
        holders = [None, None, "G3-1", "G4-1", "G5-1", "G5-1", "G5-1", "G5-1", "G6-2"]
        held = {"G3-1": 71.4, "G4-1": 71.4, "G5-1": 57.1, "G6-2": 57.1}
        self.assertEqual(self.block["best_so_far"], [{"id": row[0], "t": item["t"], "value": row[6], "holder": holder,
                                                      "shall_pct": held.get(holder)}
                                                     for row, item, holder in zip(TABLE, self.block["items"], holders)])

    def test_each_candidate_says_where_it_came_from(self) -> None:
        items = {i["id"]: i for i in self.block["items"]}
        self.assertEqual((items["G1-1"]["source"], items["G1-1"]["commits"], items["G1-1"]["branch"]),
                         ("main", [C[1]], "main"))
        self.assertEqual((items["G5-1"]["source"], items["G5-1"]["title"], items["G5-1"]["t"], items["G5-1"]["commits"]),
                         ("producers/rig", "Canvas renderer", "2026-10-07T15:00:00Z", []),
                         "measured twice: the latest line's numbers at its first line's place")
        declared = items["G6-2"]
        self.assertEqual((declared["source"], declared["branch"], declared["title"], declared["by"]["agent"]),
                         ("record", "lane/lazy-axis", "Lazy axis labels", "claude-code"))
        self.assertNotIn("it-0000dead", [i["key"] for i in self.block["items"]], "the withdrawn one is off the list")

    def test_the_score_names_its_kpis_and_the_shalls_that_failed(self) -> None:
        items = {i["id"]: i for i in self.block["items"]}
        self.assertEqual(items["G1-1"]["score"], {"shall_pct": 14.3, "shall_passing": 1, "shall_total": 7, "objective": 410,
                                                  "kpis": {"chart_ms": 410, "bundle_kb": 900, "fps": 40},
                                                  "failing": ["BB-010.1", "BB-010.2", "BB-010.3", "BB-030.1"]})
        self.assertEqual(items["G6-2"]["score"]["kpis"], {"chart_ms": 205, "bundle_kb": None, "fps": None},
                         "only a point stamped with the candidate's commit is its measurement")
        self.assertEqual(items["G5-3"]["why"], "breaks 1 shall: BB-010.5")

    def test_the_ruler(self) -> None:
        ruler = self.block["ruler"]
        self.assertEqual(ruler["objective"], {"kind": "kpi", "title": "Chart draw time", "unit": None,
                                              "direction": "minimize",
                                              "terms": [{"id": "chart_ms", "weight": 1, "direction": "minimize"}]})
        self.assertEqual(ruler["shall"], ["BB-010.1", "BB-010.2", "BB-010.3", "BB-010.5", "BB-020.2", "BB-030.1", "BB-030.2"])
        self.assertEqual(ruler["should"], ["BB-010.4", "BB-020.1"])
        self.assertEqual(ruler["frozen_at"], "2026-10-07T10:00:00Z", "BB-040.2's withdraw; a reworded item is not a change")
        self.assertRegex(ruler["hash"], r"^[0-9a-f]{12}$")

    def test_a_track_with_nothing_to_score_has_no_iterations(self) -> None:
        self.assertNotIn("iterations", self.result["tracks"]["t-plain"])


class DeterminismTest(unittest.TestCase):
    """Backfill from the history vt state already reads: the same files give the same ids, in any line order; an older
    commit backfilled later takes its place by commit order, the names after it move up, and the lineage, held by
    stable keys, never breaks."""

    def test_twice_and_in_any_line_order_the_same_bytes(self) -> None:
        first = state.bundle_files(state.compute(context()))["tracks/t-chart.json"]
        self.assertEqual(state.bundle_files(state.compute(context()))["tracks/t-chart.json"], first)
        space = space_copy(self)
        runs = space / "producers" / "spec-t-chart" / "runs_table.jsonl"
        runs.write_text("".join(reversed(runs.read_text(encoding="utf-8").splitlines(keepends=True))), encoding="utf-8")
        rig = space / "producers" / "rig" / "iterations.jsonl"
        lines = rig.read_text(encoding="utf-8").splitlines(keepends=True)
        rig.write_text("".join([lines[1], lines[0], lines[2], lines[3]]), encoding="utf-8")
        self.assertEqual(json.loads(state.bundle_files(state.compute(context(space)))["tracks/t-chart.json"])["iterations"],
                         json.loads(first)["iterations"])

    def test_a_producer_folder_on_two_machines_is_read_once(self) -> None:
        space = space_copy(self)
        peer = space / "hosts" / "0f1e2d3c-4b5a-4968-8776-5a4b3c2d1e0f" / "producers" / "rig"
        peer.mkdir(parents=True)
        shutil.copy(space / "producers" / "rig" / "iterations.jsonl", peer / "iterations.jsonl")
        self.assertEqual(table(state.compute(context(space))["tracks"]["t-chart"]), TABLE)

    def test_an_older_commit_backfilled_takes_its_place(self) -> None:
        space = space_copy(self)
        spec = space / "producers" / "spec-t-chart"
        rows = [{"schema": "vt-spec-check/1", "item_id": f"unit:{name}", "title": name.rsplit("::", 1)[-1], "suite": "unit",
                 "features": marks, "status": result, "success": result == "pass", "ran": True}
                for name, marks, result in (("tests/test_chart.py::Chart::test_one_dot_per_iteration", ["BB-010"], "pass"),
                                            ("tests/test_chart.py::Chart::test_axis_names_the_score", ["BB-010"], "pass"),
                                            ("tests/test_demo.py::Demo::test_records_the_flow", ["BB-030.1"], "pass"))]
        (spec / "items" / "r99.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        # a backfilled run carries its commit's time, between r2 and r3, and its own in run_t (PEP 0012 §6.1)
        append(spec / "runs_table.jsonl", {"schema": "vt-run/1", "run_id": "r99", "t": "2026-10-05T21:00:00Z",
                                           "facets": {"suite": "unit", "channel": "release", "branch": "main",
                                                      "sha": "a11ce0000099", "dirty": False,
                                                      "run_t": "2026-10-09T17:00:00Z"},
                                           "metrics": {"passed": 3, "failed": 0, "skipped": 0},
                                           "items": {"path": "items/r99.jsonl", "n": 3}})
        doc = state.compute(context(space))["tracks"]["t-chart"]
        self.assertEqual([(i["id"], i["key"], i["parent"], i["verdict"]) for i in doc["iterations"]["items"]], [
            ("G1-1", f"main:{C[1]}", None, "failed"), ("G2-1", f"main:{C[2]}", "G1-1", "failed"),
            ("G3-1", "main:a11ce0000099", "G2-1", "discarded"),
            ("G4-1", f"main:{C[3]}", "G3-1", "kept"), ("G5-1", f"main:{C[4]}", "G4-1", "kept"),
            ("G6-1", "producers/rig#cfg-a", "G5-1", "kept"), ("G6-2", "producers/rig#cfg-b", "G5-1", "discarded"),
            ("G6-3", "producers/rig#cfg-c", "G5-1", "failed"), ("G7-1", f"main:{C[5]}", "G5-1", "failed"),
            ("G7-2", "it-0000c0de", "G6-1", "kept")])
        self.assertEqual(doc["iterations"]["items"][2]["why"], "not scored: its objective was not measured",
                         "no chart_ms point names a11ce0000099")

    def test_a_declared_candidate_naming_a_main_commit_is_that_commits_iteration(self) -> None:
        space = space_copy(self)
        append(space / "records" / HOST / "2026-10-08.jsonl", {
            "schema": "vt-record/1", "id": "rec-it-0099", "ts": "2026-10-08T15:00:00Z", "host": HOST, "type": "iteration",
            "track": "t-chart", "by": {"person": "owner@example.com", "via": "cli"}, "kind": "added",
            "target": {"kind": "iteration", "id": "it-0000abcd"}, "commits": [C[4]], "title": "The canvas build"})
        items = state.compute(context(space))["tracks"]["t-chart"]["iterations"]["items"]
        self.assertEqual([(i["id"], i["key"]) for i in items][3:5], [("G4-1", "it-0000abcd"), ("G5-1", "producers/rig#cfg-a")])
        self.assertEqual((items[3]["title"], items[3]["t"], items[3]["verdict"], items[4]["parent"]),
                         ("The canvas build", "2026-10-07T09:00:00Z", "kept", "G4-1"),
                         "it stands where its commit was evaluated, and cfg-a's parent main:… now names it")
        self.assertNotIn(f"main:{C[4]}", [i["key"] for i in items])

    def test_without_an_objective_the_shall_percent_decides(self) -> None:
        space = space_copy(self)
        note = space / "tracks" / "t-chart.md"
        text = note.read_text(encoding="utf-8")
        front = yaml.safe_load(text.split("---")[1])
        front.pop("vibe-objective")
        note.write_text("---\n" + yaml.safe_dump(front, sort_keys=False) + "---" + text.split("---", 2)[2], encoding="utf-8")
        block = state.compute(context(space))["tracks"]["t-chart"]["iterations"]
        self.assertEqual(block["ruler"]["objective"]["kind"], "shall_pct")
        self.assertEqual([(i["id"], i["verdict"], i["best_so_far"]) for i in block["items"]], [
            ("G1-1", "failed", None), ("G2-1", "failed", None), ("G3-1", "kept", 71.4), ("G4-1", "discarded", 71.4),
            ("G5-1", "discarded", 71.4), ("G5-2", "discarded", 71.4), ("G5-3", "failed", 71.4), ("G6-1", "failed", 71.4),
            ("G6-2", "discarded", 71.4)])


# ---------------------------------------------------------------- the contracts


LINE = {"schema": "vt-iteration/1", "id": "cfg-a", "t": "2026-10-07T15:00:00Z", "parent": "main:a11ce0000004",
        "kpis": {"chart_ms": 210, "fps": None}, "tests": {"tests/a.py::A::t": "pass"}, "commits": ["a11ce00"],
        "title": "Canvas renderer", "links": [{"name": "log", "url": "https://rig.example.com/1"}]}
RECORD = {"schema": "vt-record/1", "id": "rec-000001", "ts": "2026-10-09T10:00:00Z", "host": HOST, "type": "iteration",
          "track": "arm", "by": {"person": "owner@example.com", "via": "cli"}, "kind": "added",
          "target": {"kind": "iteration", "id": "it-0000abcd"}, "commits": ["abcdef1"], "parent": "main:abcdef123456",
          "title": "Variant B", "branch": "lane/b"}


class SchemaTest(unittest.TestCase):
    def check(self, name: str, doc: dict, valid: bool) -> None:
        self.assertEqual(schema.validator(name).errors(doc) == [], valid, schema.validator(name).errors(doc))
        if Oracle is not None:
            strict = json.loads((REPO / "schemas" / f"{name}.schema.json").read_text(encoding="utf-8"))
            self.assertEqual(not list(Oracle(strict).iter_errors(doc)), valid)

    def test_a_producer_line(self) -> None:
        self.check("vt-iteration-1", LINE, True)
        self.check("vt-iteration-1", {"schema": "vt-iteration/1", "id": "x", "t": "2026-10-07T15:00:00Z"}, True)
        for broken in ({"verdict": "kept"}, {"gen": 4}, {"kpis": {"ms": "fast"}}, {"tests": {"t": "skip"}},
                       {"commits": ["not-a-sha"]}, {"id": "has space"}, {"t": "yesterday"}, {"schema": "vt-iteration/2"}):
            with self.subTest(broken=broken):
                self.check("vt-iteration-1", {**LINE, **broken}, False)

    def test_an_iteration_record(self) -> None:
        self.check("vt-record-1", RECORD, True)
        self.check("vt-record-1", {**RECORD, "kind": "edited", "withdrawn": True}, True)
        self.check("vt-record-1", {**RECORD, "sibling_of": "it-0000aaaa"}, True)
        for broken in ({"target": {"kind": "iteration", "id": "G4-1"}}, {"target": {"kind": "spec", "id": "it-0000abcd"}},
                       {"kind": "filed"}, {"commits": ["zzz"]}, {"commits": []}, {"parent": ""}, {"title": "x" * 201}):
            with self.subTest(broken=broken):
                self.check("vt-record-1", {**RECORD, **broken}, False)

    def test_vt_check_validates_a_producers_iterations(self) -> None:
        space = space_copy(self)
        append(space / "producers" / "rig" / "iterations.jsonl", {"schema": "vt-iteration/1", "id": "cfg-z",
                                                                  "t": "2026-10-08T00:00:00Z", "verdict": "kept"})
        done = subprocess.run([sys.executable, "-m", "vibetracks", "check", "--strict", str(space)], capture_output=True,
                              text=True, cwd=REPO, timeout=120)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("iterations.jsonl", done.stdout)
        self.assertIn("verdict", done.stdout)


# ---------------------------------------------------------------- vt iteration, end to end


class CliTest(TwoMachines):
    def test_add_a_child_a_variant_edit_withdraw_and_list(self) -> None:
        first = self.ws.json("iteration", "arm", "add", "--commits", "abcdef1", "--title", "Baseline", agent="s-1")
        self.assertEqual((first["type"], first["kind"], first["commits"], first["by"]["sid"]),
                         ("iteration", "added", ["abcdef1"], "fake:s-1"))
        key = first["target"]["id"]
        self.assertRegex(key, r"^it-[0-9a-f]{8}$")
        self.drain(self.ws)
        child = self.ws.json("iteration", "arm", "add", "--commits", "abcdef2,abcdef3", "--parent", "G1-1",
                             "--branch", "lane/b")
        self.assertEqual((child["parent"], child["commits"]), (key, ["abcdef2", "abcdef3"]), "G1-1 resolved to its key")
        self.drain(self.ws)
        variant = self.ws.json("iteration", "arm", "add", "--commits", "abcdef4", "--variant")
        self.assertEqual(variant["sibling_of"], child["target"]["id"], "--variant: a sibling of the newest")
        edited = self.ws.json("iteration", "arm", "edit", key, "--title", "Baseline, measured")
        self.assertEqual((edited["kind"], edited["title"]), ("edited", "Baseline, measured"))
        gone = self.ws.json("iteration", "arm", "add", "--commits", "abcdef5")
        self.ws.json("iteration", "arm", "withdraw", gone["target"]["id"])
        for bad in (("iteration", "arm", "add"),                                       # no commits
                    ("iteration", "arm", "add", "--commits", "xyz"),
                    ("iteration", "arm", "add", "--commits", "abcdef6", "--parent", "G9-9"),
                    ("iteration", "arm", "edit", "it-00000000", "--title", "x"),
                    ("iteration", "arm", "edit", key),
                    ("iteration", "nope", "add", "--commits", "abcdef6")):
            with self.subTest(bad=bad):
                done = self.ws.vt(*bad)
                self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.drain(self.ws)
        check = self.ws.vt("check", "--strict", str(self.work))
        self.assertEqual(check.returncode, 0, check.stdout)
        listed = json.loads(self.ws.ok("iteration", "arm", "list", "--json"))["iterations"]
        self.assertEqual([(i["id"], i["key"], i["parent"], i["title"] if "title" in i else None)
                          for i in listed["items"]],
                         [("G1-1", key, None, "Baseline, measured"), ("G2-1", child["target"]["id"], "G1-1", None),
                          ("G2-2", variant["target"]["id"], "G1-1", None)])
        self.assertEqual({(i["verdict"], i["why"]) for i in listed["items"]},
                         {("discarded", "not scored: its objective was not measured")},
                         "no shall and no objective: the shall % is null, so nothing is scored, never 0")
        self.assertIn("G2-2", self.ws.ok("iteration", "arm", "list"))
        # the ruler's objective is a note key a person or an agent sets (vt set; the writer host applies it at once)
        self.ws.ok("set", "arm", "objective", "{kpis: [{id: cycle_s, weight: 2, direction: minimize}]}", agent="s-1")
        self.assertEqual(self.front()["vibe-objective"], {"kpis": [{"id": "cycle_s", "weight": 2, "direction": "minimize"}]})
        ruler = json.loads(self.ws.ok("iteration", "arm", "list", "--json"))["iterations"]["ruler"]
        self.assertEqual((ruler["objective"]["kind"], ruler["objective"]["terms"], ruler["frozen_at"] is not None),
                         ("kpi", [{"id": "cycle_s", "weight": 2, "direction": "minimize"}], True))
        self.assertEqual(self.ws.vt("set", "arm", "objective", "{kpis: []}").returncode, 1, "an empty objective is refused")


if __name__ == "__main__":
    unittest.main()
