"""Round 3's core fixes (the in-app checks of 2026-10-25), each written red first against main 41a67e8, then green.
Every one runs on a scratch copy of fixtures/spaces (tests/test_state.py's Scratch); nothing here reads this machine's
real spaces. The same items were proved on the real spaces in a scratch bundle, never from this file.

- worked time: a session whose only activity is an error (a rate limit, an API error) adds no agent time;
- the Activity timeline: session churn folds into one entry per session per day, and producer and test runs are
  entries;
- the spec block: only the suites the note declares count.

    python3 -m pytest -q tests/test_state_round3.py          (from the repo root)
"""

from __future__ import annotations

import itertools
import sys
from datetime import timedelta
from pathlib import Path

from vibetracks.core import rules, state

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_state  # noqa: E402
from test_state import H1, NOW, Scratch, tracks  # noqa: E402

edit_note = test_state.DestinationTest.edit_note      # a helper; importing the class would collect its tests twice
run_line = test_state.SpecBlockTest.run_line
RESETS = "2026-10-10T08:00:00Z"


def iso(when) -> str:
    return rules.fmt_ts(when)


class Round3(Scratch):
    """Scratch, plus agent sessions planted as the Claude Code adapter writes them (vt-event/1)."""

    _ids = itertools.count()

    def events(self, *lines: dict) -> None:
        for line in lines:
            self.append(self.home / "events" / H1 / f"{line['ts'][:10]}.jsonl", line)

    def line(self, sid: str, etype: str, when, **fields) -> dict:
        return self.event(id=f"r3-{next(self._ids):06d}", ts=iso(when), sid=sid, type=etype, **fields)

    def session(self, sid: str, start, *, title: str | None = "Loop · models", branch: str = "claude/t-claim-r3",
                parent: str | None = None, kind: str = "interactive") -> list[dict]:
        return [self.line(sid, "session.start", start, agent="claude-code", account="fixa", kind=kind, parent=parent,
                          cwd="/home/fix/claim", branch=branch, title=title, model="claude-opus-5-5")]

    def rate_limited(self, sid: str, start, *, title: str | None = "Loop · models", ended: bool = True,
                     kind: str = "rate_limit") -> list[dict]:
        """A loop session that starts, hits a rate limit within a second and writes its one zero-length beat
        (grasping's 84 sessions on 2026-10-25, the shape the adapter writes: tests/fixtures' t-ratelimit)."""
        err = start + timedelta(seconds=1)
        out = self.session(sid, start, title=title)
        out += [self.line(sid, "turn.start", start, turn=f"{sid}-t1", by="human"),
                self.line(sid, "turn.end", err, turn=f"{sid}-t1", outcome="error", error={"kind": kind, "resets_at": RESETS}),
                self.line(sid, "beat", err.replace(second=0) + timedelta(minutes=1), t0=iso(err), t1=iso(err), n=1)]
        if ended:
            out.append(self.line(sid, "session.end", err + timedelta(seconds=30), reason="exit", last_seen=iso(err)))
        return out


def sid(n: int) -> str:
    return f"claude-code:33333333-0000-4000-8000-{n:012d}"


# ---------------------------------------------------------------- worked time: an error-only session adds none


class ErrorOnlySessionsTest(Round3):
    """WHY (round 3, grasping): "5 h 11 min of agent time in 24 h" while no agent worked. 84 loop sessions each started,
    hit a rate limit within a second and wrote one zero-length beat; the 15-minute gap rule over the union of every
    session's instants bridged those instants across four staggered hourly loops. Each session's own row read
    "none in 24 h". A session whose only activity is an error adds no agent time, and the why names the rule."""

    STEP = timedelta(minutes=10)
    FIRST = NOW - timedelta(hours=2)            # 17:00Z, inside the 24 h; t-claim has no agent time of its own

    def plant(self, n: int = 6) -> None:
        for i in range(n):
            self.events(*self.rate_limited(sid(i), self.FIRST + i * self.STEP))

    def test_rate_limited_sessions_add_no_agent_time(self) -> None:
        self.plant()
        result = self.compute()
        summary = tracks(result)["t-claim"]
        moving = summary["answer"]["moving"]
        self.assertEqual((moving["worked_s_24h"], moving["worked_s_7d"]), (0, 0), moving)
        self.assertEqual(moving["word"], "still", moving)
        self.assertIn("6 sessions in 24 h whose only activity was an error (rate limit)", moving["why"])
        self.assertIn("a session whose only activity is an error adds no agent time", moving["why"])
        # the last activity it reports is work or a producer write, never an error entry
        self.assertEqual(moving["last_activity"], "2026-10-08T11:00:00Z", moving)
        doc = result["tracks"]["t-claim"]
        self.assertEqual(sum(day["s"] for day in doc["worked_daily"]), 0, doc["worked_daily"])
        rows = [s for s in doc["sessions"] if s["sid"].startswith("claude-code:33333333")]
        self.assertEqual(len(rows), 6, "the sessions are still listed")
        self.assertEqual({(s["worked_s_24h"], s["worked_s_7d"]) for s in rows}, {(0, 0)})
        # the state word still says what happened: the last agent entry is an error
        self.assertEqual(summary["state"]["word"], "error", summary["state"])

    def test_a_parent_rollup_counts_none_of_it(self) -> None:
        before = tracks(self.compute())["fixture-robotics"]["rollup"]
        self.plant()
        after = tracks(self.compute())["fixture-robotics"]["rollup"]
        self.assertEqual((after["worked_s_24h"], after["worked_s_7d"]), (before["worked_s_24h"], before["worked_s_7d"]))

    def test_retries_that_only_error_add_none_either(self) -> None:
        # one session retrying every 5 minutes for half an hour: each turn ends in an error at once
        lines = self.session(sid(50), self.FIRST)
        for i in range(7):
            at = self.FIRST + timedelta(minutes=5 * i)
            err = at + timedelta(seconds=1)
            lines += [self.line(sid(50), "turn.start", at, turn=f"t{i}", by="human"),
                      self.line(sid(50), "turn.end", err, turn=f"t{i}", outcome="error",
                                error={"kind": "rate_limit", "resets_at": RESETS}),
                      self.line(sid(50), "beat", err.replace(second=0) + timedelta(minutes=1), t0=iso(err), t1=iso(err), n=1)]
        self.events(*lines)
        doc = self.compute()["tracks"]["t-claim"]
        row = next(s for s in doc["sessions"] if s["sid"] == sid(50))
        self.assertEqual((row["worked_s_24h"], row["worked_s_7d"]), (0, 0), row)
        self.assertEqual(doc["summary"]["answer"]["moving"]["worked_s_24h"], 0)

    def test_a_session_that_worked_then_hit_the_limit_keeps_its_time(self) -> None:
        # t-ratelimit (the golden): one turn of 50 minutes of work that ended in a rate limit
        moving = tracks(self.compute())["t-ratelimit"]["answer"]["moving"]
        self.assertEqual(moving["worked_s_24h"], 3000)
        self.assertNotIn("only activity was an error", moving["why"])
        # and beside error-only sessions, real work is counted as before
        self.plant()
        lines = self.session(sid(60), NOW - timedelta(minutes=50), title="Real work")
        lines.append(self.line(sid(60), "turn.start", NOW - timedelta(minutes=50), turn="w1", by="human"))
        lines += [self.line(sid(60), "beat", NOW - timedelta(minutes=49 - i), t0=iso(NOW - timedelta(minutes=50 - i)),
                            t1=iso(NOW - timedelta(minutes=50 - i, seconds=-30)), n=2) for i in range(0, 20, 2)]
        self.events(*lines)
        moving = tracks(self.compute())["t-claim"]["answer"]["moving"]
        self.assertEqual(moving["word"], "moving")
        self.assertEqual(moving["worked_s_24h"], 18 * 60 + 30, moving)
        self.assertIn("6 sessions in 24 h whose only activity was an error", moving["why"])


# ---------------------------------------------------------------- the timeline: churn folds, runs are entries


class TimelineFoldsChurnTest(Round3):
    """WHY (round 3, grasping and vibetracks): the 200-entry cap was filled with session churn, 67 rate-limit errors, 67
    starts and 66 ends of one loop's hourly sessions in 20 h, so no KPI move, gate or need reached the Activity tab; on
    vibetracks 199 of 200 entries were subagent starts named by raw sids. And producer runs never appeared, though the
    why named "a producer write" as the track's last activity (tycoon-crm, pyblocks). Churn folds into one entry per
    session per day; producer and test runs are entries."""

    def loop(self, n: int) -> None:
        start = NOW - timedelta(hours=30)          # 2026-10-08 13:00Z, the loop's hourly restarts into today
        for i in range(n):
            self.events(*self.rate_limited(sid(100 + i), start + timedelta(minutes=8 * i)))

    def test_a_loops_churn_is_one_entry_per_day_and_kpi_moves_survive(self) -> None:
        self.loop(210)
        doc = self.compute()["tracks"]["t-claim"]
        timeline = doc["timeline"]
        self.assertLessEqual(len(timeline), state.TIMELINE_MAX)
        loop = [e for e in timeline if e["kind"] == "session" and e["text"].startswith("Loop · models:")]
        days = {e["ts"][:10] for e in loop}
        self.assertEqual(len(loop), len(days), "one entry per session per day")
        self.assertEqual(days, {"2026-10-08", "2026-10-09"})
        today = next(e for e in loop if e["ts"].startswith("2026-10-09"))
        first_today = sum(1 for i in range(210)
                          if (NOW - timedelta(hours=30) + timedelta(minutes=8 * i)).date().isoformat() == "2026-10-09")
        self.assertIn(f"{first_today} sessions started", today["text"])
        self.assertIn("errors (rate limit)", today["text"])
        self.assertIn("ended", today["text"])
        self.assertTrue([e for e in timeline if e["kind"] == "kpi"], "the KPI moves still reach the tab")
        self.assertTrue([e for e in timeline if e["kind"] == "gate"], "and the gate changes")

    def test_subagents_fold_into_their_sessions_entry(self) -> None:
        parent = sid(900)
        lines = self.session(parent, NOW - timedelta(hours=3), title="Dispatcher")
        for i in range(30):
            child = f"{parent}/agent{i:02d}"
            lines += self.session(child, NOW - timedelta(hours=3) + timedelta(minutes=i), title=None, parent=parent,
                                  kind="subagent")
            lines.append(self.line(child, "beat", NOW - timedelta(hours=3) + timedelta(minutes=i + 1),
                                   t0=iso(NOW - timedelta(hours=3) + timedelta(minutes=i)),
                                   t1=iso(NOW - timedelta(hours=3) + timedelta(minutes=i, seconds=40)), n=3))
        self.events(*lines)
        timeline = self.compute()["tracks"]["t-claim"]["timeline"]
        self.assertEqual([e["text"] for e in timeline if "/agent" in e["text"]], [], "no raw subagent sids")
        mine = [e for e in timeline if e["kind"] == "session" and e["text"].startswith("Dispatcher:")]
        self.assertEqual(len(mine), 1, mine)
        self.assertIn("30 subagents", mine[0]["text"])

    def test_producer_and_test_runs_are_entries(self) -> None:
        edit_note(self, "t-claim", **{"vibe-spec": {"repo": "github.com/example/robot", "branch": "main",
                                                    "suites": {"unit": {"runner": "pytest", "start": "t"}}}})
        self.append(self.work / "producers" / "spec-t-claim" / "runs_table.jsonl",
                    run_line(self, "spec-r1", "2026-10-09T17:00:00Z", "unit", "release", "abc1234", 9, 1, 2))
        timeline = self.compute()["tracks"]["t-claim"]["timeline"]
        runs = [e for e in timeline if e["kind"] == "run"]
        self.assertIn({"ts": "2026-10-09T17:00:00Z", "kind": "run",
                       "text": "test run unit (release): 9 passed, 1 failed, 2 not run"}, runs)
        produced = [e for e in runs if e["text"].startswith("producer run")]
        self.assertTrue(produced, runs)
        # the syn folder's newest run (2026-10-07T09:29:06-07:00, as written), named by its folder
        self.assertEqual(produced[0]["ts"], "2026-10-07T09:29:06-07:00")
        self.assertIn("producers/syn", produced[0]["text"])
        self.assertLessEqual(len(produced), state.RUN_ENTRIES)

    def test_runs_written_at_one_instant_are_one_entry(self) -> None:
        folder = self.work / "producers" / "syn" / "runs_table.jsonl"
        self.append(folder, *[{"schema": "vt-run/1", "run_id": f"batch-{i}", "t": "2026-10-09T18:00:00Z",
                               "facets": {"env": "e"}, "metrics": {"attempts": 1}} for i in range(80)])
        timeline = self.compute()["tracks"]["t-claim"]["timeline"]
        batch = [e for e in timeline if e["kind"] == "run" and e["ts"] == "2026-10-09T18:00:00Z"]
        self.assertEqual(len(batch), 1, batch)
        self.assertEqual(batch[0]["text"], "producer run: 80 runs in producers/syn")


# ---------------------------------------------------------------- the spec block: declared suites only


class DeclaredSuitesOnlyTest(Round3):
    """WHY (round 3, vibetracks): after `clank` was removed from tracks/vibetracks.md, the Spec tab's lane line read
    "latest per suite: 1563 pass" while the tree under it read 1524 of 1527: vt state summed every suite in
    runs_table.jsonl, clank's last lane run included. The runner and the tree count the suites the note declares."""

    def test_an_undeclared_suites_runs_are_not_counted(self) -> None:
        edit_note(self, "t-claim", **{"vibe-spec": {"repo": "github.com/example/robot", "branch": "main",
                                                    "suites": {"unit": {"runner": "pytest", "start": "t"}}}})
        table = self.work / "producers" / "spec-t-claim" / "runs_table.jsonl"
        self.append(table,
                    run_line(self, "u-rel", "2026-10-09T16:00:00Z", "unit", "release", "abc1234", 9, 0),
                    run_line(self, "c-rel", "2026-10-09T16:01:00Z", "clank", "release", "abc1234", 39, 0),
                    run_line(self, "u-lane", "2026-10-09T17:00:00Z", "unit", "lane", "def5678", 8, 1),
                    run_line(self, "c-lane", "2026-10-09T17:01:00Z", "clank", "lane", "def5678", 39, 0))
        spec = self.compute()["tracks"]["t-claim"]["spec"]
        self.assertEqual((spec["pass"], spec["fail"]), (9, 0), spec)
        self.assertEqual((spec["lane"]["pass"], spec["lane"]["fail"]), (8, 1), spec["lane"])
        self.assertEqual(spec["lane_runs"], 1, "the undeclared suite's lane run is not a lane run of this spec")


if __name__ == "__main__":  # pragma: no cover
    import unittest

    unittest.main()
