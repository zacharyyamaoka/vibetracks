"""Acceptance: a declared vibe-spec contributes its producer's KPIs (V2 visible on every tested track). FROZEN: builders
may not edit this file.

Zach, 2026-10-25, picking V2: "we can also have v2 as a KPI. 100% we likely want to be working towards like 100% green
at all times." On real data (bam_ruckig) the spec producer's main_green never reached the track, because its note's
vibe-kpi named only the bench. Contract owner's rule (Vibe Tracks dispatcher, Oct 25): a note that declares vibe-spec
gets producers/spec-<slug>'s KPIs in `kpis` as their own group, labelled "Tests", with the folder named; never the
headline unless vibe-headline names one; never twice when vibe-kpi already lists the folder; counted points only.
"""

import json
import unittest

from vibetracks.core import schema

# WHY the module, not its names: a TestCase class imported by name is collected again here and runs twice
from . import test_state as ts

HEALTH = ["main_green", "red_broken", "red_flaky_only", "time_to_signal_min", "flaky_tests"]


def catalog() -> dict:
    kpis = [{"id": "main_green", "title": "Main commits green", "unit": "share", "direction": "higher", "level": 0,
             "parent": None, "target": 1.0, "headline_role": "release", "aggregate": None,
             "description": "green / decided commits on main's first-parent window"}]
    kpis += [{"id": k, "title": k, "unit": "", "direction": "lower", "level": 1, "parent": "main_green",
              "target": None, "headline_role": "release", "aggregate": None, "description": k} for k in HEALTH[1:]]
    return {"schema": "vt-kpi-catalog/1", "unit_of_iteration": "run", "kpis": kpis, "gates": []}


def point(kpi: str, value, role: str = "release", t: str = "2026-10-09T09:00:00Z") -> dict:
    return {"schema": "vt-kpi-point/1", "kpi": kpi, "t": t, "value": value, "n": 20, "status": "measured",
            "labels": {"role": role}}


class SpecKpisAcceptance(ts.Scratch):
    def plant(self, **spec) -> str:
        folder = ts.SpecBlockTest.declare(self, **spec)
        (folder / "kpi_catalog.json").write_text(json.dumps(catalog()), encoding="utf-8")
        self.append(folder / "kpi_series.jsonl",
                    point("main_green", 0.5), point("red_broken", 0.4), point("red_flaky_only", 0.1),
                    point("time_to_signal_min", 19.0), point("flaky_tests", 1),
                    point("main_green", 1.0, role="lane", t="2026-10-09T10:00:00Z"))   # a lane point never counts
        return f"producers/{folder.name}"

    def test_a_declared_spec_contributes_a_tests_group(self) -> None:
        folder = self.plant()
        result = self.compute()
        doc = result["tracks"]["t-claim"]
        rows = {k["id"]: k for k in doc["kpis"]}
        for kpi in HEALTH:
            self.assertIn(kpi, rows, f"{kpi} reaches the track without a vibe-kpi edit")
            self.assertEqual(rows[kpi].get("group"), "Tests")
            self.assertEqual(rows[kpi]["folder"], folder)
        self.assertEqual(rows["main_green"]["latest"]["value"], 0.5, "counted (release) points only")
        self.assertEqual(rows["main_green"]["target"], 1.0)
        self.assertIsNone(rows["sppm"].get("group"), "the note's own KPIs keep no group")
        headline = ts.tracks(result)["t-claim"]["headline"] or {}
        self.assertNotIn("main_green", json.dumps(headline), "never the headline unless vibe-headline names it")
        self.assertEqual(schema.validator("vt-state-track-1").errors(doc), [])

    def test_listed_in_vibe_kpi_means_once_not_twice(self) -> None:
        folder = self.plant()
        ts.DestinationTest.edit_note(self, "t-claim", **{"vibe-kpi": ["producers/syn", folder]})
        doc = self.compute()["tracks"]["t-claim"]
        ids = [k["id"] for k in doc["kpis"]]
        self.assertEqual(ids.count("main_green"), 1)
        self.assertEqual(schema.validator("vt-state-track-1").errors(doc), [])

    def test_vibe_headline_can_name_it(self) -> None:
        self.plant()
        ts.DestinationTest.edit_note(self, "t-claim", **{"vibe-headline": "main_green"})
        headline = ts.tracks(self.compute())["t-claim"]["headline"] or {}
        self.assertIn("main_green", json.dumps(headline))

    def test_no_vibe_spec_no_tests_group(self) -> None:
        self.plant()
        doc = self.compute()["tracks"]["t-busy"]
        self.assertFalse([k for k in doc.get("kpis", []) if k.get("group") == "Tests"])


if __name__ == "__main__":
    unittest.main()
