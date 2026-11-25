"""``vt state`` (core lane A): the golden bundle byte for byte, the rulers that must stay red when the fold is wrong,
and read mode on the files PEP 0011 names.

    python3 -m pytest -q tests/test_state.py          (from the repo root)

WHY the golden is the ruler: ``fixtures/expected/bundle`` was computed by ``fixtures/make_spaces.py`` from in-memory
sessions, before any ``vt state`` existed, and held against today's home and a hand table (tests/test_fixture_spaces.py).
``vt state`` computes it again from the files alone. Two parts are not pinned and are dropped before comparing:
``timeline`` and the KPI ``slices`` / ``omitted`` (fixtures/README.md); they are checked against the schemas instead.

The three rulers the build plan names (each mutation-tested red once by hand, see the lane's handoff):

- a claim wired into the state word turns ClaimsNeverMoveStateTest red;
- a frozen folder that reads "flat" turns FrozenFolderTest red;
- a catalog rewrite that reads as activity turns CatalogRewriteTest red.
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from vibetracks.core import check, rules, schema, state

try:
    from jsonschema import Draft202012Validator as Oracle
except ImportError:  # pragma: no cover
    Oracle = None

REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "fixtures"
GOLDEN = FIXTURES / "expected" / "bundle"
CONTEXT = json.loads((FIXTURES / "expected" / "context.json").read_text(encoding="utf-8"))
H1, H2 = "b55e9683-7854-4121-a56a-9bae7c3ab1da", "0f1e2d3c-4b5a-4968-8776-5a4b3c2d1e0f"
NOW = rules.parse_ts(CONTEXT["now"])


def context(root: Path = FIXTURES, *, now: datetime = NOW, local: Path | None = None,
            writers: dict[str, str] | None = None) -> state.Context:
    spaces = [state.Space(name, root / value["path"], (writers or {}).get(name, value["writer"]))
              for name, value in sorted(CONTEXT["spaces"].items())]
    return state.Context(now=now, host=CONTEXT["host"], host_name=CONTEXT["host_name"], person=CONTEXT["person"],
                         vt=CONTEXT["vt"], home=CONTEXT["home_space"], spaces=spaces, local_dir=local,
                         hosts=CONTEXT["hosts"])


def unpinned(doc: dict) -> dict:
    """The golden leaves out the timeline and the KPI slices (fixtures/README.md); so does the comparison. It also
    leaves out ``producers`` and ``kpis[].fresh`` (freshness, 2026-10-28): the golden was computed before they existed
    and nothing in it is stale; tests/test_kpi_live.py pins them against hand-worked times instead."""

    doc = json.loads(json.dumps(doc))
    if doc.get("schema") == "vt-state-track/1":
        doc.pop("timeline", None)
        doc.pop("producers", None)
        for kpi in doc.get("kpis", []):
            kpi.pop("slices", None)
            kpi.pop("omitted", None)
            kpi.pop("fresh", None)
    return doc


def tracks(result: dict) -> dict[str, dict]:
    return {t["id"]: t for t in result["state"]["tracks"]}


def verdicts(result: dict) -> dict[str, tuple]:
    return {t["id"]: (t["state"], t["health"], t["rollup"], t["answer"], t["headline"]) for t in result["state"]["tracks"]}


class Scratch(unittest.TestCase):
    """A writable copy of fixtures/spaces: a test may plant lines or edit a note without touching the golden."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        shutil.copytree(FIXTURES / "spaces", self.root / "spaces")
        self.home = self.root / "spaces" / "home"
        self.work = self.root / "spaces" / "work"
        self.local = self.root / "local"
        self.local.mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def compute(self, **kwargs) -> dict:
        return state.compute(context(self.root, local=self.local, **kwargs))

    def append(self, path: Path, *lines: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            for line in lines:
                handle.write(json.dumps(line) + "\n")

    def record(self, **fields) -> dict:
        return {"schema": "vt-record/1", "host": H1, "by": {"person": CONTEXT["person"], "via": "cli"}, **fields}

    def event(self, **fields) -> dict:
        return {"schema": "vt-event/1", "host": H1, "src": "claude-code/log", **fields}


# ---------------------------------------------------------------- the golden


class GoldenTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.result = state.compute(context())
        cls.files = state.bundle_files({"bundle": cls.result["bundle"], "state": cls.result["state"],
                                        "tracks": {t: unpinned(d) for t, d in cls.result["tracks"].items()}})

    def test_the_same_files_as_the_golden(self) -> None:
        golden = sorted(p.relative_to(GOLDEN).as_posix() for p in GOLDEN.rglob("*.json"))
        self.assertEqual(sorted(self.files), golden)

    def test_every_file_byte_for_byte(self) -> None:
        for rel, text in sorted(self.files.items()):
            with self.subTest(rel):
                self.assertEqual(text, (GOLDEN / rel).read_text(encoding="utf-8"))

    def test_the_full_output_validates_both_ways(self) -> None:
        docs = [("vt-bundle-1", self.result["bundle"]), ("vt-state-1", self.result["state"])]
        docs += [("vt-state-track-1", doc) for doc in self.result["tracks"].values()]
        for name, doc in docs:
            with self.subTest(doc.get("id") or name):
                self.assertEqual(schema.validator(name).errors(doc), [])
                if Oracle is not None:
                    self.assertEqual([e.message for e in Oracle(schema.load(name)).iter_errors(doc)], [])

    def test_two_passes_give_the_same_bytes(self) -> None:
        again = state.bundle_files(state.compute(context()))
        self.assertEqual(again, state.bundle_files(self.result))

    def test_slices_recompute_the_headline_from_its_runs(self) -> None:
        # An oracle from outside the fold: kpi.aggregate recomputes sppm from the three runs behind the latest point;
        # their one tier, "full", must give the producer's own headline value.
        claim = self.result["tracks"]["t-claim"]
        sppm = next(k for k in claim["kpis"] if k["id"] == "sppm")
        self.assertEqual(sppm["slices"]["tier"], [{"value": "full", "kpi_value": sppm["latest"]["value"], "n_runs": 3}])
        self.assertEqual({row["value"] for row in sppm["slices"]["env"]},
                         {"clutter6d/hard", "graspnet1b/novel", "graspnet1b/seen"})

    def test_the_timeline_is_newest_first_and_capped(self) -> None:
        for tid, doc in self.result["tracks"].items():
            with self.subTest(tid):
                times = [rules.parse_ts(e["ts"]) for e in doc["timeline"]]
                self.assertEqual(times, sorted(times, reverse=True))
                self.assertLessEqual(len(times), state.TIMELINE_MAX)

    def test_vt_check_accepts_the_written_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            out = Path(name) / "bundle"
            state.write_bundle(self.result, out)
            with redirect_stdout(io.StringIO()):
                code, report, _ = check.run([str(out), "--strict", "--now", CONTEXT["now"]])
            self.assertEqual(code, 0, [p.as_dict() for p in report.problems])


# ---------------------------------------------------------------- the three rulers of the build plan


class ClaimsNeverMoveStateTest(Scratch):
    def test_the_top_level_pages_use_the_home_spaces_view_file(self) -> None:
        """WHY (2026-11-01): the page took the first space by name, so it read another space's edited file."""
        view = self.home / "views"
        view.mkdir(parents=True)
        (view / "feedback.base").write_text("views:\n  - type: table\n    name: Table\n", encoding="utf-8")
        state = self.compute()["state"]
        self.assertIn("home", state["views"])
        self.assertEqual(state["views_home"], "home")

    """What was said never becomes what was measured (PEP 0011 §2.5): claims feed their own column, nothing else."""

    def test_a_done_claim_on_every_track_changes_no_verdict(self) -> None:
        before = self.compute()
        day = self.work / "records" / H1 / "2026-10-09.jsonl"
        for n, tid in enumerate(sorted(tracks(before))):
            self.append(day, self.record(id=f"rec-planted-{n:02d}", ts="2026-10-09T18:30:00Z", type="claim", track=tid,
                                         kind="done", text="Everything is done and passing",
                                         target={"kind": "gate", "id": "gate.success_floor", "op": "passes"}))
        after = self.compute()
        self.assertEqual(verdicts(after), verdicts(before))
        claims = after["tracks"]["t-busy"]["claims"]
        self.assertEqual([c["check"] for c in claims if c["id"].startswith("rec-planted")], ["unchecked"])

    def test_the_contradicted_claim_reads_disagrees_and_the_track_stays_stale(self) -> None:
        claim = state.compute(context())["tracks"]["t-claim"]
        self.assertEqual({c["id"]: c["check"] for c in claim["claims"]}["rec-fixture-0004"], "disagrees")
        self.assertEqual(claim["summary"]["state"]["word"], "stale")


class FrozenFolderTest(unittest.TestCase):
    """A frozen folder is unknown, not flat (PEP 0011 §2.6): past the window, "improving" is null and says why."""

    def test_ten_days_on_the_headline_reads_no_measurement(self) -> None:
        later = tracks(state.compute(context(now=NOW + timedelta(days=10))))
        for tid in ("t-claim", "fixture-robotics"):
            with self.subTest(tid):
                improving = later[tid]["answer"]["improving"]
                self.assertIsNone(improving["word"])
                self.assertEqual(improving["why"], "no measurement in the last 7 d")
                self.assertIsNone(improving["from"])
                self.assertEqual(later[tid]["headline"]["value"], improving["to"], "the last value is still shown")

    def test_inside_the_window_it_reads_improving(self) -> None:
        self.assertEqual(tracks(state.compute(context()))["t-claim"]["answer"]["improving"]["word"], "improving")


class CatalogRewriteTest(Scratch):
    """The catalog's generated_at never counts as a producer write, and no file time is read (PEP 0011 §1, §2.2)."""

    def test_a_catalog_rewritten_now_and_touched_changes_nothing(self) -> None:
        before = self.compute()
        path = self.work / "producers" / "syn" / "kpi_catalog.json"
        catalog = json.loads(path.read_text(encoding="utf-8"))
        catalog["generated_at"] = "2026-10-09T18:59:00Z"
        path.write_text(json.dumps(catalog, indent=1), encoding="utf-8")
        for file in path.parent.iterdir():
            os.utime(file, (NOW.timestamp(), NOW.timestamp()))       # every mtime "now": never read
        after = self.compute()
        self.assertEqual(verdicts(after), verdicts(before))
        claim = tracks(after)["t-claim"]
        self.assertEqual(claim["state"]["word"], "stale")
        # the newest series point's own string, as the producer wrote it (polish round K-01; it is 16:33:06Z)
        self.assertEqual(claim["last_producer_write"], "2026-10-07T09:33:06-07:00")
        self.assertEqual(claim["answer"]["moving"]["word"], "still")


# ---------------------------------------------------------------- read mode, liveness, joins, records


class ReadModeTest(Scratch):
    def test_a_newer_type_is_counted_a_torn_line_skipped_an_unknown_major_named(self) -> None:
        day = self.home / "hosts" / H2 / "events" / H2 / "2026-10-09.jsonl"
        with day.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"schema": "vt-event/2", "id": "x" * 16, "ts": "2026-10-09T00:54:00Z", "host": H2,
                                     "src": "claude-code/log", "sid": "claude-code:x", "type": "beat"}) + "\n")
            handle.write('{"schema": "vt-event/1", "id": "torn')
        laptop = next(i for i in self.compute()["state"]["inputs"] if i["host"] == H2)
        self.assertIn("1 line of a type newer than this vt, skipped", laptop["problems"])
        self.assertTrue(any("vt-event/2 is a version this vt does not read" in p for p in laptop["problems"]))
        self.assertTrue(any("no newline" in p for p in laptop["problems"]))

    def test_a_line_filed_under_another_host_is_skipped(self) -> None:
        self.append(self.home / "events" / H1 / "2026-10-09.jsonl",
                    self.event(host=H2, id="foreign-line-0001", ts="2026-10-09T18:00:00Z", sid="claude-code:z",
                               type="session.start", agent="claude-code", kind="interactive"))
        ws = next(i for i in self.compute()["state"]["inputs"] if i["host"] == H1 and i["space"] == "home")
        self.assertTrue(any("in " + H1 + "'s folder" in p for p in ws["problems"]))

    def test_duplicates_are_read_once(self) -> None:
        day = self.home / "events" / H1 / "2026-10-09.jsonl"
        lines = day.read_text(encoding="utf-8")
        day.write_text(lines + lines, encoding="utf-8")
        self.assertEqual(state.bundle_files(self.compute())["state.json"],
                         state.bundle_files(state.compute(context(self.root, local=self.local)))["state.json"])
        self.assertEqual(verdicts(self.compute()), verdicts(state.compute(context())))


class WriterPinTest(Scratch):
    def test_notes_come_from_the_pinned_writer_only(self) -> None:
        result = self.compute(writers={"work": H2})
        self.assertEqual(sorted(tracks(result)), ["side-project"], "the laptop has no notes for work")
        self.assertTrue(any("the writer of work is " + H2 in p["what"] for p in result["state"]["problems"]))

    def test_a_peer_writers_notes_are_read_from_its_copy(self) -> None:
        shutil.copytree(self.work / "tracks", self.work / "hosts" / H2 / "tracks")
        shutil.rmtree(self.work / "tracks")
        result = self.compute(writers={"work": H2})
        self.assertIn("t-claim", tracks(result))
        self.assertEqual(result["tracks"]["t-claim"]["refs"]["note"], f"f/work/{H2}/tracks/t-claim.md")


class LiveTest(Scratch):
    def live(self, at: datetime, open_: list[str], unsure: list[str] | None = None, sees_all: bool = True) -> None:
        (self.local / "live.json").write_text(json.dumps({
            "schema": "vt-live/1", "ts": rules.fmt_ts(at), "ttl_s": 600, "host": H1, "host_name": "ws", "os": "linux",
            "vt": "0.4.0", "adapters": [{"name": "claude-code", "ok": True, "problem": None, "sees_all": sees_all,
                                         "open": open_, "unsure": unsure or []}]}), encoding="utf-8")

    def test_this_hosts_own_live_file_wins_over_the_synced_copy(self) -> None:
        self.live(NOW - timedelta(seconds=5), [])
        result = self.compute()
        ws = next(i for i in result["state"]["inputs"] if i["host"] == H1 and i["space"] == "home")
        self.assertEqual(ws["live_ts"], "2026-10-09T18:59:55Z")
        busy = result["tracks"]["t-busy"]["sessions"][0]
        self.assertEqual((busy["live"], busy["word"]), (False, "ended"))

    def test_a_dead_sessions_input_ask_closes_as_gone_a_question_stays(self) -> None:
        self.live(NOW - timedelta(seconds=5), [])
        result = tracks(self.compute())
        self.assertEqual(result["t-waiting"]["answer"]["waiting"]["count"], 0, "its input ask closed as gone")
        self.assertNotEqual(result["t-waiting"]["state"]["word"], "needs_you")
        self.assertEqual(result["t-openask"]["state"]["word"], "needs_you", "an unanswered question stays")

    def test_unsure_and_a_blind_adapter_read_null_never_false(self) -> None:
        sid = "claude-code:11111111-0000-4000-8000-000000000004"
        self.live(NOW - timedelta(seconds=5), [], unsure=[sid])
        self.assertIsNone(self.compute()["tracks"]["t-busy"]["sessions"][0]["live"])
        self.live(NOW - timedelta(seconds=5), [], sees_all=False)
        self.assertIsNone(self.compute()["tracks"]["t-busy"]["sessions"][0]["live"])

    def test_a_stale_live_file_reads_null(self) -> None:
        self.live(NOW - timedelta(hours=1), ["claude-code:11111111-0000-4000-8000-000000000004"])
        os.remove(self.home / "events" / H1 / "live.json")
        busy = self.compute()["tracks"]["t-busy"]["sessions"][0]
        self.assertEqual((busy["live"], busy["word"]), (None, "unknown"))

    def test_pending_lines_are_read_before_the_flush(self) -> None:
        sid = "claude-code:11111111-0000-4000-8000-000000000004"
        self.append(self.local / "pending.jsonl", self.event(id="pending-beat-0001", ts="2026-10-09T18:59:00Z", sid=sid,
                                                             type="beat", t0="2026-10-09T18:58:10Z",
                                                             t1="2026-10-09T18:58:40Z", n=2))
        busy = tracks(self.compute())["t-busy"]
        self.assertEqual(busy["answer"]["moving"]["last_activity"], "2026-10-09T18:58:40Z")


class JoinTest(Scratch):
    def test_a_human_bind_moves_an_other_session_onto_a_track(self) -> None:
        sid = "claude-code:22222222-0000-4000-8000-000000000002"           # the laptop's scratch session
        before = self.compute()
        self.assertEqual(before["state"]["other_sessions"], 1)
        self.append(self.local / "pending.jsonl", self.event(id="bind-scratch-0001", ts="2026-10-09T18:00:00Z", sid=sid,
                                                             type="bind", track="side-project", by="human"))
        after = self.compute()
        self.assertEqual(after["state"]["other_sessions"], 0)
        row = next(s for s in after["tracks"]["side-project"]["sessions"] if s["sid"] == sid)
        self.assertEqual(row["join"], {"by": "bind:human", "rule": "2026-10-09T18:00:00Z"})

    def test_subagents_are_never_other_sessions(self) -> None:
        """Found on a Mac 2026-10-25: other_sessions read 837 = 17 interactive + 827 subagent sids. A subagent is a
        part of its parent's work, so it is never counted as a session of its own, joined or not."""

        parent = "claude-code:22222222-0000-4000-8000-000000000002"          # the laptop's scratch session (an "other")
        before = self.compute()["state"]["other_sessions"]
        self.assertEqual(before, 1)
        lines = []
        for n in range(3):
            agent = f"{parent}/{n:016x}"
            lines += [self.event(id=f"sub-start-{n}", ts="2026-10-09T18:30:00Z", sid=agent, type="session.start",
                                 agent="claude-code", kind="subagent", parent=parent, cwd="/srv/unjoined", branch="HEAD"),
                      self.event(id=f"sub-beat-{n}", ts="2026-10-09T18:31:00Z", sid=agent, type="beat",
                                 t0="2026-10-09T18:30:10Z", t1="2026-10-09T18:30:50Z", n=2)]
        # a subagent whose parent is not in the data at all, and one that names no parent: still not a session
        orphan = "claude-code:44444444-0000-4000-8000-000000000001/00000000000000ff"
        lines += [self.event(id="sub-orphan-start", ts="2026-10-09T18:30:00Z", sid=orphan, type="session.start",
                             agent="claude-code", kind="subagent", parent=None, cwd="/srv/unjoined", branch="HEAD"),
                  self.event(id="sub-orphan-beat", ts="2026-10-09T18:31:00Z", sid=orphan, type="beat",
                             t0="2026-10-09T18:30:10Z", t1="2026-10-09T18:30:50Z", n=2)]
        self.append(self.local / "pending.jsonl", *lines)
        self.assertEqual(self.compute()["state"]["other_sessions"], before)

    def test_binds_carry_over_a_clear(self) -> None:
        old, new = "claude-code:33333333-0000-4000-8000-000000000001", "claude-code:33333333-0000-4000-8000-000000000002"
        self.append(self.local / "pending.jsonl",
                    self.event(id="clear-start-0001", ts="2026-10-09T18:00:00Z", sid=old, type="session.start",
                               agent="claude-code", kind="interactive", cwd="/srv/x", branch="main"),
                    self.event(id="clear-bind-0001", ts="2026-10-09T18:01:00Z", sid=old, type="bind", track="t-busy",
                               by="env"),
                    self.event(id="clear-start-0002", ts="2026-10-09T18:10:00Z", sid=new, type="session.start",
                               agent="claude-code", kind="interactive", cwd="/srv/x", branch="main", prev=old))
        joined = {s["sid"]: s["join"]["by"] for s in self.compute()["tracks"]["t-busy"]["sessions"]}
        self.assertEqual((joined.get(old), joined.get(new)), ("bind:env", "bind:env"))

    def test_a_bind_older_than_the_window_still_carries_over(self) -> None:
        old, new = "claude-code:33333333-0000-4000-8000-000000000003", "claude-code:33333333-0000-4000-8000-000000000004"
        self.append(self.local / "pending.jsonl",
                    self.event(id="old-start-0001", ts="2026-09-29T18:00:00Z", sid=old, type="session.start",
                               agent="claude-code", kind="interactive", cwd="/srv/x", branch="main"),
                    self.event(id="old-bind-0001", ts="2026-09-29T18:01:00Z", sid=old, type="bind", track="t-busy",
                               by="human"),
                    self.event(id="new-start-0001", ts="2026-10-09T18:10:00Z", sid=new, type="session.start",
                               agent="claude-code", kind="interactive", cwd="/srv/x", branch="main", prev=old))
        joined = {s["sid"]: s["join"]["by"] for s in self.compute()["tracks"]["t-busy"]["sessions"]}
        self.assertEqual(joined.get(new), "bind:human")
        self.assertNotIn(old, joined, "the old session itself is history, not a row")

    def test_the_lane_subagent_joins_by_its_own_branch(self) -> None:
        stale = state.compute(context())["tracks"]["t-stale"]["sessions"]
        sub = next(s for s in stale if s["kind"] == "subagent")
        self.assertEqual(sub["join"], {"by": "branch", "rule": "claude/t-stale-*"})


class RecordsTest(Scratch):
    def test_records_are_read_across_spaces(self) -> None:
        self.append(self.home / "records" / H1 / "2026-10-09.jsonl",
                    self.record(id="rec-home-0001", ts="2026-10-09T18:10:00Z", type="memory", track="t-claim",
                                kind="gotcha", text="The fixture bench is cut at 03:00 PDT"))
        memory = {m["id"] for m in self.compute()["tracks"]["t-claim"]["memory"]}
        self.assertIn("rec-home-0001", memory)

    def test_an_agents_answer_counts_and_says_it_was_an_agents(self) -> None:
        # PEP 0011 §16 (Zach, 2026-10-26: "Agents should be able to do everything a human can do")
        self.append(self.work / "records" / H1 / "2026-10-09.jsonl",
                    self.record(id="rec-agent-answer", ts="2026-10-09T18:10:00Z", type="answer", track="t-needs",
                                by={"person": CONTEXT["person"], "agent": "claude-code", "via": "cli"},
                                of={"kind": "need", "track": "t-needs", "id": "n-nodefault"}, choice="recommended"))
        result = self.compute()
        rows = {n["target"]: n for n in result["tracks"]["t-needs"]["needs"]}
        self.assertEqual(rows["need:t-needs/n-nodefault"]["group"], "answered")
        self.assertEqual(rows["need:t-needs/n-nodefault"]["answer"]["record"], "rec-agent-answer")
        self.assertFalse(any("made by an agent" in p["what"] for p in result["state"]["problems"]), "never flagged")
        said = [e for e in result["tracks"]["t-needs"]["timeline"] if e["kind"] == "answer"]
        self.assertTrue(any(e["text"].endswith("· by claude-code") for e in said), said)

    def test_an_ack_dismisses_a_need(self) -> None:
        self.append(self.work / "records" / H1 / "2026-10-09.jsonl",
                    self.record(id="rec-ack-0001", ts="2026-10-09T18:10:00Z", type="ack", track="t-needs",
                                of={"kind": "need", "track": "t-needs", "id": "n-waiting"}))
        self.assertEqual(tracks(self.compute())["t-needs"]["answer"]["waiting"]["count"], 2)

    def test_an_agents_edit_is_never_a_proposal(self) -> None:
        # PEP 0011 §16: the writer applies an agent's edit as a person's; vt state shows who made it, nothing pending
        result = self.compute()
        self.assertEqual(tracks(result)["t-needs"]["destination"]["status"], "unset")
        self.assertNotIn("proposals", result["tracks"]["t-needs"]["destination"])
        edit = next(e for e in result["tracks"]["t-needs"]["timeline"] if e["kind"] == "edit")
        self.assertEqual(edit["text"], 'vibe-goal → "Every need group shows once" · by claude-code')


class DestinationTest(Scratch):
    def edit_note(self, tid: str, **keys) -> None:
        path = self.work / "tracks" / f"{tid}.md"
        text = path.read_text(encoding="utf-8")
        head, body = text.split("\n---\n", 1)
        for key, value in keys.items():
            head += f"\n{key}: {json.dumps(value)}"
        path.write_text(head + "\n---\n" + body, encoding="utf-8")

    def test_a_reached_destination_raises_a_core_need(self) -> None:
        self.edit_note("t-claim", **{"vibe-done-when": ["kpi:sppm >= 1"]})
        result = self.compute()
        claim = tracks(result)["t-claim"]
        self.assertEqual(claim["destination"]["status"], "reached")
        self.assertEqual(claim["state"]["word"], "needs_you")
        core = [n for n in result["tracks"]["t-claim"]["needs"] if n["source"] == "core"]
        self.assertEqual([n["target"] for n in core], ["need:t-claim/destination-reached"])

    def test_the_due_date_is_inherited_from_a_named_descendant(self) -> None:
        self.edit_note("t-claim", **{"vibe-target": "2026-10-22"})
        self.edit_note("fixture-robotics", **{})
        result = tracks(self.compute())
        self.assertEqual(result["t-claim"]["destination"]["due"], "2026-10-22")
        self.assertEqual(result["fixture-robotics"]["destination"]["due"], "2026-10-22",
                         "fixture-robotics's done-when reads gate:… in t-claim")


class HostLocalRefsTest(Scratch):
    """PEP 0011 contract B (fix round C-02): a host-local root is served by a key of its realpath, never by its path."""

    ABS = re.compile(r"^f/local/(home|Users|[A-Za-z]:|~|/)")

    def setUp(self) -> None:
        super().setUp()
        self.bench = self.root / "elsewhere" / "bench"
        self.bench.mkdir(parents=True)
        for name in ("kpi_catalog.json", "kpi_series.jsonl"):
            shutil.copy(self.work / "producers" / "syn" / name, self.bench / name)
        self.readme = self.root / "elsewhere" / "README.md"
        self.readme.write_text("# a readme on this machine only\n", encoding="utf-8")
        (self.root / "elsewhere" / "reports").mkdir()
        for name in ("a.html", "b.html"):
            (self.root / "elsewhere" / "reports" / name).write_text("<p>report</p>\n", encoding="utf-8")
        DestinationTest.edit_note(self, "t-busy", **{
            "vibe-kpi": [{"local": str(self.bench)}], "vibe-readme": {"local": str(self.readme)},
            "vibe-tabs": [{"title": "Matrix", "path": {"local": str(self.readme)}},
                          {"title": "Gone", "path": {"local": str(self.root / "elsewhere" / "missing.html")}}],
            "vibe-reports": [{"local": str(self.root / "elsewhere" / "reports" / "*.html")}]})

    def strings(self, value):
        if isinstance(value, dict):
            for item in value.values():
                yield from self.strings(item)
        elif isinstance(value, list):
            for item in value:
                yield from self.strings(item)
        elif isinstance(value, str):
            yield value

    def test_refs_are_keys_never_paths(self) -> None:
        result = self.compute()
        refs = result["tracks"]["t-busy"]["refs"]
        bench_key, readme_key = state.local_key(self.bench), state.local_key(self.readme)
        self.assertRegex(bench_key, r"^[0-9a-f]{16}$")
        self.assertEqual(refs["kpi"][0]["catalog"], f"f/local/{bench_key}/kpi_catalog.json")
        self.assertEqual(refs["kpi"][0]["series"], f"f/local/{bench_key}/kpi_series.jsonl")
        self.assertTrue(refs["kpi"][0]["local_only"])
        self.assertEqual(refs["readme"], f"f/local/{readme_key}")
        self.assertEqual(refs["tabs"], [{"title": "Matrix", "ref": f"f/local/{readme_key}"}], "a missing tab: no ref")
        self.assertEqual(len(refs["reports"]), 2)
        problems = [p["what"] for p in result["tracks"]["t-busy"]["problems"]]
        self.assertTrue(any("missing.html" in p and "not on this host" in p for p in problems), problems)
        for rel, text in state.bundle_files(result).items():
            for value in self.strings(json.loads(text)):
                with self.subTest(rel=rel, value=value[:60]):
                    self.assertIsNone(self.ABS.match(value))
        for doc in [result["state"], *result["tracks"].values()]:
            self.assertEqual(schema.validator("vt-state-track-1" if doc["schema"] == "vt-state-track/1"
                                              else "vt-state-1").errors(doc), [])

    def test_local_roots_maps_each_key_to_its_realpath(self) -> None:
        roots = state.local_roots(context(self.root, local=self.local))
        bench, readme = roots[state.local_key(self.bench)], roots[state.local_key(self.readme)]
        self.assertEqual((bench.path, bench.kind, bench.tracks), (Path(os.path.realpath(self.bench)), "dir", ("t-busy",)))
        self.assertEqual((readme.path, readme.kind), (Path(os.path.realpath(self.readme)), "file"))
        reports = sorted(r.path.name for r in roots.values() if r.path.suffix == ".html")
        self.assertEqual(reports, ["a.html", "b.html"], "each matched report is a FILE root; the glob never is")
        self.assertEqual(len(roots), 4)
        self.assertEqual({r.key for r in roots.values()}, set(roots))

    def test_an_export_carries_no_host_local_ref(self) -> None:
        from vibetracks.core import export  # noqa: PLC0415

        ctx = context(self.root, local=self.local)
        built = export.build(ctx, export.find_share(export.load_shares(ctx)[0], "me"))
        self.assertEqual(built.findings, [])
        self.assertIn("tracks/t-busy.json", built.files)
        for path, data in built.files.items():
            with self.subTest(path):
                self.assertNotIn(b"f/local/", data)
        doc = json.loads(built.files["tracks/t-busy.json"])
        self.assertNotIn("readme", doc["refs"])
        self.assertTrue(doc["kpis"])
        self.assertFalse([k for k in doc["kpis"] if "folder" in k], "a host-local folder's label is its path: it goes")
        self.assertIn("5 host-local refs left out (on ws only)", built.notes)

    def test_the_leak_scan_refuses_a_host_local_ref(self) -> None:
        from vibetracks.core import export  # noqa: PLC0415

        ctx = context(self.root, local=self.local)
        built = export.build(ctx, export.find_share(export.load_shares(ctx)[0], "me"))
        built.files["tracks/t-busy.json"] = built.files["tracks/t-busy.json"].replace(
            b'"timeline": [', b'"timeline": [{"ts": "2026-10-09T18:00:00Z", "kind": "kpi", "text": "f/local/0123"},', 1)
        kinds = {f["kind"] for f in export.scan(built, export.Secrets())}
        self.assertIn("host-local ref", kinds)

    def test_a_space_named_local_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as name, mock.patch.dict(os.environ, {"VT_HOME": name}):
            Path(name, "config.toml").write_text(f'[spaces.local]\npath = "{self.work.as_posix()}"\n', encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                code, report, _ = check.run([str(self.work), "--now", CONTEXT["now"]])
            self.assertEqual(code, 1)
            self.assertTrue(any(p.where == "config.toml [spaces.local]" for p in report.problems))
        from vibetracks.core import config as cfg  # noqa: PLC0415

        with self.assertRaises(cfg.ConfigError):
            cfg.Config(Path("x"), {}, [], False).set_space("local", self.work, None)


class KpiRowTest(Scratch):
    """PEP 0011 contract D, core side (fix round C-09): a row says how many runs its latest point was computed from,
    apart from n (its sample size), which role counts, and the headline its format."""

    def test_runs_is_the_run_ids_never_n(self) -> None:
        sppm = next(k for k in state.compute(context())["tracks"]["t-claim"]["kpis"] if k["id"] == "sppm")
        self.assertEqual((sppm["latest"]["n"], sppm["latest"]["runs"]), (30, 3))
        self.assertIn("headline_role", sppm)

    def test_a_point_naming_no_runs_reads_null_and_the_format_and_role_travel(self) -> None:
        path = self.work / "producers" / "syn" / "kpi_catalog.json"
        catalog = json.loads(path.read_text(encoding="utf-8"))
        catalog["kpis"][0].update(format="percent", headline_role="champion")
        path.write_text(json.dumps(catalog), encoding="utf-8")
        series = self.work / "producers" / "syn" / "kpi_series.jsonl"
        self.append(series, {"schema": "vt-kpi-point/1", "kpi": catalog["kpis"][0]["id"], "t": "2026-10-09T18:00:00Z",
                             "value": 15.0, "n": 12, "status": "measured", "labels": {"role": "champion"}})
        result = self.compute()
        row = next(k for k in result["tracks"]["t-claim"]["kpis"] if k["id"] == catalog["kpis"][0]["id"])
        self.assertEqual((row["latest"]["n"], row["latest"]["runs"], row["headline_role"]), (12, None, "champion"))
        self.assertEqual(tracks(result)["t-claim"]["headline"]["format"], "percent")
        self.assertEqual(tracks(result)["fixture-robotics"]["headline"]["format"], "percent", "read ` in t-claim`")
        self.assertEqual(schema.validator("vt-state-track-1").errors(result["tracks"]["t-claim"]), [])


class SpecBlockTest(Scratch):
    """PEP 0011 contract C (fix round C-03): test results reach the page. Counted numbers come only from each suite's
    latest release run; lane runs are shown apart, never counted; no release run reads null, never 0."""

    def run_line(self, run_id: str, t: str, suite: str, channel: str, sha: str, passed: int, failed: int,
                 skipped: int = 0, items: str | None = None) -> dict:
        line = {"schema": "vt-run/1", "run_id": run_id, "t": t,
                "facets": {"suite": suite, "channel": channel, "sha": sha, "dirty": channel != "release",
                           "branch": "main" if channel == "release" else "vt/t-claim-x"},
                "metrics": {"run": passed + failed, "passed": passed, "failed": failed, "skipped": skipped}}
        if items:
            line["items"] = {"path": items, "schema": "vt-spec-check/1", "n": passed + failed}
        return line

    def declare(self, **spec) -> Path:
        DestinationTest.edit_note(self, "t-claim", **{"vibe-spec": {"repo": "github.com/example/robot", "branch": "main",
                                                                   "suites": {"unit": {"runner": "pytest", "start": "t"}},
                                                                   **spec}})
        folder = self.work / "producers" / f"spec-{spec.get('slug', 't-claim').lower()}"
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def test_release_runs_count_lane_runs_show_apart(self) -> None:
        # round 3: only the suites the note declares count, so the note declares both suites these runs name
        folder = self.declare(suites={"unit": {"runner": "pytest", "start": "t"}, "e2e": {"runner": "pytest", "start": "e2e"}})
        self.append(folder / "runs_table.jsonl",
                    self.run_line("r-old", "2026-10-08T09:00:00Z", "unit", "release", "aaa0000", 5, 5),
                    self.run_line("r-unit", "2026-10-08T10:00:00-07:00", "unit", "release", "aaa1111", 10, 1, 2,
                                  items="items/r-unit.jsonl"),
                    self.run_line("l-e2e-old", "2026-10-08T12:00:00Z", "e2e", "lane", "ddd", 1, 0),
                    self.run_line("r-e2e", "2026-10-08T18:00:00Z", "e2e", "release", "bbb2222", 3, 0),
                    self.run_line("l-unit", "2026-10-09T10:00:00Z", "unit", "lane", "ccc3333", 12, 0))
        self.append(folder / "items" / "r-unit.jsonl",
                    {"schema": "vt-spec-check/1", "item_id": "unit:t/test_a.py::test_ok", "title": "test_ok",
                     "success": True, "purposes": {}},
                    {"schema": "vt-spec-check/1", "item_id": "unit:t/test_a.py::test_gate", "title": "test_gate",
                     "success": False, "purposes": {"F-1": "the gate holds at 1.0"}})
        doc = self.compute()["tracks"]["t-claim"]
        spec = doc["spec"]
        self.assertEqual({k: spec[k] for k in ("pass", "fail", "notrun", "sha", "branch", "t", "lane_runs")},
                         {"pass": 13, "fail": 1, "notrun": 2, "sha": "bbb2222", "branch": "main",
                          "t": "2026-10-08T18:00:00Z", "lane_runs": 1})
        self.assertEqual(spec["lane"], {"pass": 13, "fail": 0, "notrun": 0, "sha": "ccc3333", "t": "2026-10-09T10:00:00Z"})
        self.assertEqual(spec["failing"], [{"id": "unit:t/test_a.py::test_gate", "title": "test_gate",
                                            "purpose": "the gate holds at 1.0"}])
        self.assertIsNone(spec["notests"], "no tree.json: not measured")
        self.assertNotIn("tree", spec)
        self.assertEqual(schema.validator("vt-state-track-1").errors(doc), [])
        if Oracle is not None:
            self.assertEqual([e.message for e in Oracle(schema.load("vt-state-track-1")).iter_errors(doc)], [])
        text, _ = brief_render(doc)
        self.assertIn("tests: 13 pass · 1 fail · 2 not run · at bbb2222", text)
        self.assertIn("unit:t/test_a.py::test_gate", text)

    def test_no_release_run_reads_not_measured_never_zero(self) -> None:
        folder = self.declare(slug="Claim")
        self.append(folder / "runs_table.jsonl",
                    self.run_line("l-1", "2026-10-09T10:00:00Z", "unit", "lane", "ccc", 4, 1),
                    self.run_line("l-2", "2026-10-09T11:00:00Z", "unit", "lane", "ddd", 5, 0))
        (folder / "tree.json").write_text(json.dumps({"schema": "vt-spec-tree/1", "counts": {
            "features": 7, "features_with_checks": 4}}), encoding="utf-8")
        doc = self.compute()["tracks"]["t-claim"]
        spec = doc["spec"]
        self.assertEqual([spec[k] for k in ("pass", "fail", "notrun", "sha", "t")], [None] * 5)
        self.assertNotIn("failing", spec)
        self.assertEqual((spec["lane_runs"], spec["lane"]["pass"], spec["lane"]["sha"]), (2, 5, "ddd"))
        self.assertEqual(spec["tree"], "f/work/self/producers/spec-claim/tree.json")
        self.assertEqual(spec["notests"], 3)
        self.assertEqual(schema.validator("vt-state-track-1").errors(doc), [])
        text, _ = brief_render(doc)
        self.assertIn("tests: not measured (no release run on main yet", text)

    def test_a_peers_copy_counts_and_no_vibe_spec_is_null(self) -> None:
        self.declare(suites={"unit": {"runner": "pytest", "start": "t"}, "gui": {"runner": "pytest", "start": "gui"}})
        peer = self.work / "hosts" / H2 / "producers" / "spec-t-claim"
        self.append(peer / "runs_table.jsonl", self.run_line("r-laptop", "2026-10-09T08:00:00Z", "gui", "release",
                                                             "eee", 2, 0))
        result = self.compute()
        self.assertEqual((result["tracks"]["t-claim"]["spec"]["pass"], result["tracks"]["t-claim"]["spec"]["sha"]),
                         (2, "eee"))
        self.assertIsNone(result["tracks"]["t-busy"]["spec"], "spec is null only when the note declares no vibe-spec")


def brief_render(doc: dict) -> tuple[str, dict]:
    from vibetracks.core import brief  # noqa: PLC0415

    return brief.render(doc, computed={"at": CONTEXT["now"], "on": "ws", "source": "test"}, note={}, owner="o")


class CommandTest(unittest.TestCase):
    def test_vt_state_json_prints_state_and_out_writes_only_changes(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            config = root / "config.toml"
            lines = [f'person = "{CONTEXT["person"]}"', f'home = "{CONTEXT["home_space"]}"']
            for space, value in sorted(CONTEXT["spaces"].items()):
                lines += [f"[spaces.{space}]", f'path = "{(FIXTURES / value["path"]).as_posix()}"',
                          f'writer = "{value["writer"]}"']
            config.write_text("\n".join(lines) + "\n", encoding="utf-8")
            hosts = root / "home" / ".folder-sync"
            hosts.mkdir(parents=True)
            (hosts / "host.json").write_text(json.dumps({"schema": "folder-sync-host/1", "id": H1, "name": "ws"}),
                                             encoding="utf-8")
            # WHY USERPROFILE too: Path.home() reads it on Windows and ignores HOME
            fake_home = mock.patch.dict(os.environ, {"HOME": str(root / "home"), "USERPROFILE": str(root / "home")})
            fake_home.start()
            try:
                out, err = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    code = state.main(["--json", "--config", str(config), "--now", CONTEXT["now"]])
                self.assertEqual(code, 0, err.getvalue())
                self.assertEqual(json.loads(out.getvalue())["schema"], "vt-state/1")
                bundle = root / "bundle"
                with redirect_stderr(io.StringIO()):
                    state.main(["--config", str(config), "--now", CONTEXT["now"], "--out", str(bundle)])
                first = {p: p.stat().st_mtime_ns for p in bundle.rglob("*.json")}
                self.assertEqual(len(first), 15)
                with redirect_stderr(io.StringIO()):
                    state.main(["--config", str(config), "--now", CONTEXT["now"], "--out", str(bundle)])
                self.assertEqual({p: p.stat().st_mtime_ns for p in bundle.rglob("*.json")}, first,
                                 "unchanged content: no file rewritten")
            finally:
                fake_home.stop()


if __name__ == "__main__":
    unittest.main()
