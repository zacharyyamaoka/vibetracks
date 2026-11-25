"""vt-adapter-codex (docs/peps/0011 §2.3 and §2.7; core build plan step 1, lane C) on a synthetic Codex home.

    python3 -m pytest -q tests/test_adapter_codex.py           (from the repo root)

The home is ``tests/fixtures/codex/home``, written by ``tests/fixtures/codex/make_fixture.py`` (its docstring lists the
sessions). The rulers, none of them the adapter's own output:

- the turns, beats, sessions and titles below (``HAND_*``), entered by hand from the fixture's timeline;
- worked time recomputed from the raw rollout lines with ``vibetracks.core.rules.worked_seconds``;
- the strict ``vt-event/1``, ``vt-adapter/1`` and ``vt-live/1`` schemas, through the core's validator and the
  ``jsonschema`` package;
- ``vibetracks.core.rules.liveness`` for "unknown, never idle";
- the planted ``zz-canary`` strings, which must never come out (and a mutation that leaks one must be caught).

The golden file ``expected-events.jsonl`` pins the bytes; the hand tables say why those bytes are right.
"""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from vibetracks.core import rules, schema
from vt_adapters.codex import cli, common, hook, live, rollout
from vt_adapters.codex.poll import Poller

try:
    from jsonschema import Draft202012Validator as Oracle
except ImportError:  # pragma: no cover - the oracle is a test dependency only
    Oracle = None

REPO = Path(__file__).resolve().parents[1]
FIX = REPO / "tests" / "fixtures" / "codex"
HOME = FIX / "home"
sys.path.insert(0, str(FIX))
import make_fixture as fixture  # noqa: E402

UTC = timezone.utc
HOST = fixture.HOST
NOW = fixture.NOW
SINCE = NOW - timedelta(days=7)
T1, S1, S2, E1, F1, A1 = fixture.T1, fixture.S1, fixture.S2, fixture.E1, fixture.F1, fixture.A1
SID = {"T1": f"codex:{T1}", "S1": f"codex:{T1}/{S1}", "S2": f"codex:{T1}/{S2}", "E1": f"codex:{E1}",
       "F1": f"codex:{F1}", "A1": f"codex:{A1}"}
CANARIES = ("zz-canary", "zzcanary")

#: (turn, by, outcome or None while open, error kind, resets_at), by hand from make_fixture.sessions()
HAND_TURNS = {
    "T1": [("turn-a", "human", "done", None, None),
           ("turn-b", "agent", "error", "rate_limit", "2026-10-09T18:21:00Z"),   # trigger_turn; "try again at 6:21 PM"
           ("turn-c", "human", "interrupted", None, None),
           ("turn-d", "human", None, None, None)],                               # still open at the clock
    "S1": [("turn-s1", "agent", "done", None, None)],
    "S2": [("turn-s2", "agent", "done", None, None)],
    "E1": [("turn-e1", "agent", "error", "overloaded", None)],                   # launched from Claude Code
    "F1": [("turn-f1", "human", "done", None, None)],
    "A1": [("turn-a1", "human", "done", None, None)],
}
#: (minute, t0, t1, n): one beat per minute that holds model output (or an error turn end)
HAND_BEATS = {
    "T1": [("2026-10-09T15:00", "15:00:05", "15:00:20", 2), ("2026-10-09T15:01", "15:01:10", "15:01:30", 2),
           ("2026-10-09T15:20", "15:20:00", "15:20:30", 2), ("2026-10-09T15:21", "15:21:05", "15:21:05", 1),
           ("2026-10-09T15:40", "15:40:10", "15:40:10", 1), ("2026-10-09T15:50", "15:50:30", "15:50:30", 1),
           ("2026-10-09T15:51", "15:51:45", "15:51:45", 1)],
    "S1": [("2026-10-09T15:00", "15:00:40", "15:00:50", 2), ("2026-10-09T15:01", "15:01:15", "15:01:15", 1)],
    "S2": [("2026-10-09T15:00", "15:00:55", "15:00:55", 1)],
    "E1": [("2026-10-09T16:00", "16:00:30", "16:00:30", 1), ("2026-10-09T16:01", "16:01:30", "16:01:30", 1),
           ("2026-10-09T16:03", "16:03:10", "16:03:10", 1)],
    "F1": [("2026-10-09T17:00", "17:00:10", "17:00:10", 1)],
    "A1": [("2026-10-08T17:00", "17:00:30", "17:00:30", 1)],
}
#: kind, parent, branch, repo id, entrypoint, open-link labels
HAND_SESSIONS = {
    "T1": ("interactive", None, "vt/t-busy-codex", "github.com/example/robot", "codex-tui", ["Open in Codex", "Resume"]),
    "S1": ("subagent", "T1", "vt/t-busy-codex", "github.com/example/robot", "codex-tui", ["Open in Codex"]),
    "S2": ("subagent", "S1", "vt/t-busy-codex", "github.com/example/robot", "codex-tui", ["Open in Codex"]),
    "E1": ("headless", None, None, None, "Claude Code", ["Open in Codex", "Resume"]),
    "F1": ("interactive", None, "vt/t-busy-codex", "github.com/example/robot", "Codex Desktop", ["Open in Codex", "Resume"]),
    "A1": ("interactive", None, "vt/t-busy-codex", "github.com/example/robot", "Codex Desktop", ["Open in Codex", "Resume"]),
}
HAND_TITLES = {"T1": ["Arm tracking fixture", "Arm tracking fixture, round 2"], "A1": ["Archived fixture"]}
HAND_MODELS = {"T1": ["gpt-test-1", "gpt-test-2"], "S1": ["gpt-test-1"], "S2": ["gpt-test-1"], "E1": ["gpt-test-1"],
               "F1": ["gpt-test-2"], "A1": ["gpt-test-1"]}


def backfill(home: Path = HOME, now: datetime = NOW, state: Path | None = None, since: datetime | None = SINCE, **kw):
    with tempfile.TemporaryDirectory() as tmp:
        return Poller([home], Path(state or tmp), HOST, now, tz=UTC, since=since, **kw).run()


def lines(events: list[dict]) -> str:
    return "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in events)


def of(events: list[dict], name: str, etype: str) -> list[dict]:
    return [e for e in events if e["sid"] == SID[name] and e["type"] == etype]


def strict_errors(name: str, instance: dict) -> list[str]:
    found = [str(p) for p in schema.validator(name).errors(instance)]
    if Oracle is not None:
        strict = json.loads((REPO / "schemas" / f"{name}.schema.json").read_text(encoding="utf-8"))
        oracle_ok = Oracle(strict).is_valid(instance)
        if oracle_ok != (not found):
            found.append(f"the jsonschema oracle disagrees (valid={oracle_ok})")
    return found


def live_doc(status: dict, now: datetime) -> dict:
    """The live file vt ingest writes from the status line (PEP 0011 §2.3): it copies the adapter's fields."""

    keep = {k: status[k] for k in ("name", "ok", "problem", "sees_all", "open", "unsure")}
    return {"schema": "vt-live/1", "ts": rules.fmt_ts(now), "ttl_s": 600, "host": HOST, "host_name": "ws",
            "os": "linux", "vt": "0.4.0", "adapters": [keep]}


# ---------------------------------------------------------------- the fixture's turns and beats


class FixtureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = backfill()
        cls.events = cls.result.events

    def test_backfill_reproduces_the_golden_bytes(self):
        self.assertEqual(lines(self.events), (FIX / "expected-events.jsonl").read_text(encoding="utf-8"))

    def test_every_line_passes_the_strict_schemas(self):
        for event in self.events:
            self.assertEqual(strict_errors("vt-event-1", event), [], event)
        self.assertEqual(strict_errors("vt-adapter-1", self.result.status), [])

    def test_turns_by_hand(self):
        for name, turns in HAND_TURNS.items():
            starts = of(self.events, name, "turn.start")
            ends = {e["turn"]: e for e in of(self.events, name, "turn.end")}
            self.assertEqual([(e["turn"], e["by"]) for e in starts], [(t, by) for t, by, *_ in turns], name)
            for turn, _by, outcome, kind, resets in turns:
                end = ends.get(turn)
                self.assertEqual(end and end["outcome"], outcome, (name, turn))
                if kind:
                    self.assertEqual(end["error"], {"kind": kind, "resets_at": resets}, (name, turn))
                elif end:
                    self.assertNotIn("error", end)

    def test_beats_by_hand(self):
        for name, beats in HAND_BEATS.items():
            got = [(e["t0"], e["t1"], e["n"], e["ts"]) for e in of(self.events, name, "beat")]
            want = []
            for minute, t0, t1, n in beats:
                day = minute[:10]
                close = rules.fmt_ts(rules.parse_ts(minute + ":00Z") + timedelta(minutes=1))
                want.append((f"{day}T{t0}Z", f"{day}T{t1}Z", n, close))
            self.assertEqual(got, want, name)
        self.assertEqual({e["sid"] for e in self.events}, set(SID.values()))

    def test_sessions_by_hand(self):
        for name, (kind, parent, branch, repo, entry, links) in HAND_SESSIONS.items():
            starts = of(self.events, name, "session.start")
            self.assertEqual(len(starts), 1, name)   # F1 repeats T1's meta: still one start for each
            start = starts[0]
            self.assertEqual((start["agent"], start["kind"], start["parent"], start["branch"], start["entrypoint"]),
                             ("codex", kind, SID[parent] if parent else None, branch, entry), name)
            self.assertEqual(start.get("repo"), {"id": repo, "worktree": None} if repo else None, name)
            self.assertEqual([link["label"] for link in start["open"]], links, name)
            self.assertNotIn("account", start)        # the default Codex home has no label
        self.assertEqual(of(self.events, "T1", "session.start")[0]["open"][1], {"label": "Resume",
                                                                               "command": f"codex resume {T1}"})

    def test_titles_and_models(self):
        for name in SID:
            updates = of(self.events, name, "session.update")
            self.assertEqual([u["title"] for u in updates if "title" in u], HAND_TITLES.get(name, []), name)
            self.assertEqual([u["model"] for u in updates if "model" in u], HAND_MODELS[name], name)
        self.assertEqual([u["cwd"] for u in of(self.events, "T1", "session.update") if "cwd" in u],
                         ["/home/fix/robot-wt"])

    def test_worked_time_equals_the_gap_rule_over_the_raw_lines(self):
        """The independent oracle: activity read straight from the rollout files, not through the adapter."""

        model_output = {"reasoning", "function_call", "custom_tool_call", "agent_message"}
        raw: dict[str, list[datetime]] = {}
        for path in sorted(HOME.rglob("rollout-*.jsonl")):
            rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
            thread = rows[0]["payload"]["id"]
            for row in rows:
                payload = row["payload"]
                when = rules.parse_ts(row["timestamp"]).replace(microsecond=0)   # vt writes whole seconds
                if row["type"] == "response_item" and (payload["type"] in model_output or
                                                       payload.get("role") == "assistant"):
                    raw.setdefault(thread, []).append(when)
                elif payload.get("type") == "task_complete" and payload.get("error"):
                    raw.setdefault(thread, []).append(when)
        names = {T1: "T1", S1: "S1", S2: "S2", E1: "E1", F1: "F1", A1: "A1"}
        since = SINCE
        for thread, times in raw.items():
            beats = of(self.events, names[thread], "beat")
            from_beats = [rules.parse_ts(b[k]) for b in beats for k in ("t0", "t1")]
            self.assertEqual(rules.worked_seconds(from_beats, since), rules.worked_seconds(times, since), thread)
        # T1 by hand: 85 s + 65 s + (15:40:10 -> 15:51:45, two gaps under 15 min) 695 s
        t1 = [rules.parse_ts(b[k]) for b in of(self.events, "T1", "beat") for k in ("t0", "t1")]
        self.assertEqual(rules.worked_seconds(t1, since), 85 + 65 + 695)

    def test_reruns_change_nothing(self):
        self.assertEqual(lines(backfill().events), lines(self.events))
        with tempfile.TemporaryDirectory() as tmp:
            first = Poller([HOME], Path(tmp), HOST, NOW, tz=UTC, since=SINCE).run()
            again = Poller([HOME], Path(tmp), HOST, NOW + timedelta(minutes=5), tz=UTC).run()
        self.assertEqual(lines(first.events), lines(self.events))
        self.assertEqual(again.events, [])
        self.assertEqual(len({e["id"] for e in self.events}), len(self.events))

    def test_no_content_comes_out(self):
        """Metadata only (PEP 0011 §2.3): every content field of the fixture holds a zz-canary string."""

        planted = sum(text.count("zz-canary") for text in
                      (p.read_text(encoding="utf-8") for p in HOME.rglob("*.jsonl")))
        self.assertGreater(planted, 60)
        with tempfile.TemporaryDirectory() as tmp:
            result = Poller([HOME], Path(tmp), HOST, NOW, tz=UTC, since=SINCE).run()
            cursor = (Path(tmp) / "cursor.json").read_text(encoding="utf-8")
        out = lines(result.events) + json.dumps(result.status) + cursor
        for canary in CANARIES:
            self.assertNotIn(canary, out)

    def test_the_canary_catches_a_leak(self):
        """The ruler can fail: an error_of that also copied the message out is caught."""

        real = rollout.error_of

        def leaky(error, at, tz):
            found = real(error, at, tz)
            found["kind"] = found["kind"] + " " + error.get("message", "")
            return found

        with mock.patch.object(rollout, "error_of", leaky):
            out = lines(backfill().events)
        self.assertIn("zz-canary-error-text", out)


# ---------------------------------------------------------------- three poll cadences


class CadenceTest(unittest.TestCase):
    """PEP 0011 §2.3: "A test polls one fixture at three cadences and gets byte-identical files." The fixture grows the
    way Codex grows it: each line appears at its own timestamp, and each poll sees the home as it stood then."""

    START = datetime(2026, 10, 9, 14, 59, 0, tzinfo=UTC)

    def run_cadence(self, step_s: int) -> str:
        rows = [(f.relpath, when, text) for f in fixture.sessions() for when, text in f.rows]
        index = fixture.index_lines()
        out = []
        with tempfile.TemporaryDirectory() as tmp:
            home, state = Path(tmp) / "home", Path(tmp) / "state"
            written: dict[str, int] = {}
            now = self.START
            while True:
                grown: dict[str, list[str]] = {}
                for rel, when, text in rows:
                    if when <= now:
                        grown.setdefault(rel, []).append(text)
                grown["session_index.jsonl"] = [text for when, text in index if when <= now]
                for rel, texts in grown.items():
                    if len(texts) != written.get(rel, 0):
                        path = home / rel
                        path.parent.mkdir(parents=True, exist_ok=True)
                        with open(path, "a", encoding="utf-8", newline="\n") as handle:  # LF, as Codex writes
                            handle.write("".join(t + "\n" for t in texts[written.get(rel, 0):]))
                        written[rel] = len(texts)
                (home / "sessions").mkdir(parents=True, exist_ok=True)
                # WHY a /proc stand-in with nothing in it: no hooks here, and scanning the real process table on each
                # of ~1,700 polls is most of this test's time
                result = Poller([home], state, HOST, now, tz=UTC, proc_root=tmp).run()
                for event in result.events:
                    if event["type"] == "beat":   # a beat only for a minute that has closed (and settled)
                        self.assertLessEqual(rules.parse_ts(event["ts"]), now - timedelta(seconds=10), (step_s, now))
                out.extend(result.events)
                if now >= NOW:
                    break
                now = min(now + timedelta(seconds=step_s), NOW)
        return lines(out)

    def test_three_cadences_give_byte_identical_lines(self):
        runs = {step: self.run_cadence(step) for step in (10, 60, 300)}
        self.assertEqual(runs[10], runs[60])
        self.assertEqual(runs[10], runs[300])
        whole = backfill(since=self.START - timedelta(days=7)).events
        self.assertEqual(runs[10], lines(whole))   # and the same as one backfill at the end
        self.assertEqual(runs[10].count('"type": "beat"'), sum(len(b) for b in HAND_BEATS.values()))


# ---------------------------------------------------------------- liveness without hooks


class NoHooksTest(unittest.TestCase):
    def test_every_session_reads_unknown_never_idle(self):
        result = backfill()
        status = result.status
        self.assertEqual((status["ok"], status["sees_all"], status["open"], status["unsure"]), (True, False, [], []))
        self.assertEqual(status["session_env"], "CODEX_THREAD_ID")
        doc = live_doc(status, NOW)
        self.assertEqual(strict_errors("vt-live-1", doc), [])
        sids = {e["sid"] for e in result.events}
        self.assertEqual(len(sids), 6)
        for sid in sids:
            self.assertIsNone(rules.liveness(sid, doc, NOW), sid)
        self.assertFalse([e for e in result.events if e["type"].startswith("ask.")])   # no asks without hooks
        self.assertIn("no Codex hooks configured", " ".join(result.stats["why"]))

    def test_the_ruler_can_fail(self):
        """Had the adapter claimed sees_all without hooks, the same sessions would read false: ended, idle."""

        doc = live_doc(dict(backfill().status, sees_all=True), NOW)
        self.assertIs(rules.liveness(SID["T1"], doc, NOW), False)

    def test_compressed_rollouts_are_skipped_and_reported(self):
        status = backfill().status
        self.assertTrue(status["ok"])
        self.assertIn("1 compressed rollout(s) skipped", status["problem"])

    def test_no_codex_home_is_not_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            status = backfill(home=Path(tmp) / "missing").status
        self.assertFalse(status["ok"])
        self.assertEqual(strict_errors("vt-adapter-1", status), [])


# ---------------------------------------------------------------- hooks (opt-in, N6b)


def fake_proc(root: Path, procs: dict[int, tuple[str, int, str]], boot: str = "boot-1",
              ns: str = "pid:[4026531836]") -> Path:
    """A /proc stand-in: pid -> (comm, parent pid, start ticks)."""

    for pid, (comm, ppid, start) in procs.items():
        folder = root / str(pid)
        folder.mkdir(parents=True, exist_ok=True)
        fields = ["S", str(ppid)] + ["0"] * 17 + [start] + ["0"] * 5
        (folder / "stat").write_text(f"{pid} ({comm}) " + " ".join(fields) + "\n", encoding="utf-8")
        (folder / "comm").write_text(comm + "\n", encoding="utf-8")
    (root / "self" / "ns").mkdir(parents=True, exist_ok=True)
    (root / "self" / "stat").write_text("1 (self) S 0\n", encoding="utf-8")
    (root / "self" / "ns" / "pid").write_text(ns, encoding="utf-8")
    (root / "sys" / "kernel" / "random").mkdir(parents=True, exist_ok=True)
    (root / "sys" / "kernel" / "random" / "boot_id").write_text(boot + "\n", encoding="utf-8")
    return root


def hooks_json(home: Path, events=live.ALL_EVENTS) -> None:
    home.mkdir(parents=True, exist_ok=True)
    (home / "sessions").mkdir(exist_ok=True)
    (home / "hooks.json").write_text(json.dumps(cli.hooks_snippet("/opt/vt/bin/vt-adapter-codex")
                                                if events == live.ALL_EVENTS else
                                                {"hooks": {e: [{"hooks": [{"type": "command",
                                                                           "command": "vt-adapter-codex hook"}]}]
                                                           for e in events}}), encoding="utf-8")


class HookTest(unittest.TestCase):
    CHAIN = {1: ("systemd", 0, "1"), 100: ("codex", 1, "5000"), 200: ("sh", 100, "5100")}

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.state, self.spool, self.home = self.tmp / "state", self.tmp / "spool", self.tmp / "codex"
        self.proc = fake_proc(self.tmp / "proc", dict(self.CHAIN))
        self.clock = datetime(2026, 10, 9, 18, 0, 0, tzinfo=UTC)

    def call(self, name: str, env: dict | None = None, **payload) -> list[dict]:
        payload = {"hook_event_name": name, "session_id": T1, "cwd": "/home/fix/robot", "transcript_path": None,
                   "model": "gpt-test-2", "permission_mode": "default", **payload}
        self.clock += timedelta(seconds=5)
        return hook.Hook(payload, self.clock, HOST, self.state, self.spool, str(self.proc), start_pid=200,
                         env=env or {}).run()

    def spooled(self) -> list[dict]:
        out = []
        for path in sorted(self.spool.glob("*.jsonl")):
            out.extend(json.loads(x) for x in path.read_text(encoding="utf-8").splitlines())
        return out

    def status(self, **kw):
        return live.status([self.home], self.state, self.clock, str(self.proc), **kw)

    def test_session_start_records_the_codex_pid_up_the_parent_chain(self):
        self.assertEqual(self.call("SessionStart", source="startup"), [])   # startup: the log has the start line
        record = live.Record.load(self.state / "pids" / f"{T1}.json")
        self.assertEqual((record.pid, record.start, record.boot, record.sid), (100, "5000", "boot-1", SID["T1"]))
        self.assertEqual(self.status().open, [SID["T1"]])

    def test_sees_all_needs_configured_hooks_a_hook_run_and_every_codex_process_accounted(self):
        status = self.status()
        self.assertFalse(status.sees_all)
        self.assertIn("no Codex hooks configured", " ".join(status.why))
        hooks_json(self.home)
        self.assertFalse(self.status().sees_all)
        self.assertIn("none has run", self.status().problem)
        self.call("SessionStart", source="startup")
        status = self.status()
        self.assertEqual((status.sees_all, status.open, status.processes), (True, [SID["T1"]], [100]))
        fake_proc(self.proc, {300: ("codex", 1, "7000")})              # a Codex started before the hooks
        status = self.status()
        self.assertFalse(status.sees_all)
        self.assertEqual(status.unaccounted, [300])
        hooks_json(self.home, events=("SessionStart", "SessionEnd"))
        (self.proc / "300" / "comm").unlink()
        self.assertIn("hooks missing for SubagentStart, SubagentStop", " ".join(self.status().why))

    def test_a_record_without_proof_is_unsure_and_a_reused_pid_is_gone(self):
        self.call("SessionStart", source="startup")
        start_pid_none = hook.Hook({"hook_event_name": "SessionStart", "session_id": F1, "source": "startup"},
                                   self.clock, HOST, self.state, self.spool, str(self.proc), start_pid=1)
        start_pid_none.run()                                            # no codex up the chain: pid unknown
        self.assertEqual((self.status().open, self.status().unsure), ([SID["T1"]], [SID["F1"]]))
        foreign = live.Record.load(self.state / "pids" / f"{T1}.json")
        foreign.pidns = "pid:[999]"
        (self.state / "pids" / f"{T1}.json").write_text(json.dumps(foreign.__dict__), encoding="utf-8")
        self.assertEqual(self.status().unsure, sorted([SID["T1"], SID["F1"]]))   # another namespace: not mine
        foreign.pidns, foreign.start = "pid:[4026531836]", "4999"                # the pid was reused
        (self.state / "pids" / f"{T1}.json").write_text(json.dumps(foreign.__dict__), encoding="utf-8")
        self.assertNotIn(SID["T1"], self.status().open + self.status().unsure)
        self.assertFalse((self.state / "pids" / f"{T1}.json").exists())          # pruned

    def test_asks_open_and_close_and_the_session_ends(self):
        self.call("SessionStart", source="startup")
        canary = {"command": "zz-canary-hook-tool-input"}
        self.call("PermissionRequest", tool_name="exec", tool_input=canary, turn_id="turn-d")
        self.call("PermissionRequest", tool_name="apply_patch", tool_input=canary, turn_id="turn-d")
        self.call("PostToolUse", tool_name="exec", tool_input=canary, tool_response="zz-canary-out", turn_id="turn-d",
                  tool_use_id="call-1")
        self.call("Stop", turn_id="turn-d", last_assistant_message="zz-canary-hook-last-message")
        self.call("PermissionRequest", tool_name="exec", tool_input=canary, turn_id="turn-e")
        self.call("SessionEnd", reason="exit")
        events = self.spooled()
        for event in events:
            self.assertEqual(strict_errors("vt-event-1", event), [], event)
        text = json.dumps(events)
        self.assertNotIn("zz-canary", text)
        opened = [e for e in events if e["type"] == "ask.open"]
        closed = {e["ask"]: e["how"] for e in events if e["type"] == "ask.close"}
        self.assertEqual([(e["kind"], e["label"]) for e in opened],
                         [("permission", "exec"), ("permission", "apply_patch"), ("permission", "exec")])
        self.assertEqual([closed[e["ask"]] for e in opened], ["answered", "unknown", "gone"])
        end = [e for e in events if e["type"] == "session.end"]
        self.assertEqual([(e["reason"], e["sid"], e["src"]) for e in end], [("exit", SID["T1"], "codex/hook")])
        self.assertFalse((self.state / "pids" / f"{T1}.json").exists())
        self.assertEqual(self.status().open, [])

    def test_clear_names_prev_and_resume_gets_a_fresh_start_keyed_by_the_process(self):
        self.call("SessionStart", source="startup")
        events = self.call("SessionStart", session_id=F1, source="clear")
        self.assertEqual([(e["type"], e["prev"]) for e in events], [("session.update", SID["T1"])])
        self.assertEqual(self.status().open, [SID["F1"]])
        rollout_path = next(HOME.rglob(f"rollout-*-{T1}.jsonl"))
        events = self.call("SessionStart", source="resume", transcript_path=str(rollout_path))
        start = [e for e in events if e["type"] == "session.start"]
        self.assertEqual(len(start), 1)
        self.assertEqual((start[0]["sid"], start[0]["kind"], start[0]["branch"], start[0]["model"]),
                         (SID["T1"], "interactive", "vt/t-busy-codex", "gpt-test-2"))
        self.assertEqual(start[0]["id"], common.eid(SID["T1"], "session.start", "proc:boot-1:100:5000"))
        self.assertEqual(strict_errors("vt-event-1", start[0]), [])

    def test_the_sid_comes_from_the_rollout_the_hook_names(self):
        """Whatever Codex puts in session_id, a hook that names its rollout gets the sid poll reads from it."""

        s1_rollout = next(HOME.rglob(f"rollout-*-{S1}.jsonl"))
        self.call("SessionStart", session_id="something-else", source="startup", transcript_path=str(s1_rollout))
        self.assertEqual(self.status().open, [SID["S1"]])
        self.assertTrue((self.state / "pids" / f"{S1}.json").exists())

    def test_a_codex_run_from_claude_names_its_parent(self):
        events = self.call("SessionStart", source="startup",
                           env={"CLAUDE_CODE_SESSION_ID": "11111111-0000-4000-8000-000000000001"})
        self.assertEqual([e.get("parent_hint") for e in events],
                         ["claude-code:11111111-0000-4000-8000-000000000001"])

    def test_subagents_are_open_between_start_and_stop(self):
        self.call("SessionStart", source="startup")
        self.call("SubagentStart", agent_id=S1, agent_type="worker", turn_id="turn-a")
        self.assertEqual(self.status().open, sorted([SID["T1"], SID["S1"]]))
        self.call("SubagentStop", agent_id=S1, agent_type="worker", turn_id="turn-a",
                  last_assistant_message="zz-canary-hook-last-message")
        self.assertEqual(self.status().open, [SID["T1"]])
        self.assertNotIn("zz-canary", json.dumps(self.spooled()))

    def test_the_hook_prints_nothing_and_never_fails(self):
        env = dict(os.environ, VT_HOME=str(self.tmp / "vthome"), VT_HOST=HOST, PYTHONDONTWRITEBYTECODE="1")
        for stdin in ("not json at all", json.dumps({"hook_event_name": "Stop"}), ""):
            done = subprocess.run([sys.executable, "-m", "vt_adapters.codex", "hook"], input=stdin, text=True,
                                  capture_output=True, cwd=REPO, env=env, timeout=60)
            self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""), stdin)


@unittest.skipUnless(Path("/proc/self/stat").exists(), "needs /proc")
class RealParentChainTest(unittest.TestCase):
    """The SessionStart hook walks the REAL parent chain: a process named ``codex`` (python through a symlink of that
    name, so no Codex runs) starts the hook through ``sh -c``, as Codex does, and stays up; the hook must record that
    process's pid and start time, poll must list it open while it runs, and not once it has exited."""

    def test_the_hook_finds_the_codex_process_through_a_shell(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "bin").mkdir()
            os.symlink(sys.executable, tmp / "bin" / "codex")
            payload = json.dumps({"hook_event_name": "SessionStart", "session_id": T1, "source": "startup",
                                  "cwd": "/home/fix/robot", "transcript_path": None, "model": "m",
                                  "permission_mode": "default"})
            # WHY "; exit $?": a shell given one simple command may exec it in place; the hook must still find
            # Codex when a shell process sits between them
            agent = ("import subprocess, sys\n"
                     f"hook = subprocess.run(['sh', '-c', {sys.executable!r} + ' -m vt_adapters.codex hook; exit $?'], "
                     f"input={payload!r}, text=True, capture_output=True)\n"
                     "print('ready', hook.returncode, repr(hook.stdout), flush=True)\n"
                     "sys.stdin.readline()\n")
            env = dict(os.environ, VT_HOME=str(tmp / "vthome"), VT_HOST=HOST, PYTHONDONTWRITEBYTECODE="1",
                       PYTHONPATH=str(REPO))
            proc = subprocess.Popen([str(tmp / "bin" / "codex"), "-c", agent], cwd=REPO, env=env, text=True,
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            try:
                self.assertEqual(proc.stdout.readline().split(), ["ready", "0", "''"])
                state = tmp / "vthome" / "cursors" / "codex"
                record = live.Record.load(state / "pids" / f"{T1}.json")
                self.assertEqual(record.pid, proc.pid)
                self.assertEqual(record.start, live.proc_stat(proc.pid)[1])
                self.assertEqual(live.status([tmp / "nohome"], state, datetime.now().astimezone()).open, [SID["T1"]])
            finally:
                proc.stdin.close()
                proc.wait(timeout=30)
            self.assertEqual(live.status([tmp / "nohome"], state, datetime.now().astimezone()).open, [])


# ---------------------------------------------------------------- session-env, doctor, the CLI


class CliTest(unittest.TestCase):
    def test_session_env_names_the_session_this_process_runs_in(self):
        self.assertEqual(cli.current_session({"CODEX_THREAD_ID": S1}, [HOME]), SID["S1"])   # root from the meta
        self.assertEqual(cli.current_session({"CODEX_THREAD_ID": T1}, [HOME]), SID["T1"])
        self.assertEqual(cli.current_session({"CODEX_THREAD_ID": "abc"}, [HOME]), "codex:abc")
        self.assertIsNone(cli.current_session({}, [HOME]))

    def test_poll_from_the_command_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            done = subprocess.run([sys.executable, "-m", "vt_adapters.codex", "poll", "--codex-home", str(HOME),
                                   "--state", tmp, "--host", HOST, "--now", rules.fmt_ts(NOW),
                                   "--since", rules.fmt_ts(SINCE)], capture_output=True, text=True, cwd=REPO,
                                  env=dict(os.environ, TZ="UTC", PYTHONDONTWRITEBYTECODE="1"), timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        out = done.stdout.splitlines(keepends=True)
        self.assertEqual("".join(out[:-1]), (FIX / "expected-events.jsonl").read_text(encoding="utf-8"))
        status = json.loads(out[-1])
        self.assertEqual((status["schema"], status["name"], status["sees_all"]), ("vt-adapter/1", "codex", False))

    def test_doctor_explains_and_prints_the_opt_in_lines(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()) as out:
            cli.main(["doctor", "--json", "--codex-home", str(HOME), "--state", tmp, "--host", HOST])
        report = json.loads(out.getvalue())
        self.assertEqual((report["hooks_configured"], report["sees_all"], report["compressed_skipped"]), ([], False, 1))
        self.assertEqual(sorted(report["hooks_snippet"]["hooks"]), sorted(live.ALL_EVENTS))


# ---------------------------------------------------------------- the pieces


class UnitTest(unittest.TestCase):
    AT = datetime(2026, 10, 9, 15, 21, 5, tzinfo=UTC)

    def test_error_kinds_and_reset_times(self):
        cases = [
            ({"message": "You've hit your usage limit. ... try again at Oct 24th, 2026 6:21 PM.",
              "codex_error_info": "usage_limit_exceeded"}, "rate_limit", "2026-10-24T18:21:00Z"),
            ({"message": "You've hit your usage limit ... or try again at 9:21 AM."}, "rate_limit",
             "2026-10-10T09:21:00Z"),                                     # the next 9:21 AM after 15:21
            ({"message": "Selected model is at capacity.", "codex_error_info": "server_overloaded"}, "overloaded", None),
            ({"message": "unexpected status 401 Unauthorized: Incorrect API key"}, "auth", None),
            ({"message": '{"type":"error","status":400,"error":{"type":"invalid_request_error"}}'},
             "invalid_request", None),
            ({"message": "flagged", "codex_error_info": "cyber_policy"}, "other", None),
            ({"message": "x", "codex_error_info": {"http_connection_failed": {"status": 502}}}, "other", None),
        ]
        for error, kind, resets in cases:
            self.assertEqual(rollout.error_of(error, self.AT, UTC), {"kind": kind, "resets_at": resets}, error)

    def test_repo_ids(self):
        for url, want in [("https://github.com/Example/Robot.git", "github.com/Example/Robot"),
                          ("git@github.com:example/robot.git", "github.com/example/robot"),
                          ("ssh://git@gitlab.example.com:2222/team/tool", "gitlab.example.com/team/tool"),
                          ("https://user:secret@github.com/example/robot", "github.com/example/robot"),
                          ("https://gitlab.com/group/sub/tool.git", None), ("", None), (None, None)]:
            self.assertEqual(common.repo_from_origin(url), want, url)
        with tempfile.TemporaryDirectory() as tmp:
            main, lane = Path(tmp) / "robot", Path(tmp) / "robot-lane"
            (main / ".git" / "worktrees" / "robot-lane").mkdir(parents=True)
            (main / ".git" / "worktrees" / "robot-lane" / "commondir").write_text("../..\n")
            (lane / "src").mkdir(parents=True)
            (lane / ".git").write_text(f"gitdir: {main / '.git' / 'worktrees' / 'robot-lane'}\n")
            self.assertEqual(common.repo_of(str(lane / "src"), None),
                             {"id": "local/robot", "worktree": str(lane)})
            self.assertEqual(common.repo_of(str(main), None), {"id": "local/robot", "worktree": None})
            self.assertEqual(common.repo_of(str(lane), "git@github.com:example/robot.git"),
                             {"id": "github.com/example/robot", "worktree": str(lane)})

    def test_a_torn_line_is_read_once_it_is_complete(self):
        source = next(HOME.rglob(f"rollout-*-{E1}.jsonl")).read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            path = home / "sessions" / "2026" / "10" / "09" / "rollout-2026-10-09T16-00-00-x.jsonl"
            path.parent.mkdir(parents=True)
            cut = source.rfind(b"\n", 0, len(source) - 1) + 40           # partway into the last line
            path.write_bytes(source[:cut])
            state = Path(tmp) / "state"
            first = Poller([home], state, HOST, NOW, tz=UTC, since=SINCE).run()
            self.assertEqual([e["type"] for e in first.events].count("turn.end"), 0)
            with open(path, "ab") as handle:
                handle.write(source[cut:])
            second = Poller([home], state, HOST, NOW + timedelta(minutes=1), tz=UTC).run()
        # the completed line is the error turn end, which is also the last minute's activity
        self.assertEqual([e["type"] for e in second.events], ["turn.end", "beat"])
        self.assertEqual(lines(first.events + second.events),
                         lines([e for e in backfill().events if e["sid"] == SID["E1"]]))

    def test_an_archived_rollout_is_followed_not_read_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            shutil.copytree(HOME, home)
            state = Path(tmp) / "state"
            Poller([home], state, HOST, NOW, tz=UTC, since=SINCE).run()
            moving = next(home.rglob(f"rollout-*-{T1}.jsonl"))
            os.replace(moving, home / "archived_sessions" / moving.name)
            again = Poller([home], state, HOST, NOW + timedelta(minutes=1), tz=UTC).run()
        self.assertEqual(again.events, [])

    def test_a_file_idle_past_the_window_is_not_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            shutil.copytree(HOME, home)
            old = time.time() - 9 * 86400
            for path in home.rglob("rollout-*.jsonl"):
                os.utime(path, (old, old))
            now = datetime.now().astimezone()
            result = Poller([home], Path(tmp) / "state", HOST, now, tz=UTC).run()
            reach = Poller([home], Path(tmp) / "state2", HOST, now, tz=UTC, since=SINCE).run()
        self.assertEqual(result.events, [])
        self.assertEqual(result.stats["files"], 0)
        self.assertEqual(lines(reach.events), lines(backfill().events))   # a --since backfill reaches back

    def test_lines_longer_than_a_chunk_read_the_same(self):
        with mock.patch.object(rollout, "CHUNK", 97):     # every line spans chunks; most chunks hold no newline
            self.assertEqual(lines(backfill().events), (FIX / "expected-events.jsonl").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
