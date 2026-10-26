"""Test history in ``vt state`` (docs/peps/0012 §3, §6.6; lane V): the spec block's ``history`` ref and a parent
track's commit ledger, on the golden fixture and on hand-built grids.

    python3 -m pytest -q tests/test_history_views_state.py          (from the repo root)

The golden case: ``t-history`` declares vibe-spec and its spec folder holds the frozen view grid
(tests/fixtures/history/history_grid.json, 12 first-parent commits, the suite broken from the 9th, the 8th never run);
its parent ``t-history-parent`` carries the ledger. The numbers below are read off that grid by hand, not from the code.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from vibetracks.core import schema, state

from .test_state import FIXTURES, Scratch, context

REPO = Path(__file__).resolve().parents[1]
FROZEN = json.loads((REPO / "tests" / "fixtures" / "history" / "history_grid.json").read_text(encoding="utf-8"))
SHA = [f"{i:02d}aaaaaaaaaa" for i in range(1, 13)]
SUITE_STATE = {1: "green", 2: "green", 3: "undecided", 4: "green", 5: "flaky_only", 6: "green", 7: "green",
               9: "broken", 10: "broken", 11: "broken", 12: "broken"}          # the 8th never ran: no cell


def grid(*commits: tuple[str, str | None, dict[str, str]], branch: str = "main") -> dict:
    """A vt-spec-history-grid/1 with only what the ledger reads: (sha, t, {suite: state})."""

    return {"schema": "vt-spec-history-grid/1", "branch": branch, "window": 30, "tests": [], "lane_runs": [],
            "commits": [{"sha": sha, "title": f"commit {sha}", "t": t, "author": "agent", "state": "green",
                         "suites": {s: {"state": v, "run_ids": [f"r-{sha}"]} for s, v in suites.items()}}
                        for sha, t, suites in commits]}


class GoldenHistoryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.result = state.compute(context())

    def test_the_spec_block_names_the_grid_like_the_tree(self) -> None:
        spec = self.result["tracks"]["t-history"]["spec"]
        self.assertEqual(spec["history"], "f/work/self/producers/spec-t-history/history_grid.json")
        served = FIXTURES / "spaces" / "work" / "producers" / "spec-t-history" / "history_grid.json"
        self.assertEqual(json.loads(served.read_text(encoding="utf-8")), FROZEN, "the view fixture, byte for byte")
        self.assertIsNone(spec["pass"], "no run in the folder: not measured, never 0")
        self.assertNotIn("ledger", self.result["tracks"]["t-history"], "a leaf track has no ledger")

    def test_the_parent_carries_the_ledger_of_its_childs_grid(self) -> None:
        ledger = self.result["tracks"]["t-history-parent"]["ledger"]
        self.assertEqual(len(ledger), 1)
        block = ledger[0]
        self.assertEqual((block["repo"], block["branch"]), ("local/fixture-history", "main"))
        self.assertEqual([c["sha"] for c in block["commits"]], SHA, "oldest first, every commit of the grid")
        self.assertEqual(set(block["commits"][0]), {"sha", "title", "t", "author"})
        self.assertEqual(block["commits"][8]["title"], "kinematic_pick: joint-limit margin from the catalog")
        self.assertEqual(block["columns"], [{"track": "t-history", "suite": "tests", "title": "Tests"}])
        self.assertEqual(block["cells"], {SHA[i - 1]: {"t-history/tests": s} for i, s in SUITE_STATE.items()})
        self.assertEqual(block["first_bad"], {"t-history/tests": SHA[8]}, "the 9th commit: broken from there on")
        self.assertEqual((block["broke_at"], block["fixed_at"]), ({}, {}), "still broken at the newest commit")
        self.assertEqual(block["first_bad_bounded"], {"t-history/tests": True}, "the 7th was green before it")
        self.assertEqual(block["broke_at_bounded"], {})
        self.assertNotIn(SHA[7], block["cells"], "the 8th never ran: no cell, an empty one on the page")

    def test_the_spec_producer_kpis_are_the_tracks_tests_group(self) -> None:
        doc = self.result["tracks"]["t-history"]
        rows = [(k["id"], k["latest"]["value"], k["latest"]["n"], k["group"], k["folder"]) for k in doc["kpis"]]
        folder = "producers/spec-t-history"
        self.assertEqual(rows, [("main_green", 0.5, 10, "Tests", folder), ("red_broken", 0.4, 10, "Tests", folder),
                                ("red_flaky_only", 0.1, 10, "Tests", folder), ("time_to_signal_min", 19.0, 8, "Tests", folder),
                                ("flaky_tests", 1, 3, "Tests", folder)])
        self.assertEqual(doc["kpis"][0]["target"], 1.0, "the 100% target line travels with main_green")
        self.assertIsNone(doc["summary"]["headline"], "never the headline unless vibe-headline names it")
        # the page reads the catalog and series to draw it; the spec runs stay the Spec tab's, not the Results tab's
        self.assertEqual(doc["refs"]["kpi"], [{"folder": folder, "catalog": f"f/work/self/{folder}/kpi_catalog.json",
                                               "series": f"f/work/self/{folder}/kpi_series.jsonl", "local_only": False}])
        self.assertFalse(any(k.get("group") for k in self.result["tracks"]["t-claim"]["kpis"]))

    def test_no_other_track_gains_a_ledger_or_a_history(self) -> None:
        for tid, doc in self.result["tracks"].items():
            with self.subTest(tid):
                if tid != "t-history-parent":
                    self.assertNotIn("ledger", doc)
                if tid != "t-history":
                    self.assertNotIn("history", doc["spec"] or {})

    def test_the_documents_validate(self) -> None:
        for tid in ("t-history", "t-history-parent"):
            with self.subTest(tid):
                self.assertEqual(schema.validator("vt-state-track-1").errors(self.result["tracks"][tid]), [])
                self.assertEqual(schema.validator("vt-state-track-1", "strict").errors(self.result["tracks"][tid]), [])


class LedgerRuleTest(unittest.TestCase):
    """state.ledger, the pure part: union by sha, first_bad's run rule, columns per child suite."""

    def test_undecided_and_no_run_do_not_end_a_broken_run_green_does(self) -> None:
        g = grid(("a", "2026-10-01T00:00:00Z", {"u": "broken"}), ("b", "2026-10-02T00:00:00Z", {"u": "green"}),
                 ("c", "2026-10-03T00:00:00Z", {"u": "broken"}), ("d", "2026-10-04T00:00:00Z", {"u": "undecided"}),
                 ("e", "2026-10-05T00:00:00Z", {}), ("f", "2026-10-06T00:00:00Z", {"u": "broken"}))
        block = state.ledger("local/r", [("k", {"u": "Unit"}, None, g)])
        self.assertEqual(block["first_bad"], {"k/u": "c"}, "the newest run started at c; a's run ended at b")

    def test_a_flake_ends_a_run_and_a_column_never_broken_has_no_entry(self) -> None:
        g = grid(("a", "2026-10-01T00:00:00Z", {"u": "broken", "v": "green"}),
                 ("b", "2026-10-02T00:00:00Z", {"u": "flaky_only", "v": "flaky_only"}),
                 ("c", "2026-10-03T00:00:00Z", {"u": "broken", "v": "green"}))
        block = state.ledger("local/r", [("k", {"u": "Unit", "v": "Views"}, None, g)])
        self.assertEqual(block["first_bad"], {"k/u": "c"})

    def test_first_bad_is_current_breakage_only(self) -> None:
        # round 2: a column whose newest decided commit is green or flaky_only has no first_bad, however it got there
        for last in ("green", "flaky_only"):
            with self.subTest(last):
                g = grid(("a", "2026-10-01T00:00:00Z", {"u": "green"}), ("b", "2026-10-02T00:00:00Z", {"u": "broken"}),
                         ("c", "2026-10-03T00:00:00Z", {"u": last}), ("d", "2026-10-04T00:00:00Z", {"u": "undecided"}))
                self.assertEqual(state.ledger("local/r", [("k", {"u": "U"}, None, g)])["first_bad"], {})
        # broken at the newest decided commit, with an undecided and an unrun commit after it: still broken now
        g = grid(("a", "2026-10-01T00:00:00Z", {"u": "broken"}), ("b", "2026-10-02T00:00:00Z", {"u": "undecided"}),
                 ("c", "2026-10-03T00:00:00Z", {}))
        block = state.ledger("local/r", [("k", {"u": "U"}, None, g)])
        self.assertEqual((block["first_bad"], block["broke_at"], block["fixed_at"]), ({"k/u": "a"}, {}, {}))

    def test_first_bad_is_bounded_only_by_a_decided_green_or_flaky_commit_before_it(self) -> None:
        # round 3, bam_ruckig's replay: red at the window's oldest decided commit, only undecided and unrun before it
        g = grid(("a", "2026-10-01T00:00:00Z", {"u": "undecided"}), ("b", "2026-10-02T00:00:00Z", {}),
                 ("c", "2026-10-03T00:00:00Z", {"u": "broken"}), ("d", "2026-10-04T00:00:00Z", {"u": "broken"}))
        block = state.ledger("local/r", [("k", {"u": "U"}, None, g)])
        self.assertEqual((block["first_bad"], block["first_bad_bounded"]), ({"k/u": "c"}, {"k/u": False}))
        for before in ("green", "flaky_only"):
            with self.subTest(before):
                g = grid(("a", "2026-10-01T00:00:00Z", {"u": before}), ("b", "2026-10-02T00:00:00Z", {"u": "undecided"}),
                         ("c", "2026-10-03T00:00:00Z", {"u": "broken"}))
                block = state.ledger("local/r", [("k", {"u": "U"}, None, g)])
                self.assertEqual((block["first_bad"], block["first_bad_bounded"]), ({"k/u": "c"}, {"k/u": True}))
        # one column bounded, the other not, in one ledger; a column never broken has no entry
        g = grid(("a", "2026-10-01T00:00:00Z", {"u": "green", "v": "broken", "w": "green"}),
                 ("b", "2026-10-02T00:00:00Z", {"u": "broken", "v": "broken", "w": "green"}))
        block = state.ledger("local/r", [("k", {"u": "U", "v": "V", "w": "W"}, None, g)])
        self.assertEqual(block["first_bad_bounded"], {"k/u": True, "k/v": False})

    def test_broke_at_is_bounded_by_the_same_rule(self) -> None:
        # round 4: a fixed run already red at the window's oldest decided commit has no known start either
        g = grid(("a", "2026-10-01T00:00:00Z", {}), ("b", "2026-10-02T00:00:00Z", {"u": "broken"}),
                 ("c", "2026-10-03T00:00:00Z", {"u": "green"}))
        block = state.ledger("local/r", [("k", {"u": "U"}, None, g)])
        self.assertEqual((block["broke_at"], block["broke_at_bounded"], block["fixed_at"]),
                         ({"k/u": "b"}, {"k/u": False}, {"k/u": "c"}))
        g = grid(("a", "2026-10-01T00:00:00Z", {"u": "flaky_only"}), ("b", "2026-10-02T00:00:00Z", {"u": "broken"}),
                 ("c", "2026-10-03T00:00:00Z", {"u": "green"}))
        block = state.ledger("local/r", [("k", {"u": "U"}, None, g)])
        self.assertEqual(block["broke_at_bounded"], {"k/u": True})
        self.assertEqual(block["first_bad_bounded"], {}, "nothing is broken now")

    def test_no_counted_run_is_no_cell_and_an_undecided_run_stays(self) -> None:
        # round 4, rig's real ledger: the producer writes every declared suite, "undecided" with no run_ids where none
        # ran; that is an empty cell, while an undecided commit that did run (an infra error) keeps its "?"
        g = grid(("a", "2026-10-01T00:00:00Z", {"u": "undecided"}), ("b", "2026-10-02T00:00:00Z", {"u": "broken"}))
        g["commits"][0]["suites"]["u"]["run_ids"] = []
        g["commits"].insert(1, {"sha": "i", "title": "infra", "t": "2026-10-01T12:00:00Z", "author": "a", "state": "undecided",
                                "suites": {"u": {"state": "undecided", "run_ids": ["r-i"]}}})
        block = state.ledger("local/r", [("k", {"u": "U"}, None, g)])
        self.assertEqual(block["cells"], {"i": {"k/u": "undecided"}, "b": {"k/u": "broken"}})
        self.assertEqual([c["sha"] for c in block["commits"]], ["a", "i", "b"], "the untested commit stays a row")
        self.assertEqual(block["first_bad_bounded"], {"k/u": False})

    def test_a_fixed_run_is_marked_where_it_broke_and_where_it_was_fixed(self) -> None:
        g = grid(("a", "2026-10-01T00:00:00Z", {"u": "broken"}), ("b", "2026-10-02T00:00:00Z", {"u": "green"}),
                 ("c", "2026-10-03T00:00:00Z", {"u": "broken"}), ("d", "2026-10-04T00:00:00Z", {}),
                 ("e", "2026-10-05T00:00:00Z", {"u": "broken"}), ("f", "2026-10-06T00:00:00Z", {"u": "undecided"}),
                 ("g", "2026-10-07T00:00:00Z", {"u": "green"}), ("h", "2026-10-08T00:00:00Z", {"u": "green"}))
        block = state.ledger("local/r", [("k", {"u": "U"}, None, g)])
        # the newest run is c..e (d never ran, f undecided: neither ends it); g, the first decided commit after it, fixed it
        self.assertEqual((block["first_bad"], block["broke_at"], block["fixed_at"]), ({}, {"k/u": "c"}, {"k/u": "g"}))
        flake = grid(("a", "2026-10-01T00:00:00Z", {"u": "broken"}), ("b", "2026-10-02T00:00:00Z", {"u": "flaky_only"}))
        block = state.ledger("local/r", [("k", {"u": "U"}, None, flake)])
        self.assertEqual((block["broke_at"], block["fixed_at"]), ({"k/u": "a"}, {"k/u": "b"}), "a flake is not broken")
        never = grid(("a", "2026-10-01T00:00:00Z", {"u": "green"}), ("b", "2026-10-02T00:00:00Z", {"u": "flaky_only"}))
        block = state.ledger("local/r", [("k", {"u": "U"}, None, never)])
        self.assertEqual((block["first_bad"], block["broke_at"], block["fixed_at"]), ({}, {}, {}))

    def test_two_children_union_by_sha_in_commit_time(self) -> None:
        one = grid(("b", "2026-10-02T00:00:00Z", {"u": "green"}), ("c", "2026-10-03T00:00:00Z", {"u": "broken"}))
        two = grid(("a", "2026-10-01T00:00:00Z", {"e": "green"}), ("b", "2026-10-02T00:00:00Z", {"e": "green"}))
        block = state.ledger("local/r", [("k1", {"u": "Unit"}, None, one), ("k2", {"e": "E2E"}, None, two)])
        self.assertEqual([c["sha"] for c in block["commits"]], ["a", "b", "c"])
        self.assertEqual(block["columns"], [{"track": "k1", "suite": "u", "title": "Unit"},
                                            {"track": "k2", "suite": "e", "title": "E2E"}])
        self.assertEqual(block["cells"], {"a": {"k2/e": "green"}, "b": {"k1/u": "green", "k2/e": "green"},
                                          "c": {"k1/u": "broken"}})
        self.assertEqual(block["first_bad"], {"k1/u": "c"})

    def test_a_child_with_no_grid_yet_still_has_its_columns(self) -> None:
        block = state.ledger("local/r", [("k", {"u": "Unit"}, "release", None)])
        self.assertEqual(block, {"repo": "local/r", "branch": "release", "commits": [], "cells": {}, "first_bad": {},
                                 "first_bad_bounded": {}, "broke_at": {}, "broke_at_bounded": {}, "fixed_at": {},
                                 "columns": [{"track": "k", "suite": "u", "title": "Unit"}]})


class SpacesTest(Scratch):
    """A ledger computed from the notes and the folders: one per repo, only over direct children that declare vibe-spec."""

    def note(self, tid: str, extra: str) -> None:
        (self.work / "tracks" / f"{tid}.md").write_text(f"---\nvibe-track: 1\nvibe-id: {tid}\nvibe-title: {tid}\n{extra}---\n",
                                                        encoding="utf-8")

    def test_one_block_per_repo_and_an_unreadable_grid_reads_as_none(self) -> None:
        self.note("t-history-b", "vibe-parent: t-history-parent\nvibe-priority: 2\nvibe-spec: {repo: github.com/example/other, "
                  "suites: {e2e: {runner: harness}}}\n")
        folder = self.work / "producers" / "spec-t-history-b"
        folder.mkdir(parents=True)
        (folder / "history_grid.json").write_text("{not json", encoding="utf-8")
        result = self.compute()
        ledger = result["tracks"]["t-history-parent"]["ledger"]
        self.assertEqual([b["repo"] for b in ledger], ["github.com/example/other", "local/fixture-history"])
        self.assertEqual(ledger[0]["commits"], [])
        self.assertEqual(ledger[0]["columns"], [{"track": "t-history-b", "suite": "e2e", "title": "e2e"}])
        self.assertIn("history", result["tracks"]["t-history-b"]["spec"], "the ref names the file; reading it is the view's")
        self.assertEqual(schema.validator("vt-state-track-1").errors(result["tracks"]["t-history-parent"]), [])

    def test_a_grandchild_does_not_feed_its_grandparents_ledger(self) -> None:
        self.note("t-history-deep", "vibe-parent: t-history\nvibe-spec: {repo: local/deep, suites: {u: {runner: harness}}}\n")
        result = self.compute()
        self.assertEqual([b["repo"] for b in result["tracks"]["t-history-parent"]["ledger"]], ["local/fixture-history"])
        self.assertEqual([b["repo"] for b in result["tracks"]["t-history"]["ledger"]], ["local/deep"])


if __name__ == "__main__":
    unittest.main()
