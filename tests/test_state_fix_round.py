"""The fix round's core_state acceptance tests (C-04 … C-17), each written red first against the barrier head
(claude/vibetracks-contracts f4ea556), then green. The items already landed on this lane keep their tests where they
were built (tests/test_state.py, tests/test_core_spaces.py, tests/test_export.py).

    python3 -m pytest -q tests/test_state_fix_round.py          (from the repo root)

Every test runs on a scratch copy of fixtures/spaces (tests/test_state.py's Scratch) or a throwaway machine; nothing
here reads this machine's real spaces, config or temp spool.
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from vibetracks.core import check, rules, schema, state

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_core_brief import _machine  # noqa: E402
import test_state  # noqa: E402
from test_state import CONTEXT, GOLDEN, H1, NOW, Scratch, context, tracks  # noqa: E402

edit_note = test_state.DestinationTest.edit_note      # a helper; importing the class would collect its tests twice

REPO = Path(__file__).resolve().parents[1]
#: an age in a why: "16.1 d ago", "2 h 25 min ago", "50 min ago" (the regex the triage names)
AGE = re.compile(r"\d+(\.\d+)? (s|min|h|d)( \d+ min)? ago")


def whys(value, path: str = ""):
    """Every (path, text) whose key is ``why``, anywhere in a document."""

    if isinstance(value, dict):
        for key, item in value.items():
            if key == "why" and isinstance(item, str):
                yield f"{path}.{key}", item
            else:
                yield from whys(item, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from whys(item, f"{path}[{index}]")


def valid(result: dict) -> list[str]:
    out = [f"state: {e}" for e in schema.validator("vt-state-1").errors(result["state"])]
    for tid, doc in result["tracks"].items():
        out += [f"{tid}: {e}" for e in schema.validator("vt-state-track-1").errors(doc)]
    return out


# ---------------------------------------------------------------- C-04: no relative age in a state file


class NoAgeInStateFilesTest(Scratch):
    def test_no_why_holds_a_relative_age(self) -> None:
        docs = [("state.json", json.loads((GOLDEN / "state.json").read_text(encoding="utf-8")))]
        docs += [(p.name, json.loads(p.read_text(encoding="utf-8"))) for p in sorted((GOLDEN / "tracks").glob("*.json"))]
        found = [(name, where, text) for name, doc in docs for where, text in whys(doc) if AGE.search(text)]
        self.assertEqual(found, [])
        self.assertGreater(sum(1 for _n, doc in docs for _w in whys(doc)), 50, "the ruler reads the whys")

    def test_two_passes_a_minute_apart_write_the_same_bytes(self) -> None:
        # 21:00Z and 21:01Z on the fixture's day: past every 15-min gap and the live file's ttl at both, and no beat,
        # write or ask sits on a 24 h or 7 d edge between them, so nothing measured differs (contract E's test)
        first = state.bundle_files(self.compute(now=NOW + timedelta(hours=2)))
        second = state.bundle_files(self.compute(now=NOW + timedelta(hours=2, minutes=1)))
        differ = sorted(rel for rel in first if rel != "bundle.json" and first[rel] != second[rel])
        self.assertEqual(differ, [])
        self.assertNotEqual(first["bundle.json"], second["bundle.json"], "bundle.json carries the compute time")


# ---------------------------------------------------------------- C-05: every why names its declared parameter


class WhysNameTheirParameterTest(Scratch):
    def test_stale_recent_and_idle_name_the_stall_rule(self) -> None:
        summaries = json.loads((GOLDEN / "state.json").read_text(encoding="utf-8"))["tracks"]
        named = [(t["id"], t["state"]["rule"], t["state"]["why"]) for t in summaries
                 if t["state"]["rule"] in ("idle", "recent", "stale")]
        self.assertGreaterEqual({rule for _t, rule, _w in named}, {"idle", "recent", "stale"})
        for tid, rule, why in named:
            with self.subTest(tid):
                self.assertIn("vibe-stall-hours", why)
                if rule != "stale" or "observed" not in why:
                    self.assertRegex(why, r"\((agent time|a producer write|a test run)")
                if rule in ("idle", "recent"):
                    self.assertIn("15-min gap", why)

    def test_a_declared_headline_role_no_point_has_is_named(self) -> None:
        path = self.work / "producers" / "syn" / "kpi_catalog.json"
        catalog = json.loads(path.read_text(encoding="utf-8"))
        catalog["kpis"][0]["headline_role"] = "release"           # sppm: no point carries labels.role release
        path.write_text(json.dumps(catalog), encoding="utf-8")
        claim = tracks(self.compute())["t-claim"]
        why = claim["answer"]["improving"]["why"]
        self.assertTrue(why.startswith("no release measurement yet (headline_role release; "), why)
        self.assertRegex(why, r"; \d+ other points? not counted\)$")
        self.assertIsNone(claim["answer"]["improving"]["word"])


# ---------------------------------------------------------------- C-06: worked_daily by calendar day in Context.tz


class CalendarDayTest(Scratch):
    SID = "claude-code:44444444-0000-4000-8000-000000000001"

    def beats(self) -> None:
        start = datetime(2026, 10, 21, 2, 0, tzinfo=timezone.utc)           # 19:00-20:00 PDT on Tue Oct 20
        lines = [self.event(id="tz-start-000001", ts=rules.fmt_ts(start), sid=self.SID, type="session.start",
                            agent="claude-code", kind="interactive", cwd="/srv/tz", branch="claude/t-busy-tz")]
        for minute in range(60):
            t0 = start + timedelta(minutes=minute)
            lines.append(self.event(id=f"tz-beat-{minute:06d}", ts=rules.fmt_ts(t0 + timedelta(minutes=1)), sid=self.SID,
                                    type="beat", t0=rules.fmt_ts(t0), t1=rules.fmt_ts(t0 + timedelta(minutes=1)), n=1))
        self.append(self.home / "events" / H1 / "2026-10-21.jsonl", *lines)

    def compute_in(self, tz: str) -> dict:
        ctx = context(self.root, local=self.local, now=datetime(2026, 10, 21, 12, 0, tzinfo=timezone.utc))
        ctx.tz = tz
        return state.compute(ctx)

    def test_an_evening_in_vancouver_is_that_days_work(self) -> None:
        self.beats()
        result = self.compute_in("America/Vancouver")
        days = {d["date"]: d["s"] for d in result["tracks"]["t-busy"]["worked_daily"]}
        self.assertEqual((days.get("2026-10-20"), days.get("2026-10-21")), (3600, 0))
        self.assertEqual(sorted(days)[0], "2026-10-15", "seven local days, ending today in the zone")
        self.assertEqual(result["state"]["generated_on"]["tz"], "America/Vancouver")
        self.assertEqual(valid(result), [])

    def test_fixtures_pin_utc(self) -> None:
        self.beats()
        result = self.compute_in("UTC")
        days = {d["date"]: d["s"] for d in result["tracks"]["t-busy"]["worked_daily"]}
        self.assertEqual((days.get("2026-10-20"), days.get("2026-10-21")), (0, 3600))
        self.assertEqual(json.loads((GOLDEN / "state.json").read_text())["generated_on"]["tz"], "UTC")


# ---------------------------------------------------------------- C-07: nothing ingested reads null, never 0


class NotIngestedTest(Scratch):
    def drop_events(self) -> None:
        for events in [self.home / "events", *(self.home / "hosts").glob("*/events")]:
            shutil.rmtree(events)

    def test_no_event_folder_reads_not_observed(self) -> None:
        self.drop_events()
        shutil.rmtree(self.work / "records")
        result = self.compute()
        self.assertEqual(result["state"]["inputs"], [])
        self.assertEqual(valid(result), [])
        for tid, summary in tracks(result).items():
            with self.subTest(tid):
                moving = summary["answer"]["moving"]
                self.assertIsNone(moving["worked_s_24h"])
                self.assertIsNone(moving["worked_s_7d"])
                self.assertIsNone(summary["sessions"]["total_7d"])
                self.assertEqual(result["tracks"][tid]["worked_daily"], [])
                if summary["state"]["word"] != "paused":
                    self.assertIn("no agent events ingested on this machine yet", moving["why"])
        needs = tracks(result)["t-needs"]["answer"]["moving"]
        self.assertEqual(needs["word"], "moving", "a producer write is still observed")
        self.assertIsNone(tracks(result)["t-busy"]["answer"]["moving"]["word"], "join rules alone observe nothing")

    def test_records_alone_are_not_agent_events(self) -> None:
        self.drop_events()
        result = self.compute()
        self.assertTrue(result["state"]["inputs"], "the work space's records are read")
        self.assertIsNone(tracks(result)["t-claim"]["answer"]["moving"]["worked_s_7d"])

    def test_with_events_the_worked_numbers_stay_integers(self) -> None:
        golden = tracks({"state": json.loads((GOLDEN / "state.json").read_text(encoding="utf-8"))})
        self.assertIsInstance(golden["t-busy"]["answer"]["moving"]["worked_s_24h"], int)
        self.assertIsInstance(golden["t-busy"]["sessions"]["total_7d"], int)


# ---------------------------------------------------------------- C-08: session parent, worked 7 d; subtree rollup


class SubtreeTest(Scratch):
    def test_a_subagent_row_names_its_parent_and_its_week(self) -> None:
        doc = json.loads((GOLDEN / "tracks" / "t-subagent.json").read_text(encoding="utf-8"))
        rows = {s["sid"]: s for s in doc["sessions"]}
        subagents = [s for s in rows.values() if s["kind"] == "subagent"]
        self.assertTrue(subagents)
        for row in subagents:
            self.assertIn(row["parent"], rows, "the parent is a session of the same track here")
            self.assertIsInstance(row["worked_s_7d"], int)
        self.assertTrue(all("parent" in s and "worked_s_7d" in s for s in rows.values()))

    def test_the_rollup_covers_the_subtree(self) -> None:
        result = self.compute()
        project = tracks(result)["fixture-robotics"]
        rollup = project["rollup"]
        members, todo = [], ["fixture-robotics"]
        while todo:                                             # the whole subtree, the project itself included
            members.append(todo.pop(0))
            todo += tracks(result)[members[-1]]["children"]
        self.assertGreater(len(members), 3)
        self.assertEqual(rollup["waiting"]["count"], sum(tracks(result)[m]["answer"]["waiting"]["count"] for m in members))
        self.assertEqual(rollup["waiting"]["blocking"],
                         sum(tracks(result)[m]["answer"]["waiting"]["blocking"] for m in members))
        self.assertGreaterEqual(rollup["worked_s_7d"], project["answer"]["moving"]["worked_s_7d"])
        self.assertLessEqual(rollup["worked_s_7d"],
                             sum(tracks(result)[m]["answer"]["moving"]["worked_s_7d"] or 0 for m in members),
                             "one union, so overlapping agents count once")
        self.assertEqual(rollup["live"], sum(tracks(result)[m]["sessions"]["live"] for m in members))
        self.assertEqual(rollup["last_activity"], max(tracks(result)[m]["answer"]["moving"]["last_activity"]
                                                      for m in members if tracks(result)[m]["answer"]["moving"]["last_activity"]))
        self.assertEqual(valid(result), [])

    def test_a_projects_stale_reads_its_subtree(self) -> None:
        later = NOW + timedelta(hours=30)                       # every session in the fixtures is older than 24 h
        edit_note(self, "fixture-robotics", **{"vibe-stall-hours": 24})
        self.append(self.work / "producers" / "needs-loop" / "needs.jsonl",
                    {"schema": "vt-need/1", "id": "n-later", "t": rules.fmt_ts(later - timedelta(hours=2)),
                     "ask": "A later ask", "created": rules.fmt_ts(later - timedelta(hours=2)), "default": {"text": "x"},
                     "closed": rules.fmt_ts(later - timedelta(hours=2))})
        result = tracks(self.compute(now=later))
        project = result["fixture-robotics"]
        self.assertEqual(result["t-needs"]["state"]["word"], "needs_you")
        self.assertNotEqual(project["state"]["word"], "stale", project["state"])
        self.assertIn("a producer write in t-needs", project["state"]["why"])
        self.assertNotEqual(project["rollup"]["word"], "stale")
        self.assertEqual(project["rollup"]["last_activity"], rules.fmt_ts(later - timedelta(hours=2)))


# ---------------------------------------------------------------- C-10: a gate entry only when its verdict changes


class GateTimelineTest(Scratch):
    GATES = 20

    def setUp(self) -> None:
        super().setUp()
        folder = self.work / "producers" / "gates"
        folder.mkdir()
        catalog = {"schema": "vt-kpi-catalog/1", "kpis": [{"id": "score", "title": "Score", "unit": "", "direction":
                                                           "higher", "level": 0}],
                   "gates": [{"id": f"g{n:02d}", "title": f"Check {n}"} for n in range(1, self.GATES + 1)]}
        (folder / "kpi_catalog.json").write_text(json.dumps(catalog), encoding="utf-8")
        times = ["2026-10-08T10:00:00Z", "2026-10-08T14:00:00Z", "2026-10-09T10:00:00Z"]
        lines = []
        for index, t in enumerate(times):
            lines.append({"schema": "vt-kpi-point/1", "kpi": "score", "t": t, "value": 10.0 + index, "status": "measured"})
            for n in range(1, self.GATES + 1):
                verdict = not (n == 1 and index == 2)               # g01 flips to fail on the last run
                lines.append({"schema": "vt-kpi-point/1", "kpi": f"g{n:02d}", "t": t, "pass": verdict})
        self.append(folder / "kpi_series.jsonl", *lines)
        edit_note(self, "t-busy", **{"vibe-kpi": ["producers/gates"]})

    def test_one_entry_per_change_and_a_fold_past_eight(self) -> None:
        timeline = self.compute()["tracks"]["t-busy"]["timeline"]
        gates = [(e["ts"], e["text"]) for e in timeline if e["kind"] == "gate"]
        self.assertEqual(gates, [("2026-10-09T10:00:00Z", "g01 fail"),
                                 ("2026-10-08T10:00:00Z", f"{self.GATES} gates evaluated: {self.GATES} pass, 0 fail")])
        self.assertEqual(sum(1 for e in timeline if e["kind"] == "kpi"), 3, "every KPI move stays")


# ---------------------------------------------------------------- C-11: improving from a base of 0


class ImprovingFromZeroTest(unittest.TestCase):
    T0, T1 = "2026-10-08T10:00:00Z", "2026-10-09T10:00:00Z"

    def change(self, a: float, b: float, direction: str | None) -> dict:
        points = [{"t": self.T0, "value": a}, {"t": self.T1, "value": b}]
        return rules.improving(points, rules.parse_ts("2026-10-09T12:00:00Z"), direction)

    def test_the_sign_of_the_change_from_zero(self) -> None:
        up = self.change(0, 0.1320754716981132, "higher")
        self.assertEqual(up["word"], "improving")
        self.assertNotRegex(up["why"], r"\d\.\d{7,}", "no 16-digit floats")
        self.assertIn("over 7 d", up["why"])
        self.assertIn("from 0", up["why"])
        self.assertEqual(self.change(0, 0.13, "lower")["word"], "worse")
        self.assertEqual(self.change(0, 0, "higher")["word"], "flat")
        self.assertIsNone(self.change(0, 0.13, None)["word"], "no direction, no verdict")
        self.assertEqual(self.change(0, 0.13, "higher")["from"], 0)


# ---------------------------------------------------------------- C-12: records in one second keep read order


class RecordOrderTest(Scratch):
    def test_the_later_read_answer_stands(self) -> None:
        def answer(rid: str, choice: str) -> dict:
            return self.record(id=rid, ts="2026-10-09T18:30:00Z", type="answer", track="t-needs",
                               of={"kind": "need", "track": "t-needs", "id": "n-blocking"}, choice=choice)

        self.append(self.work / "records" / H1 / "2026-10-09.jsonl", answer("rec-zz-000002", "default"),
                    answer("rec-aa-000001", "recommended"))
        result = self.compute()
        self.assertEqual([i["problems"] for i in result["state"]["inputs"] if i["space"] == "work"], [[]],
                         "both answers are valid lines, read")
        need = next(n for n in result["tracks"]["t-needs"]["needs"] if n["target"] == "need:t-needs/n-blocking")
        self.assertEqual((need["answer"]["record"], need["answer"]["choice"]), ("rec-aa-000001", "recommended"))


# ---------------------------------------------------------------- C-13: a subagent never binds its orchestrator


class ChildSessionBindTest(unittest.TestCase):
    PARENT = "aaaaaaaa-0000-4000-8000-00000000c013"

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="vt-c13-")).resolve()
        self.addCleanup(shutil.rmtree, self.base, True)
        self.env, self.local = _machine(self.base)
        self.spool = self.base / "sandbox-spool"
        self.spool.mkdir()
        self.env.update(CLAUDE_CODE_SESSION_ID=self.PARENT, VT_SPOOL=str(self.spool))

    def vt(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-m", "vibetracks", *args], env=self.env, cwd=str(self.base),
                              capture_output=True, text=True, timeout=180)

    def binds(self) -> list[dict]:
        lines = [json.loads(line) for folder in (self.spool, self.local / "spool") if folder.is_dir()
                 for path in folder.glob("*.jsonl") for line in path.read_text().splitlines()]
        return [line for line in lines if line.get("type") == "bind"]

    def test_the_parent_session_binds_as_before(self) -> None:
        done = self.vt("brief", "t-claim")                    # the ruler can fail: without the child flag, one bind
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([(b["sid"], b["track"]) for b in self.binds()], [(f"claude-code:{self.PARENT}", "t-claim")])

    def test_a_child_session_spools_no_bind_and_vt_bind_refuses(self) -> None:
        # Amended by lane H (2026-11-25): Claude Code now sets the flag in every shell, a top-level chat's too, so the
        # flag alone is no subagent (tests/test_headless_bind.py). A subagent is the flag plus one of the parent's
        # subagents running a command while the parent waits on its Agent call, as here.
        from test_headless_bind import _home  # noqa: PLC0415

        home = _home(self.base, self.PARENT, top_pending={"name": "Agent", "prompt": "lane", "description": "lane"},
                     sub_pending={"command": "vt brief t-claim"})
        self.env.update(CLAUDE_CODE_CHILD_SESSION="1", CLAUDE_CONFIG_DIR=str(home))
        done = self.vt("brief", "t-claim")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("## 3. Next leg", done.stdout)
        self.assertIn("subagent", done.stderr)
        self.assertEqual(self.binds(), [])
        refused = self.vt("bind", "t-claim")
        self.assertNotEqual(refused.returncode, 0, refused.stdout)
        self.assertIn("--sid", refused.stderr)
        self.assertEqual(self.binds(), [])
        on_purpose = self.vt("bind", "t-claim", "--sid", "claude-code:bbbbbbbb-0000-4000-8000-00000000c013")
        self.assertEqual(on_purpose.returncode, 0, on_purpose.stderr)
        self.assertEqual([b["sid"] for b in self.binds()], ["claude-code:bbbbbbbb-0000-4000-8000-00000000c013"])


# ---------------------------------------------------------------- C-15: a run_id twice in one runs table


class DuplicateRunIdTest(Scratch):
    def test_strict_errors_read_mode_warns_naming_both_lines(self) -> None:
        runs = self.work / "producers" / "syn" / "runs_table.jsonl"
        lines = runs.read_text(encoding="utf-8").splitlines()
        runs.write_text("\n".join(lines + [lines[0]]) + "\n", encoding="utf-8")
        rid = json.loads(lines[0])["run_id"]
        with redirect_stdout(io.StringIO()):
            strict, report, _ = check.run([str(self.work), "--strict", "--now", CONTEXT["now"]])
        self.assertEqual(strict, 1)
        found = [p for p in report.problems if "repeats" in p.what and rid in p.what]
        self.assertEqual([p.level for p in found], ["error"], [p.as_dict() for p in report.problems][:5])
        self.assertIn(f"lines 1 and {len(lines) + 1}", found[0].what)
        with redirect_stdout(io.StringIO()):
            read, report, _ = check.run([str(self.work), "--now", CONTEXT["now"]])
        self.assertEqual(read, 0)
        self.assertEqual([p.level for p in report.problems if "repeats" in p.what and rid in p.what], ["warning"])


# ---------------------------------------------------------------- C-17: vt doctor asks a fresh login process


class DoctorFreshProcessTest(unittest.TestCase):
    def test_a_vt_only_on_this_processs_path_warns(self) -> None:
        from vibetracks.core import init as vt_init  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as name:
            home, bin_dir = Path(name) / "home", Path(name) / "only-here"
            home.mkdir()
            bin_dir.mkdir()
            (bin_dir / "vt").write_text("#!/bin/sh\necho 'vt 9.9.9'\n", encoding="utf-8")
            (bin_dir / "vt").chmod(0o755)
            env = {"HOME": str(home), "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}", "SHELL": "/bin/sh"}
            with mock.patch.dict(os.environ, env):
                self.assertEqual(shutil.which("vt"), str(bin_dir / "vt"), "this process does find it")
                path, said = vt_init.fresh_vt()
                self.assertIsNone(path, said)
                # the person's own login profile puts it on PATH: a fresh login finds it, and says its version
                (home / ".profile").write_text(f'PATH="{bin_dir}:$PATH"\n', encoding="utf-8")
                path, said = vt_init.fresh_vt()
                self.assertEqual((path, said), (str(bin_dir / "vt"), "vt 9.9.9"))

    def test_the_doctor_row_warns_when_only_this_process_has_vt(self) -> None:
        from test_core_spaces import Machine  # noqa: PLC0415

        from vibetracks.core import init as vt_init  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as name, Machine(Path(name), "m") as machine:
            machine.init()
            bin_dir = Path(name) / "only-here"
            bin_dir.mkdir()
            (bin_dir / "vt").write_text("#!/bin/sh\necho 'vt 9.9.9'\n", encoding="utf-8")
            (bin_dir / "vt").chmod(0o755)
            with mock.patch.dict(os.environ, {"PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
                                              "SHELL": "/bin/sh"}):
                rows = {r["what"]: r for r in vt_init.doctor()}
        self.assertEqual(rows["vt"]["level"], "warn", rows["vt"])
        self.assertIn(f"only this process's PATH has {bin_dir / 'vt'}", rows["vt"]["text"])


if __name__ == "__main__":
    unittest.main()
