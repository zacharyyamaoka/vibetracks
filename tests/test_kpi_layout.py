"""PEP 0014: a track's KPI layout (``vibe-kpi-layout``), from the note to the track file.

    python3 -m pytest -q tests/test_kpi_layout.py          (from the repo root)

Zach, 2026-10-27: "I want the option to like re order them. from like the important KPIs to the ones that are not as
important ... I also need to add like grouping and headers and sub headers to organize the KPIs". The rulers here:

- ``kpi_layout.resolve`` keeps the note's order, places sub-groups one level deep, reads the hero as the first N ids,
  says "not measured yet" for an id no producer writes (never 0), keeps a duplicate's first place and says so, puts
  every unlisted KPI in Other (vt state's group first, then the producers in the note's order), and never raises on a
  malformed value;
- the schemas: the note key is strict (vt check refuses a bad shape), the record key is an edit key, the track file's
  ``kpi_layout`` validates;
- ``vt state`` writes ``kpi_layout`` only for a note that declares one (every other track file is byte for byte the
  golden's: tests/test_state.py), and resolves an agent's open proposal into ``kpi_layout_proposals``;
- ``vt set`` reads a layout as YAML (or ``@file``), ``vt apply`` writes it back as YAML that reads the same, act/set
  takes it as a person's edit, ``vt check`` warns on a KPI listed twice.
"""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import yaml

from vibetracks.core import apply as apply_mod
from vibetracks.core import check, kpi_layout, records, schema, state

from .test_state import CONTEXT, H1, Scratch

ROWS = [
    {"id": "sppm", "level": 0, "folder": "producers/syn", "group": None},
    {"id": "success_rate", "level": 1, "folder": "producers/syn", "group": None},
    {"id": "compute_mean_s", "level": 1, "folder": "producers/syn", "group": None},
    {"id": "compute_p95_s", "level": 1, "folder": "producers/syn", "group": None},
    {"id": "build_s", "level": 1, "folder": "/abs/bench", "group": None},
    {"id": "main_green", "level": 0, "folder": "producers/spec-t", "group": "Tests"},
]
FOLDERS = [("producers/syn", "Synthetic grasp bench"), ("/abs/bench", None), ("producers/spec-t", "t tests")]
GOLDEN_TRACK = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "expected" / "bundle" / "tracks" / "t-claim.json")
                          .read_text(encoding="utf-8"))

LAYOUT = {
    "hero": 2,
    "groups": [
        {"title": "Throughput", "note": "what the bench is for",
         "kpis": ["sppm", {"id": "picks_per_hour", "title": "Picks per hour", "note": "ideally high"}]},
        {"title": "Speed", "kpis": ["compute_mean_s"],
         "groups": [{"title": "Tails", "kpis": ["compute_p95_s"]}]},
    ],
}


def ids(group: dict) -> list[str]:
    return [e["id"] for e in group["kpis"]]


class ResolveTest(unittest.TestCase):
    def setUp(self) -> None:
        self.out = kpi_layout.resolve(LAYOUT, ROWS, FOLDERS)

    def test_groups_and_sub_groups_in_the_notes_order(self) -> None:
        self.assertEqual([g["title"] for g in self.out["groups"]], ["Throughput", "Speed"])
        self.assertEqual([g["key"] for g in self.out["groups"]], ["throughput", "speed"])
        self.assertEqual(ids(self.out["groups"][0]), ["sppm", "picks_per_hour"])
        speed = self.out["groups"][1]
        self.assertEqual(ids(speed), ["compute_mean_s"])
        self.assertEqual([(s["key"], s["title"], ids(s)) for s in speed["groups"]], [("speed/tails", "Tails", ["compute_p95_s"])])
        self.assertEqual(self.out["groups"][0]["note"], "what the bench is for")
        self.assertEqual(self.out["source"], "note")

    def test_the_hero_is_the_first_n_ids_in_order(self) -> None:
        self.assertEqual(self.out["hero"], ["sppm", "picks_per_hour"])
        self.assertEqual(kpi_layout.resolve({**LAYOUT, "hero": 0}, ROWS, FOLDERS)["hero"], [])
        self.assertEqual(kpi_layout.resolve({"groups": LAYOUT["groups"]}, ROWS, FOLDERS)["hero"], ["sppm"])

    def test_an_id_no_producer_writes_is_not_measured_yet_never_zero(self) -> None:
        entry = self.out["groups"][0]["kpis"][1]
        self.assertEqual(entry, {"id": "picks_per_hour", "title": "Picks per hour", "note": "ideally high", "missing": True,
                                 "why": "not measured yet: no producer of this track writes picks_per_hour"})
        self.assertNotIn("missing", self.out["groups"][0]["kpis"][0])

    def test_every_unlisted_kpi_is_in_other_by_group_then_folder(self) -> None:
        other = self.out["other"]
        self.assertEqual(other["count"], 3)
        self.assertEqual([(g["key"], g["title"], g["folder"], ids(g)) for g in other["groups"]], [
            ("other/tests", "Tests", "producers/spec-t", ["main_green"]),
            ("other/synthetic-grasp-bench", "Synthetic grasp bench", "producers/syn", ["success_rate"]),
            ("other/bench", "bench", "/abs/bench", ["build_s"]),
        ])
        placed = {e["id"] for g in self.out["groups"] for e in g["kpis"] + [x for s in g["groups"] for x in s["kpis"]]}
        everything = placed | {e["id"] for g in other["groups"] for e in g["kpis"]}
        self.assertTrue({r["id"] for r in ROWS} <= everything, "a KPI of the track is in no group and not in Other")

    def test_a_kpi_listed_twice_keeps_its_first_place_and_says_so(self) -> None:
        twice = {"groups": [{"title": "A", "kpis": ["sppm"]}, {"title": "B", "kpis": ["sppm", "success_rate"]}]}
        out = kpi_layout.resolve(twice, ROWS, FOLDERS)
        self.assertEqual([ids(g) for g in out["groups"]], [["sppm"], ["success_rate"]])
        self.assertEqual(out["problems"], ["sppm is listed twice (A, B): the first place is kept"])

    def test_two_groups_with_one_title_get_two_keys(self) -> None:
        out = kpi_layout.resolve({"groups": [{"title": "Speed"}, {"title": "Speed"}, {"title": "Other"}]}, ROWS, FOLDERS)
        self.assertEqual([g["key"] for g in out["groups"]], ["speed", "speed-2", "other-2"])

    def test_a_malformed_value_is_read_as_far_as_it_goes_never_raised(self) -> None:
        for bad in ("groups", 3, ["sppm"], {"groups": "sppm"}, {"groups": [None, {"kpis": ["sppm"]}, {"title": "T", "kpis": "x"}]},
                    {"hero": 9, "groups": [{"title": "T", "kpis": [7, {"no": "id"}, "sppm"]}]}):
            with self.subTest(bad=bad):
                out = kpi_layout.resolve(bad, ROWS, FOLDERS)
                self.assertTrue(out["problems"])
                doc = {**GOLDEN_TRACK, "kpi_layout": out}
                self.assertEqual([str(e) for e in schema.validator("vt-state-track-1").errors(doc)], [])
        out = kpi_layout.resolve({"hero": 9, "groups": [{"title": "T", "kpis": [7, "sppm"]}]}, ROWS, FOLDERS)
        self.assertEqual(out["hero"], ["sppm"])


class SchemaTest(unittest.TestCase):
    def note(self, layout) -> list[str]:
        return [str(e) for e in schema.validator("vt-track-1", "strict").errors(
            {"vibe-track": 1, "vibe-id": "t", "vibe-title": "T", "vibe-kpi-layout": layout})]

    def test_the_note_key_is_strict(self) -> None:
        self.assertEqual(self.note(LAYOUT), [])
        self.assertTrue(self.note({"hero": 3, "groups": [{"title": "A"}]}))
        self.assertTrue(self.note({"groups": [{"kpis": ["sppm"]}]}), "a group needs a title")
        self.assertTrue(self.note({"groups": [{"title": "A", "colour": "red"}]}), "an unknown group key is refused")
        self.assertTrue(self.note({"groups": [{"title": "A", "groups": [{"title": "B", "groups": []}]}]}),
                        "sub-groups go one level deep")
        self.assertTrue(self.note({"groups": []}), "a layout has at least one group")

    def test_the_record_key_is_an_edit_key(self) -> None:
        self.assertIn("vibe-kpi-layout", records.edit_keys())
        self.assertEqual(records.check_value("t", "vibe-kpi-layout", LAYOUT), [])
        self.assertTrue(records.check_value("t", "vibe-kpi-layout", {"groups": "x"}))


class StateTest(Scratch):
    def write_layout(self, layout: dict) -> None:
        path = self.work / "tracks" / "t-claim.md"
        text = path.read_text(encoding="utf-8")
        path.write_text(apply_mod.apply_value(text, "vibe-kpi-layout", layout), encoding="utf-8")

    def test_only_a_note_that_declares_one_gets_a_kpi_layout(self) -> None:
        self.write_layout({"groups": [{"title": "Speed", "kpis": ["compute_mean_s", "compute_p95_s", "not_yet"]}]})
        result = self.compute()
        doc = result["tracks"]["t-claim"]
        layout = doc["kpi_layout"]
        self.assertEqual(layout["hero"], ["compute_mean_s"])
        self.assertEqual(ids(layout["groups"][0]), ["compute_mean_s", "compute_p95_s", "not_yet"])
        self.assertTrue(layout["groups"][0]["kpis"][2]["missing"])
        self.assertEqual([ids(g) for g in layout["other"]["groups"]], [["sppm", "success_rate"]])
        self.assertEqual(layout["other"]["groups"][0]["title"], "Synthetic grasp bench (fixture)")
        self.assertEqual(schema.validator("vt-state-track-1").errors(doc), [])
        for tid, other in result["tracks"].items():
            if tid != "t-claim":
                self.assertNotIn("kpi_layout", other, tid)
        self.assertFalse([p for p in doc["problems"] if "unknown keys" in p["what"]], doc["problems"])

    def test_an_agents_proposal_is_resolved_for_a_preview(self) -> None:
        note = (self.work / "tracks" / "t-claim.md").read_bytes()
        agent = {"person": CONTEXT["person"], "agent": "claude-code", "sid": "claude-code:abc", "model": "claude-opus-5-5"}
        self.append(self.work / "records" / H1 / "2026-10-09.jsonl", self.record(
            id="rec-layout-0001", ts="2026-10-09T18:00:00Z", type="edit", track="t-claim", by=agent,
            key="vibe-kpi-layout", value={"groups": [{"title": "Speed", "kpis": ["compute_p95_s"]}]},
            base=records.sha256(note)))
        doc = self.compute()["tracks"]["t-claim"]
        self.assertNotIn("kpi_layout", doc)
        self.assertEqual([p["record"] for p in doc["destination"]["proposals"]], ["rec-layout-0001"])
        (proposal,) = doc["kpi_layout_proposals"]
        self.assertEqual(proposal["record"], "rec-layout-0001")
        self.assertEqual(proposal["layout"]["source"], "proposal")
        self.assertEqual(proposal["layout"]["hero"], ["compute_p95_s"])
        self.assertEqual(schema.validator("vt-state-track-1").errors(doc), [])


class WriteTest(unittest.TestCase):
    def test_vt_set_reads_yaml_and_a_file(self) -> None:
        text = yaml.safe_dump(LAYOUT, sort_keys=False)
        self.assertEqual(records.parse_value("vibe-kpi-layout", [text]), LAYOUT)
        self.assertEqual(records.parse_value("vibe-kpi-layout", ["{groups: [{title: A, kpis: [sppm]}]}"]),
                         {"groups": [{"title": "A", "kpis": ["sppm"]}]})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "layout.yaml"
            path.write_text(text, encoding="utf-8")
            self.assertEqual(records.parse_value("vibe-kpi-layout", [f"@{path}"]), LAYOUT)
        with self.assertRaises(records.VerbError):
            records.parse_value("vibe-kpi-layout", ["[sppm]"])
        self.assertEqual(records.full_key("kpi-layout"), "vibe-kpi-layout")

    def test_apply_writes_yaml_that_reads_the_same_and_keeps_the_body(self) -> None:
        note = "---\nvibe-track: 1\nvibe-id: t\nvibe-title: T\n---\n\n# T\n\nThe body, exactly.\n"
        out = apply_mod.apply_value(note, "vibe-kpi-layout", LAYOUT)
        data, _ = check.front_matter(out)
        self.assertEqual(data["vibe-kpi-layout"], LAYOUT)
        self.assertTrue(out.endswith("# T\n\nThe body, exactly.\n"))
        again = apply_mod.apply_value(out, "vibe-kpi-layout", {"groups": [{"title": "A", "kpis": ["sppm"]}]})
        self.assertEqual(check.front_matter(again)[0]["vibe-kpi-layout"], {"groups": [{"title": "A", "kpis": ["sppm"]}]})
        self.assertEqual(again.count("vibe-kpi-layout"), 1)

    def test_act_set_takes_it_as_a_persons_edit(self) -> None:
        from vibetracks.views import act
        from vibetracks.views.config import ServeConfig

        with tempfile.TemporaryDirectory() as tmp:
            config = ServeConfig(bundle=Path(tmp), spool=Path(tmp) / "spool", vt_home=Path(tmp), host=H1,
                                 person=CONTEXT["person"])
            st = {"tracks": [{"id": "t-claim", "space": "work"}]}
            record = act.build_record(config, "set", {"track": "t-claim", "key": "vibe-kpi-layout", "value": LAYOUT,
                                                       "base": "0" * 64}, st, None, {"person": CONTEXT["person"], "via": "page"})
        self.assertEqual((record["type"], record["key"], record["value"]), ("edit", "vibe-kpi-layout", LAYOUT))
        self.assertEqual(act.capability_for("set", {"key": "vibe-kpi-layout"}), "edit")


class CheckTest(Scratch):
    def test_vt_check_warns_on_a_kpi_listed_twice_and_refuses_a_bad_shape(self) -> None:
        path = self.work / "tracks" / "t-claim.md"
        text = path.read_text(encoding="utf-8")
        path.write_text(apply_mod.apply_value(text, "vibe-kpi-layout", {"groups": [{"title": "A", "kpis": ["sppm"]},
                                                                                   {"title": "B", "kpis": ["sppm"]}]}),
                        encoding="utf-8")
        out = io.StringIO()
        with redirect_stdout(out):
            check.main(["--strict", str(self.work)])
        self.assertIn("vibe-kpi-layout lists sppm twice (A, B): the first place is kept", out.getvalue())
        path.write_text(apply_mod.apply_value(text, "vibe-kpi-layout", {"groups": [{"kpis": ["sppm"]}]}), encoding="utf-8")
        out = io.StringIO()
        with redirect_stdout(out):
            code = check.main(["--strict", str(self.work)])
        self.assertNotEqual(code, 0, out.getvalue())
        self.assertIn("vibe-kpi-layout", out.getvalue())


if __name__ == "__main__":
    unittest.main()
