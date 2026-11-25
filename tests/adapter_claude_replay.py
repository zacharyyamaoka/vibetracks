"""A synthetic Claude Code timeline for the adapter's cadence test (tests/test_adapter_claude_code.py): transcripts in
Claude Code's own shapes (end_turn and stop-hook markers, a tool_result per tool_use, an AskUserQuestion, an API error,
an interrupt, a subagent, a title, branch and model change), session files whose status changes over time, a resume,
a /clear and a crash, and a fake /proc. ``materialize(t)`` writes the world as it stands at time ``t``: every line
stamped at or before ``t``, the session files and live pids of that moment.

Everything is synthetic. The prompt and tool strings carry the canary prefix so the cadence run doubles as a leak check.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

UTC = timezone.utc
T0 = datetime(2026, 10, 9, 10, 0, 0, tzinfo=UTC)
T_END = T0 + timedelta(hours=3)
A = "aaaaaaaa-0000-4000-8000-000000000001"
B = "bbbbbbbb-0000-4000-8000-000000000002"
C = "cccccccc-0000-4000-8000-000000000003"
SUB = "ab12cd34ef56ab78"
CANARY = "VTCANARY"


def at(minutes: float) -> datetime:
    return T0 + timedelta(seconds=round(minutes * 60))


def z(when: datetime) -> str:
    return when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def ms(when: datetime) -> int:
    return int(when.timestamp() * 1000)


@dataclass
class Line:
    when: datetime
    path: str          # relative to the home
    row: dict


@dataclass
class Change:
    when: datetime
    pid: int
    data: dict | None              # the session file from then on (None: deleted)
    proc: str | None = "keep"      # the pid's start ticks from then on ("keep": unchanged; None: no such pid)


class Writer:
    """One transcript's lines in Claude Code's shapes."""

    def __init__(self, world: "World", path: str, native: str, cwd: str, branch: str, *, sidechain: bool = False,
                 agent: str | None = None, model: str = "claude-opus-5-5"):
        self.world, self.path, self.native, self.cwd, self.branch = world, path, native, cwd, branch
        self.sidechain, self.agent, self.model = sidechain, agent, model
        self.n = 0
        self.prompt_id: str | None = None

    def _base(self, kind: str, when: datetime) -> dict:
        self.n += 1
        row = {"parentUuid": None, "isSidechain": self.sidechain}
        if self.agent:
            row["agentId"] = self.agent
        row.update({"type": kind, "uuid": f"{self.native[:8]}-{self.n:06d}", "timestamp": z(when),
                    "userType": "external", "entrypoint": "claude-desktop", "cwd": self.cwd, "sessionId": self.native,
                    "version": "2.1.284", "gitBranch": self.branch})
        return row

    def add(self, when: datetime, row: dict) -> None:
        self.world.lines.append(Line(when, self.path, row))

    def title(self, when: datetime, text: str) -> None:
        self.add(when, {"type": "custom-title", "customTitle": text, "sessionId": self.native})
        self.add(when, {"type": "agent-name", "agentName": text, "sessionId": self.native})

    def queue(self, when: datetime, text: str) -> None:
        self.add(when, {"type": "queue-operation", "operation": "enqueue", "timestamp": z(when),
                        "sessionId": self.native, "content": f"{CANARY}-QUEUE {text}"})

    def prompt(self, when: datetime, prompt_id: str, text: str, *, meta: bool = False) -> None:
        self.prompt_id = prompt_id
        row = self._base("user", when)
        row["message"] = {"role": "user", "content": text}
        row["promptId"] = prompt_id
        if meta:
            row["isMeta"] = True
        self.add(when, row)
        self.add(when, {"type": "last-prompt", "lastPrompt": text, "sessionId": self.native})

    def action(self, when: datetime, tool: str = "Bash", stop: str | None = "tool_use") -> str:
        row = self._base("assistant", when)
        tool_id = f"toolu_{self.native[:4]}{self.n:06d}"
        row["message"] = {"model": self.model, "id": f"msg_{self.native[:4]}{self.n:06d}", "type": "message",
                          "role": "assistant", "stop_reason": stop,
                          "content": [{"type": "tool_use", "id": tool_id, "name": tool,
                                       "input": {"command": f"echo {CANARY}-TOOLIN-{self.n}",
                                                 "file_path": f"/srv/{CANARY}-PATH/{self.n}.py"}}],
                          "usage": {"input_tokens": 3, "output_tokens": 9}}
        self.add(when, row)
        result = self._base("user", when + timedelta(seconds=2))
        result["message"] = {"role": "user", "content": [{"tool_use_id": tool_id, "type": "tool_result",
                                                          "content": f"{CANARY}-TOOLOUT-{self.n}"}]}
        result["toolUseResult"] = {"stdout": f"{CANARY}-STDOUT-{self.n}", "stderr": ""}
        if self.prompt_id:
            result["promptId"] = self.prompt_id
        self.add(when + timedelta(seconds=2), result)
        return tool_id

    def actions(self, start: datetime, end: datetime, every_s: int, tool: str = "Bash") -> None:
        cursor = start
        while cursor <= end:
            self.action(cursor, tool)
            cursor += timedelta(seconds=every_s)

    def thinking(self, when: datetime) -> None:
        row = self._base("assistant", when)
        row["message"] = {"model": self.model, "id": f"msg_{self.native[:4]}{self.n:06d}", "type": "message",
                          "role": "assistant", "stop_reason": None,
                          "content": [{"type": "thinking", "thinking": f"{CANARY}-THINK", "signature": "sig"}]}
        self.add(when, row)

    def done(self, when: datetime) -> None:
        row = self._base("assistant", when)
        row["message"] = {"model": self.model, "id": f"msg_{self.native[:4]}{self.n:06d}", "type": "message",
                          "role": "assistant", "stop_reason": "end_turn",
                          "content": [{"type": "text", "text": f"{CANARY}-REPLY all done"}]}
        self.add(when, row)
        hook = self._base("system", when + timedelta(seconds=1))
        hook.update({"subtype": "stop_hook_summary", "hookCount": 1,
                     "hookInfos": [{"command": f"{CANARY}-HOOKCMD"}], "content": f"{CANARY}-HOOKOUT"})
        self.add(when + timedelta(seconds=1), hook)

    def ask(self, when: datetime, answered: datetime | None) -> str:
        row = self._base("assistant", when)
        tool_id = f"toolu_{self.native[:4]}ask{self.n:04d}"
        row["message"] = {"model": self.model, "id": f"msg_{self.native[:4]}{self.n:06d}", "type": "message",
                          "role": "assistant", "stop_reason": "tool_use",
                          "content": [{"type": "tool_use", "id": tool_id, "name": "AskUserQuestion",
                                       "input": {"questions": [{"question": f"{CANARY}-QUESTION which gripper?",
                                                                "header": "Gripper", "multiSelect": False,
                                                                "options": [{"label": f"{CANARY}-OPTION a",
                                                                             "description": f"{CANARY}-DESC"}]}]}}]}
        self.add(when, row)
        if answered is not None:
            result = self._base("user", answered)
            result["message"] = {"role": "user", "content": [{"tool_use_id": tool_id, "type": "tool_result",
                                                              "content": f"{CANARY}-ANSWER yes"}]}
            result["promptId"] = self.prompt_id
            self.add(answered, result)
        return tool_id

    def error(self, when: datetime, resets: datetime) -> None:
        row = self._base("assistant", when)
        row["message"] = {"model": "<synthetic>", "id": "err", "type": "message", "role": "assistant",
                          "stop_reason": "stop_sequence",
                          "content": [{"type": "text", "text": f"{CANARY}-CARD You've hit your limit"}]}
        row.update({"error": "rate_limit", "isApiErrorMessage": True, "apiErrorStatus": 429,
                    "quotaLimits": {"status": "rejected", "resetsAt": int(resets.timestamp())}})
        self.add(when, row)

    def interrupt(self, when: datetime) -> None:
        row = self._base("user", when)
        row["message"] = {"role": "user", "content": [{"type": "text", "text": "[Request interrupted by user]"}]}
        row["promptId"] = self.prompt_id
        self.add(when, row)


def session_data(pid: int, native: str, *, start: str, started: datetime, status: str, since: datetime,
                 cwd: str, name: str, waiting: str | None = None, bridge: str | None = None) -> dict:
    data = {"pid": pid, "sessionId": native, "cwd": cwd, "startedAt": ms(started), "procStart": start,
            "version": "2.1.284", "kind": "interactive", "entrypoint": "claude-desktop",
            "hostSessionId": f"local_replay_{pid}", "pidDomain": "linux:replay:pid:[4026531836]",
            "messagingSocketPath": f"/run/user/1000/{CANARY}-SOCK/{pid}.sock", "name": name,
            "status": status, "updatedAt": ms(since), "statusUpdatedAt": ms(since)}
    if waiting:
        data["waitingFor"] = waiting
    if bridge:
        data["bridgeSessionId"] = bridge
    return data


@dataclass
class World:
    lines: list[Line] = field(default_factory=list)
    changes: list[Change] = field(default_factory=list)

    def status(self, when: datetime, pid: int, base: dict, status: str, waiting: str | None = None,
               native: str | None = None) -> None:
        data = dict(base)
        data.update({"status": status, "updatedAt": ms(when), "statusUpdatedAt": ms(when)})
        if native:
            data["sessionId"] = native
        data.pop("waitingFor", None)
        if waiting:
            data["waitingFor"] = waiting
        self.changes.append(Change(when, pid, data))


def build() -> World:
    world = World()
    # Session A: four turns, a subagent, a question, a permission wait, a branch, title and model change, an API error,
    # an interrupt; its process exits at 1:45, and it is resumed by a new process at 2:00.
    a = Writer(world, f"projects/-home-r-alpha/{A}.jsonl", A, "/home/r/alpha", "claude/alpha-1")
    a_file = session_data(2001, A, start="9000001", started=at(0), status="idle", since=at(0), cwd="/home/r/alpha",
                          name="Alpha", bridge="session_01ReplayA")
    world.changes.append(Change(at(0), 2001, a_file, proc="9000001"))
    a.title(at(1), "Alpha")
    a.queue(at(1.05), "start")
    a.prompt(at(1.08), "p-1", f"{CANARY}-PROMPT build the thing")
    world.status(at(1.08), 2001, a_file, "busy")
    a.thinking(at(1.15))
    a.actions(at(1.2), at(19.8), 40)
    a.done(at(20.2))
    world.status(at(20.25), 2001, a_file, "idle")
    a.prompt(at(30), "p-2", f"<system-reminder>{CANARY}-REMINDER</system-reminder> {CANARY}-PROMPT two")
    world.status(at(30), 2001, a_file, "busy")
    a.actions(at(30.1), at(30.9), 20, tool="Agent")
    sub = Writer(world, f"projects/-home-r-alpha/{A}/subagents/agent-{SUB}.jsonl", A, "/home/r", "claude/alpha-sub",
                 sidechain=True, agent=SUB)
    sub.prompt(at(31), "p-2", f"{CANARY}-SUBPROMPT you are the builder")
    sub.actions(at(31.1), at(34), 30, tool="Edit")
    sub.done(at(34.2))
    a.actions(at(34.5), at(35), 20)
    a.ask(at(35.5), answered=at(44))
    world.status(at(35.5), 2001, a_file, "waiting", waiting="user input")
    world.status(at(44), 2001, a_file, "busy")
    a.actions(at(44.2), at(50), 45)
    # Each waiting spell outlasts the slowest cadence (300 s): a spell shorter than the poll interval is never seen.
    world.status(at(50.5), 2001, a_file, "waiting", waiting="permission prompt")
    world.status(at(56.5), 2001, a_file, "waiting", waiting="permission prompt (second)")
    world.status(at(63), 2001, a_file, "busy")
    a.branch = "claude/alpha-2"
    a.actions(at(63.2), at(64.9), 50)
    a.title(at(64.95), "Alpha two")
    a.done(at(65.2))
    world.status(at(65.3), 2001, a_file, "idle")
    a.model = "claude-sonnet-5-5"
    a.prompt(at(70), "p-3", f"<scheduled-task>{CANARY}-SCHEDULED nightly</scheduled-task>")
    world.status(at(70), 2001, a_file, "busy")
    a.actions(at(70.2), at(80), 35)
    a.error(at(80.5), resets=at(300))
    world.status(at(80.6), 2001, a_file, "idle")
    a.prompt(at(90), "p-4", f"{CANARY}-PROMPT four")
    world.status(at(90), 2001, a_file, "busy")
    a.actions(at(90.1), at(100), 30)
    a.interrupt(at(100.33))
    world.status(at(100.4), 2001, a_file, "idle")
    world.changes.append(Change(at(105), 2001, None, proc=None))          # clean exit: the file goes
    resumed = session_data(2003, A, start="9000003", started=at(120), status="idle", since=at(120),
                           cwd="/home/r/alpha", name="Alpha two")
    world.changes.append(Change(at(120), 2003, resumed, proc="9000003"))
    a.prompt(at(122), "p-5", f"{CANARY}-PROMPT after the resume")
    world.status(at(122), 2003, resumed, "busy")
    a.actions(at(122.1), at(130), 40)
    a.done(at(130.1))
    world.status(at(130.2), 2003, resumed, "idle")

    # Session B, then /clear in the same process (pid 2002) to session C, which crashes while busy at 1:15.
    b = Writer(world, f"projects/-home-r-beta/{B}.jsonl", B, "/home/r/beta", "main")
    b_file = session_data(2002, B, start="9000002", started=at(10), status="idle", since=at(10), cwd="/home/r/beta",
                          name="Beta")
    world.changes.append(Change(at(10), 2002, b_file, proc="9000002"))
    b.prompt(at(12), "q-1", f"{CANARY}-PROMPT beta")
    world.status(at(12), 2002, b_file, "busy")
    b.actions(at(12.1), at(40), 50)
    b.done(at(40.1))
    world.status(at(40.2), 2002, b_file, "idle")
    world.status(at(50), 2002, b_file, "idle", native=C)                   # /clear: same process, new session
    c = Writer(world, f"projects/-home-r-beta/{C}.jsonl", C, "/home/r/beta", "main")
    c_file = dict(b_file, sessionId=C)
    c.prompt(at(52), "r-1", f"{CANARY}-PROMPT gamma")
    world.status(at(52), 2002, c_file, "busy")
    c.actions(at(52.1), at(65), 45)
    c.done(at(65.1))
    world.status(at(65.2), 2002, c_file, "idle")
    c.prompt(at(72), "r-2", f"{CANARY}-PROMPT gamma two")
    world.status(at(72), 2002, c_file, "busy")
    c.actions(at(72.1), at(74.5), 30)
    world.changes.append(Change(at(75), 2002, "keep", proc=None))         # crash: the pid dies, the file stays
    world.lines.sort(key=lambda line: line.when)  # stable: a writer's own order is kept within one instant
    world.changes.sort(key=lambda change: change.when)
    return world


class Materializer:
    """Writes the world at time t into a home and a fake /proc, appending only what is new."""

    def __init__(self, world: World, home: Path, proc: Path):
        self.world, self.home, self.proc = world, home, proc
        self.written_lines = 0
        self.applied = 0
        (home / "sessions").mkdir(parents=True, exist_ok=True)
        (home / "projects").mkdir(parents=True, exist_ok=True)
        proc.mkdir(parents=True, exist_ok=True)

    def to(self, t: datetime) -> None:
        lines = self.world.lines
        while self.written_lines < len(lines) and lines[self.written_lines].when <= t:
            line = lines[self.written_lines]
            path = self.home / line.path
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "a", encoding="utf-8", newline="\n") as handle:  # LF on Windows too, as Claude Code writes
                handle.write(json.dumps(line.row, separators=(",", ":")) + "\n")
            self.written_lines += 1
        changes = self.world.changes
        while self.applied < len(changes) and changes[self.applied].when <= t:
            change = changes[self.applied]
            file = self.home / "sessions" / f"{change.pid}.json"
            if change.data is None:
                file.unlink(missing_ok=True)
            elif change.data != "keep":
                file.write_text(json.dumps(change.data, separators=(",", ":")), encoding="utf-8")
            if change.proc is None:
                shutil.rmtree(self.proc / str(change.pid), ignore_errors=True)
            elif change.proc != "keep":
                (self.proc / str(change.pid)).mkdir(parents=True, exist_ok=True)
                after = ["S", "1", str(change.pid), str(change.pid), "0", "-1", "0", "0", "0", "0", "0", "1", "1",
                         "0", "0", "20", "0", "1", "0", change.proc, "1", "1"]
                (self.proc / str(change.pid) / "stat").write_text(f"{change.pid} (claude) " + " ".join(after) + "\n",
                                                                  encoding="utf-8")
            self.applied += 1
