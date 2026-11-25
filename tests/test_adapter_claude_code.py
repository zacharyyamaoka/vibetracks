"""vt-adapter-claude-code (core build plan, lane B; PEP 0011 §2.3, §2.7), on synthetic fixtures only.

    python3 -m pytest -q tests/test_adapter_claude_code.py      (from the repo root)

The plan row's proofs, one test class each:

- **Golden**: on ``tests/fixtures/home/claude-fixa`` the events equal ``fixtures/spaces/home/events/<ws>/`` (the barrier's
  stand-in for this adapter), ids included, except five named differences; the status line equals its ``live.json``.
- **Canary**: planted prompt, tool, answer, card and hook strings never reach an event; the scan is mutation-tested.
- **Worked time**: the beats' worked time equals today's home (``compose.build_home``) for every session and track.
- **Cadence**: one timeline polled every 10 s, 60 s and 300 s gives the same event file.
- **Backfill liveness**: a backfill lists as running only what the fixture's /proc proves (or a running parent's
  recently active subagent, as unsure).
- **Resume**: a resumed session is live again, with its own session.start.

Every line any test produces is checked against the strict vt-event-1 schema, and the status line against vt-adapter-1.
"""

from __future__ import annotations

import ast
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import adapter_claude_replay as replay  # noqa: E402
from vibetracks.activity.derive import worked_seconds  # noqa: E402  (today's rule, the oracle)
from vibetracks.core import schema  # noqa: E402
from vt_adapters.claude_code import fold as fold_module  # noqa: E402
from vt_adapters.claude_code import reader  # noqa: E402
from vt_adapters.claude_code.cli import session_env  # noqa: E402
from vt_adapters.claude_code.fold import eid, fmt  # noqa: E402
from vt_adapters.claude_code.hook import run_hook, write_spool  # noqa: E402
from vt_adapters.claude_code.poll import Cursor, dumps, poll  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "tests" / "fixtures" / "home"
HOST = "b55e9683-7854-4121-a56a-9bae7c3ab1da"
GOLDEN = REPO / "fixtures" / "spaces" / "home" / "events" / HOST
NOW = datetime(2026, 10, 9, 19, 0, 0, tzinfo=timezone.utc).timestamp()     # 12:00 PDT, the claude-fixa clock
DOMAIN = "linux:fixture:pid:[4026531836]"
REPLAY_DOMAIN = "linux:replay:pid:[4026531836]"
EVENT = schema.validator("vt-event-1")
ADAPTER = schema.validator("vt-adapter-1")


def has_zone(name: str) -> bool:
    """Whether this Python has the IANA zone (Windows has no system database; only the tzdata package gives one)."""

    try:
        from zoneinfo import ZoneInfo  # noqa: PLC0415

        ZoneInfo(name)
    except Exception:  # noqa: BLE001 - ZoneInfoNotFoundError, or no zoneinfo at all
        return False
    return True


def sid(n: int) -> str:
    return f"claude-code:11111111-0000-4000-8000-{n:012x}"


def run(homes, now, *, base=None, backfill=True, proc_root=FIXTURES / "proc", domain=DOMAIN, ask_text=False):
    """One poll, as the CLI runs it; returns (event lines, status line, stdout)."""

    out = io.StringIO()
    poll([Path(h) for h in homes], now=now, host=HOST, base=Path(base) if base else None, backfill=backfill,
         proc_root=proc_root, pid_domain=domain, ask_text=ask_text, out=out)
    text = out.getvalue()
    rows = [json.loads(line) for line in text.splitlines()]
    return rows[:-1], rows[-1], text


def assert_valid(test: unittest.TestCase, lines: list[dict], status: dict) -> None:
    for line in lines:
        problems = EVENT.errors(line)
        test.assertEqual(problems, [], f"{line['type']} {line['id']}: {problems}")
    test.assertEqual(ADAPTER.errors(status), [], status)


def copy_fixture(root: Path) -> tuple[Path, Path]:
    for name in ("claude-fixa", "proc"):
        shutil.copytree(FIXTURES / name, root / name, copy_function=shutil.copy)
    return root / "claude-fixa", root / "proc"


# ------------------------------------------------------------------------------------------------ golden


class GoldenTest(unittest.TestCase):
    """The barrier wrote ``fixtures/spaces/home/events/<ws>/`` with a stand-in reader for this lane (make_spaces.py
    says: "Lane B's own golden compares its events with these modulo id"). The ids match too, except where a named
    difference changes the key."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.lines, cls.status, _ = run([FIXTURES / "claude-fixa"], NOW, ask_text=True)
        cls.gold = [json.loads(line) for name in sorted(GOLDEN.glob("*.jsonl")) for line in name.read_text().splitlines()]
        cls.live = json.loads((GOLDEN / "live.json").read_text())

    def test_valid(self) -> None:
        assert_valid(self, self.lines, self.status)

    def test_status_line_equals_the_golden_live_file(self) -> None:
        mine = self.live["adapters"][0]
        self.assertEqual(self.status["open"], mine["open"])
        self.assertEqual(self.status["unsure"], mine["unsure"])
        self.assertEqual((self.status["ok"], self.status["problem"], self.status["sees_all"]), (True, None, True))
        self.assertEqual(self.status["session_env"], "CLAUDE_CODE_SESSION_ID")

    def test_events_equal_the_golden_except_the_named_differences(self) -> None:
        home = shlex.quote(str(FIXTURES / "claude-fixa"))
        ended = {e["sid"]: e["ts"] for e in self.lines if e["type"] == "session.end"}
        mine, extra_turn_ends = [], []
        for line in self.lines:
            line = json.loads(json.dumps(line))
            if line["type"] == "turn.end" and line["sid"] in ended:
                # Named difference 5: an ended session's open turn is closed at its last agent entry (the stand-in
                # left it open), so polling before and after the process exits gives the same lines.
                self.assertEqual((line["outcome"], line["ts"]), ("done", ended[line["sid"]]))
                extra_turn_ends.append(line["sid"])
                continue
            if line["type"] == "session.start":
                self.assertEqual(line.pop("entrypoint"), "claude-desktop")              # 1: entrypoint is sent
                for link in line.get("open", []):
                    if "command" in link:                                               # 2: today's resume form
                        self.assertTrue(link["command"].startswith(f"CLAUDE_CONFIG_DIR={home} claude --resume "))
                        link["command"] = link["command"].replace(f"CLAUDE_CONFIG_DIR={home} ", "")
                line.pop("id")                                                          # 3: key is the first line
            if line["type"] == "ask.open" and line["src"] == "claude-code/status":
                self.assertRegex(line["ask"], r"^status-1001-\d{13}$")                  # 4: the ask id has its time
                line["ask"] = "status-1001-waiting"
                line.pop("id")
            mine.append(line)
        gold = []
        for line in self.gold:
            line = dict(line)
            if line["type"] == "session.start" or (line["type"] == "ask.open" and line["src"] == "claude-code/status"):
                line.pop("id")
            gold.append(line)
        self.assertEqual(sorted(extra_turn_ends), [sid(3), sid(5), sid(11)])
        key = lambda line: json.dumps(line, sort_keys=True)  # noqa: E731
        self.assertEqual(sorted(map(key, mine)), sorted(map(key, gold)))
        same_id = {e["id"] for e in self.gold} & {e["id"] for e in self.lines}
        self.assertEqual(len(same_id), len(self.gold) - 7)   # all but the 6 live sessions' starts and the status ask

    def test_session_start_keys(self) -> None:
        """Named difference 3: the first incarnation is keyed on the transcript's first line, so a session polled while
        running and backfilled after it exits mints the same start id."""

        start = next(e for e in self.lines if e["type"] == "session.start" and e["sid"] == sid(7))
        self.assertEqual(start["id"], eid(sid(7), "session.start", "2026-10-09T15:59:00Z"))


# ------------------------------------------------------------------------------------------------ canary


class CanaryTest(unittest.TestCase):
    """The replay world plants ``VTCANARY-*`` strings in every field the PEP forbids: prompts (text and list), the
    queued-prompt and last-prompt lines, thinking, assistant text, tool input (command, file path), tool output
    (tool_result, stdout), a question's text and options, the API-error card, the stop hook's command and output, a
    scheduled-task prompt, a system reminder, a subagent's task prompt and the session file's socket path."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        cls.home, cls.proc = root / "claude-replay", root / "proc"
        replay.Materializer(replay.build(), cls.home, cls.proc).to(replay.T_END)
        planted = "".join(p.read_text() for p in cls.home.rglob("*.json*"))
        cls.planted = set(re.findall(r"VTCANARY-[A-Z]+", planted))

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def poll(self, ask_text: bool = False) -> str:
        lines, status, text = run([self.home], replay.T_END.timestamp(), proc_root=self.proc, domain=REPLAY_DOMAIN,
                                  ask_text=ask_text)
        assert_valid(self, lines, status)
        self.assertGreater(len(lines), 100)
        return text

    def test_the_fixture_plants_every_kind(self) -> None:
        self.assertEqual(self.planted, {f"VTCANARY-{k}" for k in (
            "QUEUE", "PROMPT", "THINK", "TOOLIN", "PATH", "TOOLOUT", "STDOUT", "REPLY", "HOOKCMD", "HOOKOUT",
            "REMINDER", "QUESTION", "OPTION", "DESC", "ANSWER", "SCHEDULED", "SUBPROMPT", "CARD", "SOCK")})

    def test_no_canary_reaches_an_event(self) -> None:
        self.assertEqual(re.findall(r"VTCANARY-[A-Z]+", self.poll()), [])

    def test_ask_text_opt_in_sends_only_the_question(self) -> None:
        self.assertEqual(set(re.findall(r"VTCANARY-[A-Z]+", self.poll(ask_text=True))), {"VTCANARY-QUESTION"})

    def test_the_scan_goes_red_when_a_field_leaks(self) -> None:
        """Mutation: the question label carries the question's text. The same scan must catch it."""

        def leaky(item):
            label, text = original(item)
            return (text or label)[:40], text

        original = fold_module._question
        with mock.patch.object(fold_module, "_question", leaky):
            leaked = re.findall(r"VTCANARY-[A-Z]+", self.poll())
        self.assertIn("VTCANARY-QUESTION", leaked)


# ------------------------------------------------------------------------------------------------ worked time


class WorkedTimeTest(unittest.TestCase):
    """PEP 0011 §2.3: worked time is today's 15-minute gap rule over the union of every beat's t0 and t1, and one beat
    per minute reproduces today's number exactly. The oracle is today's home on the same fixture."""

    def test_beats_reproduce_todays_worked_time(self) -> None:
        from vibetracks.home.compose import build_home  # noqa: PLC0415

        doc = build_home(FIXTURES / "workspace", claude_homes=[FIXTURES / "claude-fixa"], proc_root=FIXTURES / "proc",
                         now=NOW, projection={"schema": "vibetracks-dashboard/1", "tracks": []}, needs={})
        lines, _, _ = run([FIXTURES / "claude-fixa"], NOW)
        points: dict[str, list[float]] = {}
        for line in lines:
            if line["type"] == "beat":
                for key in ("t0", "t1"):
                    points.setdefault(line["sid"], []).append(datetime.fromisoformat(line[key].replace("Z", "+00:00")).timestamp())

        def union(session_ids: list[str]) -> list[float]:
            sids = [f"claude-code:{s}" for s in session_ids]
            return [t for s, ts in points.items() for t in ts if s in sids or s.split("/")[0] in sids]

        checked = 0
        tracks = [t for project in doc["projects"] for t in project["tracks"]]
        for track in tracks + [{"id": "other", "sessions": doc["other_sessions"], "worked": None}]:
            for session in track["sessions"]:
                times = union([session["id"]])
                self.assertEqual(worked_seconds(times, NOW - 86400, NOW), session["worked"]["h24_s"], session["id"])
                self.assertEqual(worked_seconds(times, NOW - 7 * 86400, NOW), session["worked"]["d7_s"], session["id"])
                checked += 1
            if track["worked"] is not None:
                times = union([s["id"] for s in track["sessions"]])
                self.assertEqual(worked_seconds(times, NOW - 86400, NOW), track["worked"]["h24_s"], track["id"])
                self.assertEqual(worked_seconds(times, NOW - 7 * 86400, NOW), track["worked"]["d7_s"], track["id"])
        self.assertEqual(checked, 9)
        self.assertEqual(next(t for t in tracks if t["id"] == "t-subagent")["worked"]["h24_s"], 4560)


# ------------------------------------------------------------------------------------------------ cadence


class CadenceTest(unittest.TestCase):
    """PEP 0011 §2.3: "A test polls one fixture at three cadences and gets byte-identical files." The file is what a
    reader keeps: lines deduped on id (first wins), sorted by (ts, id). Within one poll the adapter sorts by time, but
    an event can only be seen once its cause exists (a beat when its minute closes, an end when the process is gone),
    so the arrival order across polls differs by cadence; the content may not, and no id may come back changed."""

    CADENCES = (10, 60, 300)

    @classmethod
    def setUpClass(cls) -> None:
        cls.world = replay.build()
        cls.files: dict[int, str] = {}
        cls.raw: dict[int, list[str]] = {}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # WHY one path for every cadence: the resume command names the home, so a per-cadence temp dir would
            # differ in exactly those bytes.
            home, proc, base = root / "claude-replay", root / "proc", root / "vt"
            for cadence in cls.CADENCES:
                for folder in (home, proc, base):
                    shutil.rmtree(folder, ignore_errors=True)
                world = replay.Materializer(cls.world, home, proc)
                emitted: list[str] = []
                when = replay.T0
                while when <= replay.T_END:
                    world.to(when)
                    lines, status, _ = run([home], when.timestamp(), base=base, backfill=False, proc_root=proc,
                                           domain=REPLAY_DOMAIN)
                    emitted += [dumps(line) for line in lines]
                    when += timedelta(seconds=cadence)
                cls.raw[cadence] = emitted
                kept: dict[str, str] = {}
                for text in emitted:
                    kept.setdefault(json.loads(text)["id"], text)
                ordered = sorted(kept.values(), key=lambda t: (json.loads(t)["ts"], json.loads(t)["id"]))
                cls.files[cadence] = "".join(t + "\n" for t in ordered)

    def test_byte_identical(self) -> None:
        digests = {c: hashlib.sha256(text.encode()).hexdigest()[:12] for c, text in self.files.items()}
        self.assertEqual(len(set(self.files.values())), 1, digests)

    def test_no_id_comes_back_changed(self) -> None:
        for cadence, emitted in self.raw.items():
            seen: dict[str, str] = {}
            for text in emitted:
                first = seen.setdefault(json.loads(text)["id"], text)
                self.assertEqual(first, text, f"cadence {cadence}")

    def test_the_timeline_is_read_as_it_happened(self) -> None:
        lines = [json.loads(t) for t in self.files[10].splitlines()]
        for line in lines:
            self.assertEqual(EVENT.errors(line), [], line)
        a, b, c = (f"claude-code:{x}" for x in (replay.A, replay.B, replay.C))
        sub = f"{a}/{replay.SUB}"

        def of(sid_, kind):
            return [e for e in lines if e["sid"] == sid_ and e["type"] == kind]

        # one turn per promptId: status flips never make a turn
        self.assertEqual([e["turn"] for e in of(a, "turn.start")], ["p-1", "p-2", "p-3", "p-4", "p-5"])
        self.assertEqual([e["by"] for e in of(a, "turn.start")], ["human", "human", "schedule", "human", "human"])
        self.assertEqual([(e["turn"], e["outcome"]) for e in of(a, "turn.end")],
                         [("p-1", "done"), ("p-2", "done"), ("p-3", "error"), ("p-4", "interrupted"), ("p-5", "done")])
        self.assertEqual(of(a, "turn.end")[2]["error"], {"kind": "rate_limit", "resets_at": "2026-10-09T15:00:00Z"})
        # the resume is a second incarnation; the first ended unknown (a clean exit deletes the file) at its last entry
        starts = of(a, "session.start")
        self.assertEqual([s["ts"] for s in starts], ["2026-10-09T10:01:05Z", "2026-10-09T12:00:00Z"])
        self.assertEqual([s["model"] for s in starts], ["claude-opus-5-5", "claude-sonnet-5-5"])
        self.assertEqual([(e["ts"], e["reason"]) for e in of(a, "session.end")], [("2026-10-09T11:39:36Z", "unknown")])
        updates = of(a, "session.update")
        self.assertEqual([sorted(set(u) & {"branch", "model", "title"}) for u in updates], [["branch"], ["title"], ["model"]])
        # the question and the two permission spells
        asks = [(e["type"], e["src"].split("/")[1], e.get("kind") or e.get("how")) for e in lines
                if e["sid"] == a and e["type"].startswith("ask.")]
        self.assertEqual(asks, [("ask.open", "log", "question"), ("ask.close", "log", "answered"),
                                ("ask.open", "status", "permission"), ("ask.close", "status", "unknown"),
                                ("ask.open", "status", "permission"), ("ask.close", "status", "unknown")])
        # the subagent, its own turn, no session.end
        self.assertEqual(of(sub, "session.start")[0]["parent"], a)
        self.assertEqual([e["outcome"] for e in of(sub, "turn.end")], ["done"])
        self.assertEqual(of(sub, "session.end"), [])
        # /clear: C continues B in the same process; B ended unknown; C crashed while busy
        self.assertEqual(of(c, "session.start")[0]["prev"], b)
        self.assertEqual([e["reason"] for e in of(b, "session.end")], ["unknown"])
        self.assertEqual([(e["turn"], e["outcome"]) for e in of(c, "turn.end")], [("r-1", "done"), ("r-2", "interrupted")])
        self.assertEqual([(e["ts"], e["reason"]) for e in of(c, "session.end")], [("2026-10-09T11:14:06Z", "gone")])
        self.assertGreater(len([e for e in lines if e["type"] == "beat"]), 100)
        self.assertEqual(re.findall(r"VTCANARY-[A-Z]+", self.files[10]), [])


# ------------------------------------------------------------------------------------------------ liveness


class LivenessTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.home, self.proc = copy_fixture(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def edit(self, pid: int, **changes) -> None:
        path = self.home / "sessions" / f"{pid}.json"
        data = json.loads(path.read_text())
        for key, value in changes.items():
            if value is None:
                data.pop(key, None)
            else:
                data[key] = value
        path.write_text(json.dumps(data))

    def test_backfill_lists_only_what_proc_proves(self) -> None:
        lines, status, _ = run([self.home], NOW, proc_root=self.proc)
        assert_valid(self, lines, status)
        proved = set()
        for path in (self.home / "sessions").glob("*.json"):
            data = json.loads(path.read_text())
            if reader.proc_start(data["pid"], self.proc) == str(data["procStart"]):
                proved.add(f"claude-code:{data['sessionId']}")
        self.assertEqual(set(status["open"]), proved)
        self.assertEqual(len(proved), 6)
        self.assertEqual(status["unsure"], [f"{sid(7)}/a1b2c3d4e5f60718"])   # a running parent's active subagent
        transcripts = {e["sid"] for e in lines}
        self.assertTrue({sid(3), sid(5), sid(11)} <= transcripts)                # ended: history, never live
        self.assertFalse({sid(3), sid(5), sid(11), sid(9), sid(10)} & set(status["open"] + status["unsure"]))

    def test_an_empty_proc_lists_nothing(self) -> None:
        empty = self.root / "empty-proc"
        empty.mkdir()
        lines, status, _ = run([self.home], NOW, proc_root=empty)
        self.assertEqual((status["open"], status["unsure"]), ([], []))
        reasons = sorted(e["reason"] for e in lines if e["type"] == "session.end")
        self.assertEqual(reasons, ["gone"] * 6 + ["unknown"] * 3)   # a file left behind says the process died

    def test_a_pid_without_proof_is_unsure(self) -> None:
        self.edit(1001, procStart=None)
        _, status, _ = run([self.home], NOW, proc_root=self.proc)
        self.assertIn(sid(1), status["unsure"])
        self.assertNotIn(sid(1), status["open"])

    def test_a_foreign_pid_domain_is_not_mine(self) -> None:
        self.edit(1002, pidDomain="linux:another-machine:pid:[4026531836]")
        lines, status, _ = run([self.home], NOW, proc_root=self.proc)
        self.assertNotIn(sid(2), status["open"] + status["unsure"])
        mine = [e["type"] for e in lines if e["sid"] == sid(2)]
        self.assertIn("session.start", mine)          # its transcript is still history
        self.assertNotIn("session.end", mine)         # but this host never ends it

    def test_windows_alive_is_unsure_and_gone_is_dead(self) -> None:
        session = reader.read_session_files([self.home])[0][0]
        with mock.patch.object(reader, "_windows_alive", return_value=True):
            self.assertEqual(reader.verify(session, self.proc, None, platform="win32"), "unsure")
        with mock.patch.object(reader, "_windows_alive", return_value=False):
            self.assertEqual(reader.verify(session, self.proc, None, platform="win32"), "dead")

    # ---- macOS: no /proc; the session file's procStart is `ps -o lstart=` with its whitespace collapsed
    MAC_START = "Mon Oct 26 00:39:08 2026"

    def mac_session(self, **changes) -> "reader.SessionFile":
        session = reader.read_session_files([self.home])[0][0]
        session.pid_domain, session.proc_start = "darwin", self.MAC_START
        for key, value in changes.items():
            setattr(session, key, value)
        return session

    @staticmethod
    def ps_says(stdout: str = "", code: int = 0, stderr: str = "", error: Exception | None = None):
        calls = []

        def runner(argv, **kwargs):
            calls.append((argv, kwargs))
            if error is not None:
                raise error
            return subprocess.CompletedProcess(argv, code, stdout, stderr)
        runner.calls = calls
        return runner

    def test_my_pid_domain_on_a_mac_is_darwin_and_linux_is_untouched(self) -> None:
        self.assertEqual(reader.my_pid_domain(self.proc, self.root / "no-machine-id", platform="darwin"), "darwin")
        self.assertIsNone(reader.my_pid_domain(self.proc, self.root / "no-machine-id", platform="linux"))
        machine = self.root / "machine-id"
        machine.write_text("abc123\n")
        (self.proc / "self" / "ns").mkdir(parents=True)
        os.symlink("pid:[4026531836]", self.proc / "self" / "ns" / "pid")
        self.assertEqual(reader.my_pid_domain(self.proc, machine, platform="linux"), "linux:abc123:pid:[4026531836]")

    def test_a_mac_session_whose_ps_start_matches_is_open(self) -> None:
        for stdout in (f"{self.MAC_START}\n", f"  {self.MAC_START}  \n", "Mon Oct 26 00:39:08 2026"):
            with self.subTest(stdout=stdout):
                runner = self.ps_says(stdout)
                self.assertEqual(reader.verify(self.mac_session(), self.root / "no-proc", "darwin", "darwin", ps=runner),
                                 "open")
        argv, kwargs = runner.calls[0]
        self.assertEqual(argv[:3], ["ps", "-o", "lstart="])
        self.assertEqual(argv[-2:], ["-p", str(self.mac_session().pid)])
        self.assertEqual((kwargs["env"]["TZ"], kwargs["env"]["LC_ALL"]), ("UTC", "C"))   # the form the file carries

    def test_a_mac_ps_start_with_a_padded_day_is_collapsed_before_comparing(self) -> None:
        session = self.mac_session(proc_start="Tue Oct 6 09:05:01 2026")
        self.assertEqual(reader.verify(session, self.root / "no-proc", "darwin", "darwin",
                                       ps=self.ps_says("Tue Oct  6 09:05:01 2026\n")), "open")

    def test_a_mac_pid_that_is_gone_is_dead(self) -> None:
        self.assertEqual(reader.verify(self.mac_session(), self.root / "no-proc", "darwin", "darwin",
                                       ps=self.ps_says("", code=1)), "dead")

    def test_a_mac_pid_with_another_start_time_is_a_reused_pid_so_dead(self) -> None:
        self.assertEqual(reader.verify(self.mac_session(), self.root / "no-proc", "darwin", "darwin",
                                       ps=self.ps_says("Tue Oct 27 08:00:00 2026\n")), "dead")

    def test_any_other_ps_failure_on_a_mac_is_unsure(self) -> None:
        for label, runner in (("no ps binary", self.ps_says(error=FileNotFoundError("ps"))),
                              ("timeout", self.ps_says(error=subprocess.TimeoutExpired("ps", 5))),
                              ("ps error", self.ps_says("", code=2, stderr="ps: Operation not permitted")),
                              ("ps error with output", self.ps_says(f"{self.MAC_START}\n", code=2))):
            with self.subTest(label):
                self.assertEqual(reader.verify(self.mac_session(), self.root / "no-proc", "darwin", "darwin", ps=runner),
                                 "unsure")

    def test_a_mac_pid_without_a_recorded_start_is_unsure_not_open(self) -> None:
        self.assertEqual(reader.verify(self.mac_session(proc_start=None), self.root / "no-proc", "darwin", "darwin",
                                       ps=self.ps_says(f"{self.MAC_START}\n")), "unsure")

    def test_a_linux_file_on_a_mac_is_foreign(self) -> None:
        session = self.mac_session(pid_domain="linux:another-machine:pid:[4026531836]")
        self.assertEqual(reader.verify(session, self.root / "no-proc", "darwin", "darwin", ps=self.ps_says("")), "foreign")

    def test_a_fixture_proc_root_beats_the_host_being_a_mac(self) -> None:
        """Found on a Mac 2026-10-25: 28 tests failed because the host's darwin sent a fixture's fake pids to the real
        ps. An explicit platform= wins; otherwise an existing proc_root wins; otherwise darwin asks ps."""

        proved = [s for s in reader.read_session_files([self.home])[0]
                  if reader.verify(s, self.proc, None, platform="linux") == "open"]
        self.assertTrue(proved)
        everything_dead = self.ps_says("", code=1)
        with mock.patch.object(sys, "platform", "darwin"):
            for session in proved:
                self.assertEqual(reader.verify(session, self.proc, None, ps=everything_dead), "open")
                self.assertEqual(reader.verify(session, self.root / "no-proc", None, ps=everything_dead), "dead",
                                 "no proc_root here: darwin asks ps")
        self.assertEqual(len(everything_dead.calls), len(proved), "ps was asked only where there was no proc_root")

    def test_an_explicit_darwin_platform_asks_ps_even_when_proc_root_exists(self) -> None:
        session = reader.read_session_files([self.home])[0][0]
        runner = self.ps_says("", code=1)
        self.assertEqual(reader.verify(session, self.proc, None, platform="darwin", ps=runner), "dead")
        self.assertEqual(len(runner.calls), 1)

    def test_a_whole_mac_poll_lists_what_ps_proves_open(self) -> None:
        """The reported failure: on a Mac every live session read unsure, so open was 0."""

        files = reader.read_session_files([self.home])[0]
        starts = {}
        for n, session in enumerate(files):
            starts[session.pid] = f"Mon Oct 26 00:{n:02d}:08 2026"
            self.edit(session.pid, pidDomain="darwin", procStart=starts[session.pid])
        alive, reused = {files[0].pid, files[1].pid}, files[3].pid          # files[2] is gone

        def fake_ps(pid: int, runner=None):
            return starts[pid] if pid in alive else ("Tue Oct 27 08:00:00 2026" if pid == reused else "")
        out = io.StringIO()
        with mock.patch.object(reader, "ps_lstart", fake_ps):
            poll([self.home], now=NOW, host=HOST, base=None, backfill=True, proc_root=self.root / "no-proc",
                 pid_domain="darwin", out=out, platform="darwin")
        status = json.loads(out.getvalue().splitlines()[-1])
        self.assertEqual(set(status["open"]), {f"claude-code:{s.native}" for s in files if s.pid in alive})
        self.assertEqual(status["unsure"], [])
        for dead in (files[2], files[3]):
            self.assertNotIn(f"claude-code:{dead.native}", status["open"] + status["unsure"])

    def test_a_process_that_starts_with_its_first_line_is_the_first_incarnation(self) -> None:
        """A headless or SDK run writes its prompt the moment it starts, and its session file may say it started a
        little after that line. Found on real transcripts 2026-10-20: such sessions never started and held every
        event back."""

        for offset in (-0.4, 0.0, 0.4, 3.0):
            with self.subTest(offset=offset):
                first = datetime(2026, 10, 9, 17, 29, 0, tzinfo=timezone.utc).timestamp()   # session 2's prompt
                self.edit(1002, startedAt=int((first + offset) * 1000))
                lines, status, _ = run([self.home], NOW, proc_root=self.proc)
                mine = [e for e in lines if e["sid"] == sid(2)]
                starts = [e for e in mine if e["type"] == "session.start"]
                self.assertEqual(len(starts), 1)
                self.assertEqual(starts[0]["open"][0]["href"], "claude://code/continue?session=local_fix_1002")
                self.assertEqual(len([e for e in mine if e["type"] == "beat"]), 17)   # 16 actions and the limit card
                self.assertIn(sid(2), status["open"])

    def test_without_sessions_folders_nothing_ends_by_absence(self) -> None:
        shutil.rmtree(self.home / "sessions")
        lines, status, _ = run([self.home], NOW, proc_root=self.proc)
        self.assertFalse(status["sees_all"])
        self.assertEqual([e for e in lines if e["type"] == "session.end"], [])

    def test_a_resumed_session_is_live_again(self) -> None:
        base = self.root / "vt"
        first, status, _ = run([self.home], NOW, base=base, backfill=False, proc_root=self.proc)
        self.assertEqual([e["reason"] for e in first if e["sid"] == sid(3) and e["type"] == "session.end"], ["unknown"])
        self.assertNotIn(sid(3), status["open"])
        # A new process resumes session 3 a minute later and works for a few minutes.
        started = NOW + 60
        transcript = next((self.home / "projects").glob("*/11111111-0000-4000-8000-000000000003.jsonl"))
        rows = [json.loads(line) for line in transcript.read_text().splitlines()]
        last = dict(next(r for r in reversed(rows) if r.get("type") == "assistant"))
        prompt = dict(next(r for r in rows if r.get("type") == "user"), promptId="p-2", timestamp=fmt(NOW + 120))
        compact = {"separators": (",", ":")}   # as Claude Code writes its lines
        with open(transcript, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(prompt, **compact) + "\n")
            for k in range(6):
                handle.write(json.dumps(dict(last, timestamp=fmt(NOW + 150 + 30 * k)), **compact) + "\n")
        data = json.loads((self.home / "sessions" / "1001.json").read_text())
        data.update({"pid": 1010, "sessionId": "11111111-0000-4000-8000-000000000003", "procStart": "5000010",
                     "startedAt": int(started * 1000), "status": "busy", "hostSessionId": "local_fix_1010"})
        data.pop("bridgeSessionId", None)
        data.pop("waitingFor", None)
        (self.home / "sessions" / "1010.json").write_text(json.dumps(data))
        (self.proc / "1010").mkdir()
        (self.proc / "1010" / "stat").write_text((self.proc / "1001" / "stat").read_text().replace("1001", "1010")
                                                 .replace("5000001", "5000010"))
        second, status, _ = run([self.home], NOW + 600, base=base, backfill=False, proc_root=self.proc)
        assert_valid(self, second, status)
        self.assertIn(sid(3), status["open"])
        start = next(e for e in second if e["sid"] == sid(3) and e["type"] == "session.start")
        self.assertEqual((start["id"], start["ts"]), (eid(sid(3), "session.start", fmt(started)), fmt(started)))
        self.assertEqual(start["open"][0]["href"], "claude://code/continue?session=local_fix_1010")
        self.assertIn("p-2", [e.get("turn") for e in second if e["sid"] == sid(3) and e["type"] == "turn.start"])
        self.assertEqual([e for e in second if e["sid"] == sid(3) and e["type"] == "session.end"], [])
        # A backfill at the same moment reads the same history for session 3 as the two polls did.
        polled = sorted(dumps(e) for e in first + second if e["sid"] == sid(3))
        backfilled, _, _ = run([self.home], NOW + 600, proc_root=self.proc)
        self.assertEqual(sorted(dumps(e) for e in backfilled if e["sid"] == sid(3)), polled)
        # The resumed process exits: that incarnation ends at its last entry.
        (self.home / "sessions" / "1010.json").unlink()
        shutil.rmtree(self.proc / "1010")
        third, status, _ = run([self.home], NOW + 1200, base=base, backfill=False, proc_root=self.proc)
        ends = [e for e in third if e["sid"] == sid(3) and e["type"] == "session.end"]
        self.assertEqual([(e["id"], e["ts"]) for e in ends], [(eid(sid(3), "session.end", fmt(started)), fmt(NOW + 300))])
        self.assertNotIn(sid(3), status["open"])

    def test_a_waiting_reason_change_closes_the_synthetic_ask(self) -> None:
        base = self.root / "vt"
        first, _, _ = run([self.home], NOW, base=base, backfill=False, proc_root=self.proc)
        opened = [e for e in first if e["type"] == "ask.open" and e["src"] == "claude-code/status"]
        self.assertEqual([(e["sid"], e["kind"]) for e in opened], [(sid(1), "input")])
        self.edit(1001, waitingFor="permission prompt", statusUpdatedAt=int((NOW + 30) * 1000))
        second, _, _ = run([self.home], NOW + 40, base=base, backfill=False, proc_root=self.proc)
        self.assertEqual([(e["type"], e.get("kind") or e.get("how"), e["ts"]) for e in second if e["sid"] == sid(1)],
                         [("ask.close", "unknown", fmt(NOW + 30)), ("ask.open", "permission", fmt(NOW + 30))])
        self.edit(1001, status="busy", waitingFor=None, statusUpdatedAt=int((NOW + 50) * 1000))
        third, _, _ = run([self.home], NOW + 60, base=base, backfill=False, proc_root=self.proc)
        self.assertEqual([(e["type"], e.get("how")) for e in third if e["sid"] == sid(1)], [("ask.close", "unknown")])
        self.assertEqual([e for e in third if e["type"] == "turn.start"], [])   # a status flip is never a turn


# ------------------------------------------------------------------------------------------------ API errors


class ErrorsTest(unittest.TestCase):
    """``parse_reset`` and the error kinds moved here from derive.py; the same card forms test_home_rules.py pins."""

    @unittest.skipUnless(has_zone("America/Vancouver"), "no IANA zone database here (Windows without tzdata): "
                                                         "parse_reset reads the card in this machine's own zone then")
    def test_parse_reset_reads_both_card_forms(self) -> None:
        from vt_adapters.claude_code.errors import parse_reset  # noqa: PLC0415

        def ts(value: str) -> float:
            return datetime.fromisoformat(value).timestamp()

        at = ts("2026-10-09T11:20:00-07:00")
        self.assertEqual(parse_reset("You've hit your session limit · resets 5:20pm (America/Vancouver)", at),
                         ts("2026-10-09T17:20:00-07:00"))
        self.assertEqual(parse_reset("You've hit your session limit · resets 2am (America/Vancouver)", at),
                         ts("2026-10-10T02:00:00-07:00"))
        self.assertEqual(parse_reset("You've hit your weekly limit · resets Oct 11, 9pm (America/Vancouver)", at),
                         ts("2026-10-11T21:00:00-07:00"))
        self.assertIsNone(parse_reset("Prompt is too long", at))

    def test_kinds_map_to_the_schema(self) -> None:
        from vt_adapters.claude_code.errors import error_kind  # noqa: PLC0415

        self.assertEqual([error_kind(k) for k in ("rate_limit", "authentication_failed", "server_error",
                                                   "invalid_request", "unknown", None)],
                         ["rate_limit", "auth", "overloaded", "invalid_request", "other", "other"])

    @unittest.skipUnless(has_zone("America/Vancouver"), "no IANA zone database here (Windows without tzdata): the "
                                                         "card's reset is read in this machine's own zone then")
    def test_a_card_without_quota_limits_still_gives_its_reset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home, proc = copy_fixture(Path(tmp))
            transcript = next((home / "projects").glob("*/11111111-0000-4000-8000-000000000002.jsonl"))
            rows = [json.loads(line) for line in transcript.read_text().splitlines()]
            for row in rows:
                row.pop("quotaLimits", None)
                if row.get("isApiErrorMessage"):
                    row["error"] = "authentication_failed"
            transcript.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows))
            lines, _, text = run([home], NOW, proc_root=proc)
            end = next(e for e in lines if e["sid"] == sid(2) and e["type"] == "turn.end")
            self.assertEqual(end["error"], {"kind": "auth", "resets_at": "2026-10-10T00:20:00Z"})
            self.assertNotIn("session limit", text)       # the card's text is read, never sent


# ------------------------------------------------------------------------------------------------ /clear via the hook


class HookTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_clear_links_prev_even_when_no_poll_saw_the_old_session(self) -> None:
        world = replay.build()
        home, proc, base = self.root / "claude-replay", self.root / "proc", self.root / "vt"
        replay.Materializer(world, home, proc).to(replay.T_END)
        payload = {"session_id": replay.B, "transcript_path": str(home / f"projects/-home-r-beta/{replay.B}.jsonl")}
        with mock.patch.dict(os.environ, {"CLAUDE_PID": "2002"}):
            ended = run_hook(dict(payload, hook_event_name="SessionEnd", reason="clear"), base=base, host=HOST,
                             now=replay.at(50).timestamp(), proc_root=str(proc))
            run_hook({"hook_event_name": "SessionStart", "source": "clear", "session_id": replay.C,
                      "transcript_path": str(home / f"projects/-home-r-beta/{replay.C}.jsonl")},
                     base=base, host=HOST, proc_root=str(proc))
        self.assertEqual([(e["type"], e["reason"], e["src"]) for e in ended], [("session.end", "exit", "claude-code/hook")])
        for line in ended:
            self.assertEqual(EVENT.errors(line), [])
        # The hook's end has the id log mode mints for that incarnation, so readers keep one.
        lines, _, _ = run([home], replay.T_END.timestamp(), base=base, backfill=False, proc_root=proc, domain=REPLAY_DOMAIN)
        log_end = next(e for e in lines if e["sid"] == f"claude-code:{replay.B}" and e["type"] == "session.end")
        self.assertEqual(log_end["id"], ended[0]["id"])
        start = next(e for e in lines if e["sid"] == f"claude-code:{replay.C}" and e["type"] == "session.start")
        self.assertEqual(start["prev"], f"claude-code:{replay.B}")
        spooled = write_spool(base / "spool", ended)
        self.assertTrue(spooled.name.startswith("claude-code-") and spooled.suffix == ".jsonl")
        self.assertEqual([json.loads(l) for l in spooled.read_text().splitlines()], ended)

    def test_a_hook_never_writes_outside_the_cursor_folder(self) -> None:
        self.assertEqual(run_hook({"hook_event_name": "SessionEnd", "session_id": "../../etc/x", "reason": "clear"},
                                  base=self.root, host=HOST), [])
        self.assertFalse((self.root / "cursors").exists())


# ------------------------------------------------------------------------------------------------ the CLI, the seams


class CliTest(unittest.TestCase):
    def cli(self, *args: str, stdin: str = "", env: dict | None = None) -> subprocess.CompletedProcess:
        environ = dict(os.environ, PYTHONPATH=str(REPO), PYTHONDONTWRITEBYTECODE="1", **(env or {}))
        return subprocess.run([sys.executable, "-m", "vt_adapters.claude_code", *args], input=stdin, text=True,
                              capture_output=True, env=environ, cwd=tempfile.gettempdir(), timeout=60)

    def test_poll_prints_events_then_one_status_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            done = self.cli("poll", "--home", str(FIXTURES / "claude-fixa"), "--proc-root", str(FIXTURES / "proc"),
                            "--pid-domain", DOMAIN, "--host", HOST, "--now", "2026-10-09T19:00:00Z", "--state-dir", tmp)
            self.assertEqual(done.returncode, 0, done.stderr)
            rows = [json.loads(line) for line in done.stdout.splitlines()]
            assert_valid(self, rows[:-1], rows[-1])
            self.assertEqual(len(rows) - 1, 142)
            self.assertTrue((Path(tmp) / "cursors" / "claude-code" / "v1" / "meta.json").is_file())
            again = self.cli("poll", "--home", str(FIXTURES / "claude-fixa"), "--proc-root", str(FIXTURES / "proc"),
                             "--pid-domain", DOMAIN, "--host", HOST, "--now", "2026-10-09T19:00:10Z", "--state-dir", tmp)
            self.assertEqual(len(again.stdout.splitlines()), 1, "a warm poll with nothing new prints only the status")

    def test_no_machine_id_is_a_problem_not_a_crash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            done = self.cli("poll", "--home", str(FIXTURES / "claude-fixa"), "--host-file", str(Path(tmp) / "none.json"),
                            "--state-dir", tmp, env={"VT_HOST": ""})
            status = json.loads(done.stdout.splitlines()[-1])
            self.assertEqual((status["ok"], ADAPTER.errors(status)), (False, []))
            self.assertIn("vt init", status["problem"])

    def test_hook_prints_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            done = self.cli("hook", "--state-dir", tmp, "--host", HOST, stdin=json.dumps({"hook_event_name": "Stop"}))
            self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))
            done = self.cli("hook", "--state-dir", tmp, "--host", HOST, stdin="not json")
            self.assertEqual((done.returncode, done.stdout), (0, ""))

    def test_session_env(self) -> None:
        info = session_env({"CLAUDE_CODE_SESSION_ID": "11111111-0000-4000-8000-000000000001",
                            "CLAUDE_CONFIG_DIR": str(FIXTURES / "claude-fixa")})
        self.assertEqual((info["sid"], info["account"], info["model"], info["env"]),
                         (sid(1), "fixa", "claude-opus-5-5", "CLAUDE_CODE_SESSION_ID"))
        self.assertIn("CLAUDE_CODE_SESSION_ID", info["clear"])
        self.assertIsNone(session_env({})["sid"])

    def test_doctor(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            done = self.cli("doctor", "--json", "--home", str(FIXTURES / "claude-fixa"), "--proc-root",
                            str(FIXTURES / "proc"), "--pid-domain", DOMAIN, "--host", HOST, "--state-dir", tmp)
            report = json.loads(done.stdout)
            self.assertEqual(done.returncode, 0)
            self.assertEqual(report["session_files"], {"total": 8, "unreadable": 0, "open": 6, "dead": 2})
            self.assertTrue(report["sees_all"])

    def test_the_adapter_never_imports_the_core(self) -> None:
        """The adapter and the core meet at the file contracts only (PEP 0010, "Layers")."""

        for path in (REPO / "vt_adapters").rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(), str(path))):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                    [node.module or ""] if isinstance(node, ast.ImportFrom) else []
                for name in names:
                    self.assertFalse(name == "vibetracks" or name.startswith("vibetracks."), f"{path}: {name}")

    def test_cursor_round_trip_writes_only_what_changed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run([FIXTURES / "claude-fixa"], NOW, base=tmp, backfill=False)
            cursor = Cursor.load(Path(tmp))
            self.assertEqual(len(cursor.folds), 11)
            self.assertTrue(all(f.held == [] for f in cursor.folds.values()))
            self.assertEqual(cursor.save(Path(tmp)), 0)            # nothing changed: nothing written
            cursor.folds[sorted(cursor.folds)[0]].lines += 1
            self.assertEqual(cursor.save(Path(tmp)), 1)            # one fold changed: one shard written
            self.assertEqual(Cursor.load(Path(tmp)).folds[sorted(cursor.folds)[0]].lines,
                             cursor.folds[sorted(cursor.folds)[0]].lines)


if __name__ == "__main__":
    unittest.main()
