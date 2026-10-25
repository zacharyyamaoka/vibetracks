"""The polish round's core acceptance tests (K-01 … K-13), each written red first against claude/vibetracks-contracts
5707201, then green. Every one runs on a scratch copy of fixtures/spaces (tests/test_state.py's Scratch); nothing
here reads this machine's real spaces, config or spool. The same items were proved on the real spaces by the lane's
handoff (``vt state`` / ``vt serve``, headless), never from this file.

    python3 -m pytest -q tests/test_state_polish.py          (from the repo root)
"""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path

from vibetracks.core import brief, check, rules, schema, state

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_state  # noqa: E402
from test_state import CONTEXT, H1, H2, NOW, Scratch, tracks  # noqa: E402

edit_note = test_state.DestinationTest.edit_note      # a helper; importing the class would collect its tests twice
UTC = timezone.utc
P = "claude-code:11111111-0000-4000-8000-000000000007"          # t-subagent's parent session in the fixtures
P_SUB = f"{P}/a9f8e7d6c5b4a392"                                 # its workflow agent (joins t-subagent by parent)
F = "claude-code:22222222-0000-4000-8000-000000000099"          # a fork of P (a copy of its transcript)


def valid(result: dict) -> list[str]:
    out = [f"bundle: {e}" for e in schema.validator("vt-bundle-1").errors(result["bundle"])]
    out += [f"state: {e}" for e in schema.validator("vt-state-1").errors(result["state"])]
    for tid, doc in result["tracks"].items():
        out += [f"{tid}: {e}" for e in schema.validator("vt-state-track-1").errors(doc)]
    return out


def point(kpi: str, t: str, value=None, **extra) -> dict:
    line = {"schema": "vt-kpi-point/1", "kpi": kpi, "t": t, "status": "measured"}
    if value is not None:
        line["value"] = value
    line.update(extra)
    return line


def at(delta: timedelta) -> str:
    return rules.fmt_ts(NOW + delta)


class Polish(Scratch):
    """Scratch, plus a producer folder of its own on a track of the work space."""

    def folder(self, name: str, catalog: dict, *lines: dict) -> Path:
        path = self.work / "producers" / name
        path.mkdir(parents=True, exist_ok=True)
        (path / "kpi_catalog.json").write_text(json.dumps({"schema": "vt-kpi-catalog/1", **catalog}), encoding="utf-8")
        if lines:
            self.append(path / "kpi_series.jsonl", *lines)
        return path

    def syn_catalog(self, change) -> None:
        path = self.work / "producers" / "syn" / "kpi_catalog.json"
        catalog = json.loads(path.read_text(encoding="utf-8"))
        change(catalog)
        path.write_text(json.dumps(catalog), encoding="utf-8")

    def syn(self, *lines: dict) -> None:
        self.append(self.work / "producers" / "syn" / "kpi_series.jsonl", *lines)


# ---------------------------------------------------------------- K-01: a producer's time is copied as written


class ProducerTimeAsWrittenTest(Polish):
    """WHY (round 2): vt state wrote kpis[].latest.t at whole seconds while the producer's t carried microseconds,
    so no chart point had the latest's time and the chart marked no latest beside a tile that showed one. Truthful
    rendering: a producer's t is copied verbatim wherever state names that point."""

    T = "2026-10-08T03:30:00.123456-07:00"          # the newest sppm point, sub-second, with the producer's offset

    def test_latest_headline_gate_and_last_write_keep_the_producers_string(self) -> None:
        self.syn(point("sppm", self.T, 15.5, n=30, labels={"role": "champion"}),
                 point("gate.success_floor", self.T, 0.6, **{"pass": True}, labels={"role": "champion"}))
        result = self.compute()
        doc = result["tracks"]["t-claim"]
        series = [json.loads(line) for line in (self.work / "producers/syn/kpi_series.jsonl").read_text().splitlines()]
        strings = {p["t"] for p in series}
        sppm = next(k for k in doc["kpis"] if k["id"] == "sppm")
        self.assertEqual(sppm["latest"]["t"], self.T)
        self.assertIn(sppm["latest"]["t"], strings, "the chart finds the point the latest names")
        self.assertEqual(doc["summary"]["headline"]["t"], self.T)
        self.assertEqual(tracks(result)["fixture-robotics"]["headline"]["t"], self.T, "read ` in t-claim`")
        gate = next(g for g in doc["gates"] if g["id"] == "gate.success_floor")
        self.assertEqual((gate["pass"], gate["t"]), (True, self.T))
        self.assertEqual(doc["summary"]["last_producer_write"], self.T)
        moves = [e for e in doc["timeline"] if e["kind"] == "kpi"]
        self.assertEqual(moves[0]["ts"], self.T, "the newest KPI move names the point's own time")
        self.assertEqual(valid(result), [])

    def test_a_time_the_schema_cannot_hold_is_written_in_vts_form(self) -> None:
        self.assertEqual(rules.as_written("2026-10-08T03:30:00.5-07:00"), "2026-10-08T03:30:00.5-07:00")
        self.assertEqual(rules.as_written("2026-10-08 10:30:00+00:00"), "2026-10-08T10:30:00Z")
        self.assertEqual(rules.as_written("2026-10-08T10:30:00.1234567891+00:00"), "2026-10-08T10:30:00Z")


# ---------------------------------------------------------------- K-02: gates read counted points only


class GatesCountedPointsTest(Polish):
    """WHY (round 2): one quick lane run turned a gate red on the track page and named it the next leg, while
    the headline read release points only. A gate reads the points its KPI counts: not reference, and the KPI's
    headline_role when it declares one."""

    def test_a_lane_evaluation_never_moves_a_gate_on_a_release_kpi(self) -> None:
        self.syn_catalog(lambda c: next(k for k in c["kpis"] if k["id"] == "success_rate").update(headline_role="champion"))
        late = "2026-10-09T18:00:00Z"
        self.syn(point("gate.success_floor", late, 0.9, **{"pass": True}, labels={"role": "lane"}))
        doc = self.compute()["tracks"]["t-claim"]
        gate = next(g for g in doc["gates"] if g["id"] == "gate.success_floor")
        self.assertEqual((gate["pass"], gate["t"]), (False, "2026-10-07T09:33:06-07:00"), "the champion's verdict stands")
        self.assertNotIn(late, [e["ts"] for e in doc["timeline"] if e["kind"] == "gate"])
        claim = next(c for c in doc["claims"] if c["kind"] == "done")
        self.assertEqual(claim["check"], "disagrees")

    def test_a_reference_evaluation_never_counts(self) -> None:
        self.syn(point("gate.success_floor", "2026-10-09T18:00:00Z", 0.9, **{"pass": True}, labels={"role": "reference"}))
        gate = next(g for g in self.compute()["tracks"]["t-claim"]["gates"] if g["id"] == "gate.success_floor")
        self.assertIs(gate["pass"], False)

    def test_the_rule_is_the_headline_points_rule(self) -> None:
        kpis = {"k": {"id": "k", "headline_role": "release"}}
        gate = {"id": "g", "applies_to": "k"}
        lines = [point("g", "2026-10-01T00:00:00Z", 1, **{"pass": True}, labels={"role": "release"}),
                 point("g", "2026-10-02T00:00:00Z", 1, **{"pass": False}, labels={"role": "lane"}),
                 point("g", "2026-10-03T00:00:00Z", 1, **{"pass": False}, labels={"role": "reference"})]
        self.assertEqual([p["t"] for p in rules.gate_points(lines, gate, kpis)], ["2026-10-01T00:00:00Z"])
        self.assertEqual(len(rules.gate_points(lines, {"id": "g"}, kpis)), 2, "no applies_to: only reference is left out")


# ---------------------------------------------------------------- K-03: sliced gate evaluations, worst per instant


class SlicedGateTest(Polish):
    """WHY (round 2): a twin bench's per-motor gate points became unsliced entries, so the Activity tab said
    "<gate> pass" and "<gate> fail" at one instant with no motor named, and the gate's verdict was whichever motor the
    file listed last. Evaluations at one instant roll up to the worst; the failing slices are named."""

    T1, T2 = "2026-10-09T10:00:00Z", "2026-10-09T12:00:00Z"

    def setUp(self) -> None:
        super().setUp()
        lines = [point("T5", self.T1, 1, **{"pass": True}, slice={"motor": m}) for m in ("m1", "m2", "m3")]
        lines += [point("T5", self.T2, 1, **{"pass": m != "m2"}, slice={"motor": m}) for m in ("m1", "m2", "m3")]
        self.folder("twin", {"kpis": [{"id": "stations", "title": "Stations", "level": 0, "direction": "higher"}],
                             "gates": [{"id": "T5", "title": "T5 · terms", "order": 0}]}, *lines)
        edit_note(self, "t-busy", **{"vibe-kpi": ["producers/twin"]})

    def test_one_verdict_and_one_entry_per_instant(self) -> None:
        result = self.compute()
        doc = result["tracks"]["t-busy"]
        gate = next(g for g in doc["gates"] if g["id"] == "T5")
        self.assertEqual((gate["pass"], gate["t"]), (False, self.T2))
        self.assertEqual(gate["slices"], {"of": 3, "fail": [{"motor": "m2"}]})
        entries = [(e["ts"], e["text"]) for e in doc["timeline"] if e["kind"] == "gate"]
        self.assertEqual(entries, [(self.T2, "T5 fail on motor m2 (1 of 3 slices)"), (self.T1, "T5 pass (3 of 3 slices)")])
        self.assertEqual(valid(result), [])

    def test_the_destination_names_the_failing_slices(self) -> None:
        edit_note(self, "t-busy", **{"vibe-done-when": ["gate:T5"]})
        cond = self.compute()["tracks"]["t-busy"]["destination"]["conditions"][0]
        self.assertEqual(cond["met"], False)
        self.assertIn("fail on motor m2", cond["why"])


# ---------------------------------------------------------------- K-04: the ladder orders within a producer


class LadderOrderTest(Polish):
    """WHY (round 2): two producers' rung ladders interleaved by order, and the next leg became the second
    producer's second rung. Each folder's gates keep their own order; folders follow the note's vibe-kpi order."""

    def setUp(self) -> None:
        super().setUp()
        kpi = {"kpis": [{"id": "x", "title": "X", "level": 0, "direction": "higher"}]}
        t = "2026-10-09T10:00:00Z"
        self.folder("rungs", {**kpi, "gates": [{"id": "a1", "order": 1}, {"id": "a0", "order": 0}]},
                    point("a0", t, 1, **{"pass": True}), point("a1", t, 1, **{"pass": False}))
        self.folder("twin", {"kpis": [{"id": "y", "title": "Y", "level": 1, "direction": "higher"}],
                             "gates": [{"id": "b0", "order": 0}, {"id": "b1", "order": 1}]},
                    point("b0", t, 1, **{"pass": False}), point("b1", t, 1, **{"pass": True}))
        edit_note(self, "t-busy", **{"vibe-kpi": ["producers/rungs", "producers/twin"]})

    def test_gates_in_folder_then_order(self) -> None:
        doc = self.compute()["tracks"]["t-busy"]
        self.assertEqual([(g["id"], g["folder"]) for g in doc["gates"]],
                         [("a0", "producers/rungs"), ("a1", "producers/rungs"), ("b0", "producers/twin"),
                          ("b1", "producers/twin")])
        self.assertEqual(schema.validator("vt-state-track-1").errors(doc), [])

    def test_the_next_leg_is_the_first_folders_lowest_failing_gate(self) -> None:
        doc = self.compute()["tracks"]["t-busy"]
        self.assertEqual(brief.next_leg(doc, [])["id"], "a1")


# ---------------------------------------------------------------- K-05: a spec run is activity


class SpecRunIsActivityTest(Polish):
    """WHY (round 2): minutes after a clean release run on main the track still read "Stale" from a write days old.
    A spec run, release or lane, is a producer write: it moves the track. Only release runs count toward the headline
    and the spec counts."""

    RUN_T = "2026-10-09T17:00:00Z"

    def spec_run(self, channel: str) -> None:
        edit_note(self, "t-claim", **{"vibe-spec": {"repo": "github.com/example/robot", "branch": "main",
                                                    "suites": {"unit": {"runner": "pytest", "start": "t"}}}})
        line = test_state.SpecBlockTest.run_line(self, "r-1", self.RUN_T, "unit", channel, "abc1234", 9, 0)
        self.append(self.work / "producers" / "spec-t-claim" / "runs_table.jsonl", line)

    def test_a_release_run_moves_a_stale_track(self) -> None:
        self.spec_run("release")
        result = self.compute()
        summary = tracks(result)["t-claim"]
        self.assertNotEqual(summary["state"]["word"], "stale", summary["state"])
        self.assertIn("a test run", summary["state"]["why"])
        moving = summary["answer"]["moving"]
        self.assertEqual(moving["word"], "moving")
        self.assertIn("a test run at 2026-10-09 17:00Z", moving["why"])
        self.assertEqual((moving["last_activity"], summary["last_producer_write"]), (self.RUN_T, self.RUN_T))
        self.assertEqual(result["tracks"]["t-claim"]["spec"]["pass"], 9)
        self.assertEqual(valid(result), [])

    def test_a_lane_run_is_activity_too_but_never_counted(self) -> None:
        self.spec_run("lane")
        result = self.compute()
        summary = tracks(result)["t-claim"]
        self.assertEqual(summary["answer"]["moving"]["word"], "moving")
        self.assertNotEqual(summary["state"]["word"], "stale")
        self.assertIsNone(result["tracks"]["t-claim"]["spec"]["pass"], "a lane run is never counted")
        self.assertEqual(summary["headline"]["kpi"], "sppm", "the headline still reads the producer")


# ---------------------------------------------------------------- K-06: forks and moved copies count once


class CopiesCountOnceTest(Polish):
    """WHY (round 2): a forked or account-moved session copies its transcript, so its subagents and asks reappear
    under the copy with the same ids and the same beats: each subagent listed about three times over, two rows showing
    the same hours of work. A subagent id and an ask id count once."""

    OWN = ("2026-10-09T18:30:05Z", "2026-10-09T18:30:55Z")          # the fork's one beat of its own (50 s)

    def fork(self, with_ask: bool = False) -> None:
        events = self.home / "events" / H1
        copied = []
        for path in sorted(events.glob("2026-*.jsonl")):
            for body in path.read_text(encoding="utf-8").splitlines():
                line = json.loads(body)
                if line["sid"] not in (P, P_SUB):
                    continue
                line = {**line, "id": f"fork-{line['id']}", "sid": line["sid"].replace(P, F)}
                if line.get("parent") == P:
                    line["parent"] = F
                copied.append(line)
        copied.append(self.event(id="fork-own-beat-01", ts=self.OWN[1], sid=F, type="beat", t0=self.OWN[0],
                                 t1=self.OWN[1], n=2))
        if with_ask:
            for sid, prefix in ((P, "orig"), (F, "fork")):
                copied.append(self.event(id=f"{prefix}-ask-open-01", ts="2026-10-09T18:40:00Z", sid=sid, type="ask.open",
                                         ask="toolu_shared_question", kind="question", label="Which bin?"))
        self.append(events / "2026-10-09.jsonl", *copied)

    def rows(self, result: dict) -> dict[str, dict]:
        return {r["sid"]: r for r in result["tracks"]["t-subagent"]["sessions"]}

    def test_a_forks_subagent_is_one_row_and_its_shared_beats_count_once(self) -> None:
        before = self.compute()
        self.fork()
        result = self.compute()
        rows = self.rows(result)
        self.assertNotIn(f"{F}/a9f8e7d6c5b4a392", rows, "the fork's copy of the subagent is folded")
        self.assertEqual(rows[P_SUB]["copies"], [f"{F}/a9f8e7d6c5b4a392"])
        self.assertEqual(rows[P_SUB]["worked_s_7d"], self.rows(before)[P_SUB]["worked_s_7d"], "counted once")
        self.assertEqual(rows[F]["copy_of"], P)
        self.assertEqual((rows[F]["worked_s_24h"], rows[F]["worked_s_7d"]), (50, 50), "only the fork's own beat")
        self.assertEqual(rows[P]["worked_s_7d"], self.rows(before)[P]["worked_s_7d"])
        summary = tracks(result)["t-subagent"]
        old = tracks(before)["t-subagent"]
        self.assertEqual(summary["sessions"]["total_7d"], old["sessions"]["total_7d"] + 1, "the fork, not its copy")
        self.assertEqual(summary["sessions"]["copies"], 1)
        self.assertIn("counted once", summary["answer"]["moving"]["why"])
        self.assertEqual(valid(result), [])

    def test_an_ask_shared_by_two_copies_waits_once(self) -> None:
        self.fork(with_ask=True)
        result = self.compute()
        summary = tracks(result)["t-subagent"]
        asks = [n for n in result["tracks"]["t-subagent"]["needs"] if n["source"] == "session"]
        self.assertEqual([n["ask"] for n in asks], ["Which bin?"])
        self.assertEqual(summary["answer"]["waiting"]["count"], 1)

    def test_an_ask_answered_in_one_copy_is_closed_in_both(self) -> None:
        self.fork(with_ask=True)
        self.append(self.home / "events" / H1 / "2026-10-09.jsonl",
                    self.event(id="fork-ask-close-01", ts="2026-10-09T18:45:00Z", sid=F, type="ask.close",
                               ask="toolu_shared_question", how="answered"))
        summary = tracks(self.compute())["t-subagent"]
        self.assertEqual(summary["answer"]["waiting"]["count"], 0)


# ---------------------------------------------------------------- K-07: a stale live file reads unknown, never 0


class StaleLiveFileTest(Polish):
    """WHY (round 2): with the host's live file past its ttl every session read live unknown, but state.json's
    sessions.live and rollup.live were 0, so the page said "no agents" and the project's word read Idle with no word
    about the stale file. Unknown is never idle and never none."""

    def stale_live(self) -> None:
        path = self.home / "events" / H1 / "live.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc["ts"] = at(-timedelta(minutes=20))                         # ttl 600 s: 10 min past it
        path.write_text(json.dumps(doc), encoding="utf-8")

    def test_the_counts_are_null_and_say_why(self) -> None:
        self.stale_live()
        result = self.compute()
        busy = tracks(result)["t-busy"]
        self.assertEqual((busy["sessions"]["live"], busy["sessions"]["working"]), (None, None))
        self.assertIn("live file of ws is from 2026-10-09 18:40Z", busy["sessions"]["why"])
        self.assertIn("ttl 600 s", busy["sessions"]["why"])
        self.assertIsNone(tracks(result)["fixture-robotics"]["rollup"]["live"])
        self.assertIn("live unknown", busy["state"]["why"])
        self.assertEqual(valid(result), [])

    def test_this_machines_stale_file_leaves_no_track_at_zero(self) -> None:
        # a session started here since the last ingest is unseen, so even a track with none in 7 d is unknown
        self.stale_live()
        needs = tracks(self.compute())["t-needs"]
        self.assertEqual(needs["sessions"]["total_7d"], 0)
        self.assertIsNone(needs["sessions"]["live"])
        self.assertIn("live file of ws", needs["sessions"]["why"])

    def test_a_fresh_file_keeps_its_counts(self) -> None:
        busy = tracks(self.compute())["t-busy"]
        self.assertIsInstance(busy["sessions"]["live"], int)
        self.assertNotIn("why", busy["sessions"])

    def test_a_peers_stale_file_makes_its_tracks_unknown(self) -> None:
        side = tracks(self.compute())["side-project"]           # its only sessions ran on the laptop, last synced 01:02Z
        self.assertIsNone(side["sessions"]["live"])
        self.assertIn("live file of laptop", side["sessions"]["why"])

    def test_nothing_ingested_reads_not_ingested(self) -> None:
        test_state_fix_round_drop_events(self)
        result = self.compute()
        busy = tracks(result)["t-busy"]
        self.assertEqual((busy["sessions"]["live"], busy["sessions"]["working"], busy["sessions"]["total_7d"]),
                         (None, None, None))
        self.assertIn("no agent events ingested on this machine yet", busy["sessions"]["why"])
        self.assertIsNone(busy["answer"]["moving"]["worked_s_7d"], "C-07's null worked time stays")
        self.assertEqual(valid(result), [])


def test_state_fix_round_drop_events(case: Scratch) -> None:
    import shutil  # noqa: PLC0415

    for events in [case.home / "events", *(case.home / "hosts").glob("*/events")]:
        shutil.rmtree(events)


test_state_fix_round_drop_events.__test__ = False       # a helper, not a test


# ---------------------------------------------------------------- K-08: moving slices are computed by vt state


class MovingSlicesTest(Polish):
    """WHY (round 2): the drill's "Moving slices" were ranked in the browser (P6), from rows that mixed
    a browser-measured slice with a stand-in, the very mix headline_role keeps out of the headline. vt state ranks
    them per KPI from counted points only, the same 7-day change as "improving", largest relative change first."""

    def setUp(self) -> None:
        super().setUp()
        m = {"role": "measured"}
        lines = [
            point("lat", at(-timedelta(days=6)), 100, slice={"phase": "cold"}, labels=m),
            point("lat", at(-timedelta(days=1)), 80, slice={"phase": "cold"}, labels=m),        # 100 → 80: 0.2
            point("lat", at(-timedelta(days=8)), 10, slice={"phase": "warm"}, labels=m),        # before the window
            point("lat", at(-timedelta(days=2)), 5, slice={"phase": "warm"}, labels=m),         # 10 → 5: 0.5
            point("lat", at(-timedelta(days=3)), 50, slice={"phase": "hot"}, labels=m),
            point("lat", at(-timedelta(hours=1)), 500, slice={"phase": "hot"}, labels={"role": "stand-in"}),
            point("lat", at(-timedelta(days=5)), 7, slice={"phase": "flat"}, labels=m),
            point("lat", at(-timedelta(days=1)), 7, slice={"phase": "flat"}, labels=m),
            point("lat", at(-timedelta(days=4)), 1, slice={"phase": "ref"}, labels={"role": "reference"}),
            point("lat", at(-timedelta(days=1)), 9, slice={"phase": "ref"}, labels={"role": "reference"}),
            point("lat", at(-timedelta(days=1)), 60, labels=m),
        ]
        self.folder("bench", {"kpis": [{"id": "lat", "title": "Latency", "level": 0, "direction": "lower",
                                        "headline_role": "measured", "facets": ["phase"]}]}, *lines)
        edit_note(self, "t-busy", **{"vibe-kpi": ["producers/bench"]})

    def test_ranked_from_counted_points_by_relative_change(self) -> None:
        result = self.compute()
        row = next(k for k in result["tracks"]["t-busy"]["kpis"] if k["id"] == "lat")
        moving = row["moving"]
        self.assertEqual(moving["window_d"], 7)
        self.assertEqual([(s["slice"], s["facet"], s["value"], s["from"], s["to"], s["change"]) for s in moving["slices"]],
                         [({"phase": "warm"}, "phase", "warm", 10, 5, -5), ({"phase": "cold"}, "phase", "cold", 100, 80, -20)])
        warm = moving["slices"][0]
        self.assertEqual((warm["from_t"], warm["to_t"], warm["points"]),
                         (at(-timedelta(days=8)), at(-timedelta(days=2)), 1))
        self.assertNotIn("omitted", moving)
        self.assertEqual(valid(result), [])

    def test_capped_with_the_rest_counted(self) -> None:
        lines = []
        for n in range(state.SLICE_CAP + 3):
            lines += [point("lat", at(-timedelta(days=3)), 10, slice={"phase": f"p{n:02d}"}, labels={"role": "measured"}),
                      point("lat", at(-timedelta(days=1)), 10 + n + 1, slice={"phase": f"p{n:02d}"},
                            labels={"role": "measured"})]
        self.append(self.work / "producers" / "bench" / "kpi_series.jsonl", *lines)
        moving = next(k for k in self.compute()["tracks"]["t-busy"]["kpis"] if k["id"] == "lat")["moving"]
        self.assertEqual(len(moving["slices"]), state.SLICE_CAP)
        self.assertEqual(moving["omitted"], 5)


# ---------------------------------------------------------------- K-09: a host-local ref has a display name


class LocalNamesTest(Polish):
    """WHY (round 2): the README's source and the Reports tab showed the opaque key 'f/local/<16 hex>'. Beside
    each host-local ref the track file names its file, never its path."""

    def test_each_host_local_ref_is_named_by_its_file(self) -> None:
        local = Path(tempfile.mkdtemp(dir=self.root))
        (local / "README.md").write_text("# Bench\n", encoding="utf-8")
        (local / "reports").mkdir()
        for name in ("grasp-2026-10-20.html", "grasp-2026-10-21.html"):
            (local / "reports" / name).write_text("<p>r</p>", encoding="utf-8")
        edit_note(self, "t-claim", **{"vibe-readme": {"local": str(local / "README.md")},
                                      "vibe-reports": [{"local": str(local / "reports" / "*.html")}]})
        result = self.compute()
        refs = result["tracks"]["t-claim"]["refs"]
        self.assertEqual(refs["names"][refs["readme"]], "README.md")
        self.assertEqual(sorted(refs["names"][r] for r in refs["reports"]),
                         ["grasp-2026-10-20.html", "grasp-2026-10-21.html"])
        self.assertTrue(all("/" not in name and str(self.root) not in name for name in refs["names"].values()))
        self.assertEqual(valid(result), [])

    def test_no_host_local_ref_no_names(self) -> None:
        self.assertNotIn("names", self.compute()["tracks"]["t-claim"]["refs"])


# ---------------------------------------------------------------- K-10: a KPI move is a changed value


class KpiMoveTest(Polish):
    """WHY (round 2): the Activity tab logged the same KPI value twice, a minute apart. Only a changed value is a
    move; the first measurement is one."""

    def test_an_unchanged_value_is_no_move(self) -> None:
        self.syn(point("sppm", "2026-10-09T10:00:00Z", 15.0, labels={"role": "champion"}),
                 point("sppm", "2026-10-09T11:00:00Z", 15.0, labels={"role": "champion"}),
                 point("sppm", "2026-10-09T12:00:00Z", 16.0, labels={"role": "champion"}))
        moves = [(e["ts"], e["text"]) for e in self.compute()["tracks"]["t-claim"]["timeline"] if e["kind"] == "kpi"]
        self.assertEqual(moves[:2], [("2026-10-09T12:00:00Z", "sppm = 16"), ("2026-10-09T10:00:00Z", "sppm = 15")])
        texts = [text for _ts, text in moves]
        self.assertTrue(all(a != b for a, b in zip(texts, texts[1:])), "no two moves in a row say the same value")


# ---------------------------------------------------------------- K-11: one window for worked time and its days


class WorkedWindowTest(Polish):
    """WHY (round 2): worked_s_7d was a rolling 168 h while worked_daily was 7 calendar days, so the week read hours
    over a day strip of dashes. Both are the 7 calendar days in generated_on.tz, today included."""

    SID = "claude-code:44444444-0000-4000-8000-000000000002"

    def test_the_week_is_the_sum_of_its_days(self) -> None:
        start = datetime(2026, 10, 2, 20, 0, tzinfo=UTC)             # inside 168 h of NOW, before the first day shown
        lines = [self.event(id="wk-start-000001", ts=rules.fmt_ts(start), sid=self.SID, type="session.start",
                            agent="claude-code", kind="interactive", cwd="/srv/wk", branch="claude/t-busy-wk")]
        for minute in range(30):
            t0 = start + timedelta(minutes=minute)
            lines.append(self.event(id=f"wk-beat-{minute:06d}", ts=rules.fmt_ts(t0 + timedelta(minutes=1)),
                                    sid=self.SID, type="beat", t0=rules.fmt_ts(t0),
                                    t1=rules.fmt_ts(t0 + timedelta(minutes=1)), n=1))
        self.append(self.home / "events" / H1 / "2026-10-02.jsonl", *lines)
        result = self.compute()
        for tid in ("t-busy", "t-subagent", "t-stale"):
            with self.subTest(tid):
                doc = result["tracks"][tid]
                self.assertEqual(doc["summary"]["answer"]["moving"]["worked_s_7d"], sum(d["s"] for d in doc["worked_daily"]))
                self.assertEqual(doc["worked_daily"][0]["date"], "2026-10-03")
        rollup = tracks(result)["fixture-robotics"]["rollup"]
        self.assertIsInstance(rollup["worked_s_7d"], int)


# ---------------------------------------------------------------- K-12: when and from what the state was computed


class NewestInputTest(Polish):
    """WHY (round 2): the freshness line showed bundle.as_of, the live file's time, so a bundle built after a
    producer write said "as of" a time before it. bundle.json says when it was computed (generated_at, the one
    compute time, rewritten every pass) and the newest input behind it (newest_input, a data time: it moves only when
    an input does, so state.json and tracks/*.json stay byte-stable)."""

    def test_the_newest_input_is_named(self) -> None:
        t = "2026-10-09T11:59:50-07:00"                 # 18:59:50Z: newer than every event (18:59Z) and record
        self.syn(point("sppm", t, 15.0, labels={"role": "champion"}))
        result = self.compute()
        self.assertEqual(result["bundle"]["generated_at"], rules.fmt_ts(NOW))
        self.assertEqual(result["bundle"]["newest_input"], {"t": t, "what": "a producer write in work/producers/syn"})
        self.assertEqual(valid(result), [])

    def test_it_moves_with_inputs_never_with_the_clock(self) -> None:
        first = self.compute(now=NOW + timedelta(hours=2))
        second = self.compute(now=NOW + timedelta(hours=2, minutes=1))
        self.assertEqual(first["bundle"]["newest_input"], second["bundle"]["newest_input"])
        self.assertNotEqual(first["bundle"]["generated_at"], second["bundle"]["generated_at"])
        self.assertEqual(state.bundle_files(first)["state.json"], state.bundle_files(second)["state.json"])


# ---------------------------------------------------------------- K-13: vt check names a rule that can never match


class ShadowedRuleTest(unittest.TestCase):
    """WHY (round 2): two top-level tracks declared one repo and one cwd; the tie-break (depth, length, track id)
    gave every session to the first id, so the second track's rules joined none, with nothing said."""

    def space(self, root: Path, notes: dict[str, str]) -> Path:
        space = root / "s"
        (space / "tracks").mkdir(parents=True)
        (space / "space.yaml").write_text("schema: vt-space/1\nname: s\nowner: owner@example.com\n", encoding="utf-8")
        for tid, extra in notes.items():
            (space / "tracks" / f"{tid}.md").write_text(f"---\nvibe-track: 1\nvibe-id: {tid}\nvibe-title: {tid}\n{extra}"
                                                        "---\nbody\n", encoding="utf-8")
        return space

    def run_check(self, space: Path) -> list:
        with redirect_stdout(io.StringIO()):
            _code, report, _ = check.run([str(space), "--now", CONTEXT["now"]])
        return [p for p in report.problems if "never joins" in p.what]

    def test_the_same_repo_and_cwd_at_the_same_depth_warn_on_the_loser(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            rules_ = "vibe-sessions:\n  repos: [github.com/example/hub]\n  cwds: [/srv/hub/]\n"
            found = self.run_check(self.space(Path(name), {"t-first": rules_, "t-second": rules_ + "  titles: [two]\n"}))
        self.assertEqual(sorted((p.where.split("/")[-1], p.level) for p in found),
                         [("t-second.md", "warning"), ("t-second.md", "warning")])
        self.assertTrue(all("never joins a session to t-second" in p.what and "picks t-first" in p.what for p in found))
        self.assertTrue(any("repos 'github.com/example/hub'" in p.what for p in found))
        self.assertTrue(any("cwds '/srv/hub'" in p.what for p in found))

    def test_a_deeper_track_or_another_value_is_no_warning(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            found = self.run_check(self.space(Path(name), {
                "proj": "vibe-sessions:\n  repos: [github.com/example/hub]\n",
                "child": "vibe-parent: proj\nvibe-sessions:\n  repos: [github.com/example/hub]\n",
                "other": "vibe-sessions:\n  repos: [github.com/example/other]\n"}))
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
