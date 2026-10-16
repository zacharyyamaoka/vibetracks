"""Views of the feature tree without double counting (docs/peps/0007, "Views and debug runs").

Zach, Oct 16: "we allow them to appear multiple times. Sometimes certain features apply to different things ... One
issue: if you allow multiple entries, you can get double counting." A feature sits under every one of its areas and a
test under every feature it proves; every count is over distinct tests. Measured on the synthetic checkout of
tests/test_spec_tree.py with one more feature (DM-6, in two areas) and a test that proves two sibling features in one
area (this repo is public: no real figures).
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from vibetracks.spec.tree import build_tree, gaps, walk

from test_spec_tree import SpecRepo, git, node

CHECKS = '''import unittest

from vibetracks.spec.marks import proves


class Views(unittest.TestCase):
    @proves("DM-2", purpose="A rename keeps the old title when the write fails")
    @proves("DM-5", purpose="The drawer keeps the renamed title")
    def test_two_siblings_in_one_area(self):
        self.assertTrue(True)

    @proves("DM-2", purpose="A rename that fails says why")
    def test_dm2_fails(self):
        self.assertEqual(1, 2)

    @proves("DM-6", purpose="Shared rows read the same in both areas")
    def test_dm6_a(self):
        self.assertTrue(True)

    @proves("DM-6", purpose="Shared rows fold the same in both areas")
    @proves("DM-3", purpose="A board write keeps shared rows")
    def test_dm6_and_dm3(self):
        self.assertTrue(True)

    def test_unlinked(self):
        self.assertTrue(True)
'''

SHARED = """---
vibe-track: feature
vibe-id: DM-6
vibe-status: ready
vibe-description: 'Rows that both the home and the data layer show.'
vibe-areas:
- home
- data
---

# Shared rows

Rows that both the home and the data layer show. The intent paragraph of DM-6.
"""


class ViewsRepo(SpecRepo):
    def __init__(self) -> None:
        super().__init__()
        self.checks.write_text(CHECKS, encoding="utf-8")
        (self.root / "features" / "DM-6 - Shared rows.md").write_text(SHARED, encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "views fixture")


def distinct_under(tree_node: dict) -> set[str]:
    return {n["id"] for n in walk(tree_node) if n["kind"] == "check"}


class DistinctCountTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.repo = ViewsRepo()
        cls.done = cls.repo.run(("unit",))
        cls.tree = build_tree(cls.repo.config())
        row = cls.done["rows"][0]
        cls.items = [json.loads(line) for line in (Path(cls.done["out"]) / row["items"]["path"]).read_text().splitlines()]

    @classmethod
    def tearDownClass(cls) -> None:
        cls.repo.close()

    def test_a_test_under_two_features_in_one_area_counts_once_there_and_once_in_the_total(self) -> None:
        home = node(self.tree, "area:home")
        placements = [c for c in walk(home) if c["kind"] == "check" and c["title"] == "test_two_siblings_in_one_area"]
        self.assertEqual(len(placements), 2, "shown under DM-2 and under DM-5")
        self.assertEqual({p["feature"] for p in placements}, {"DM-2", "DM-5"})
        self.assertEqual([a["label"] for a in placements[0]["also"]], [({"DM-2", "DM-5"} - {placements[0]["feature"]}).pop()])
        self.assertEqual(home["total"], len(distinct_under(home)), "the area counts distinct tests")
        self.assertEqual(self.tree["root"]["total"], len(self.items), "the track counts each test of the run once")
        self.assertEqual(self.tree["counts"]["checks"], len(self.items))

    def test_a_feature_in_two_areas_is_placed_in_both_and_counted_once(self) -> None:
        homes = [a["id"] for a in self.tree["root"]["children"] if a["kind"] == "area"
                 and any(c["id"] == "feature:DM-6" for c in a["children"])]
        self.assertEqual(homes, ["area:home", "area:data"])
        under_home = next(c for c in node(self.tree, "area:home")["children"] if c["id"] == "feature:DM-6")
        under_data = next(c for c in node(self.tree, "area:data")["children"] if c["id"] == "feature:DM-6")
        self.assertEqual([a["id"] for a in under_home["also"]], ["area:data"])
        self.assertEqual([a["id"] for a in under_data["also"]], ["area:home"])
        self.assertEqual((under_home["passed"], under_home["total"]), (2, 2))
        self.assertEqual((under_data["passed"], under_data["total"]), (2, 2))
        data = node(self.tree, "area:data")
        self.assertEqual(data["total"], 2, "test_dm6_and_dm3 is under DM-3 and DM-6 in data: once")
        self.assertEqual(self.tree["counts"]["features"], 6, "DM-6 is one feature, shown twice")
        found = gaps(self.tree)
        self.assertEqual(found["counts"]["features"], 6)

    def test_no_node_counts_more_than_the_distinct_tests_under_it(self) -> None:
        for each in walk(self.tree["root"]):
            if each["kind"] != "check":
                self.assertEqual(each["total"], len(distinct_under(each)), each["id"])
                self.assertLessEqual(each["total"], len(self.items))

    def test_the_kpi_slices_count_a_test_once_per_area(self) -> None:
        from vibetracks.kpi.loader import kpi_set

        ks = kpi_set([self.done["out"]])
        areas = {p["slice"]["area"]: (p["value"], p["n"]) for p in ks.series if p.get("slice", {}).get("area")}
        self.assertEqual(areas["data"], (1.0, 2), "test_dm6_and_dm3 counts once in data, though it proves two of its features")
        # home: test_two_siblings (DM-2, DM-5), test_dm2_fails, test_dm6_a, test_dm6_and_dm3 (DM-6 is in home too)
        self.assertEqual(areas["home"], (3 / 4, 4))
        whole = [p for p in ks.series if p["kpi"] == "checks_passing" and "slice" not in p][-1]
        self.assertEqual(whole["n"], 5, "the L0 counts each test once")


if __name__ == "__main__":
    unittest.main()
