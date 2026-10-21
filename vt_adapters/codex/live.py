"""What is running now: the hooks' pid records checked against the process table, and whether that sees everything.

**Records.** The opt-in SessionStart and SubagentStart hooks (``hook.py``) write ``<state>/pids/<thread>.json``: the
session's sid, the pid of the ``codex`` process found by walking the hook's real parent chain, that process's start
time (field 22 of ``/proc/<pid>/stat``), the boot id and the pid namespace. SessionEnd and SubagentStop delete it.

**Open, unsure, gone** (PEP 0011 §2.3):

- **open**: the pid is alive with the start time recorded, in this boot and this pid namespace.
- **unsure**: no pid was found (no ``/proc``, a hook that ran outside the process tree), or the record comes from
  another pid namespace ("not mine"): believed running for up to a day, never ended.
- otherwise the record is dead (the pid is gone or reused), and it is removed.

**sees_all** is true only when all of these hold: the hooks are configured for SessionStart, SessionEnd,
SubagentStart and SubagentStop; a hook has run at least once (Codex asks to trust hooks before it runs them, and a
sandbox can stop them writing); this host has ``/proc``; and every running ``codex`` process is the pid of an open
record. WHY the last one: a session started before the hooks were installed has no record, and saying it ended
would be false; while any such process runs, sees_all stays false and every unlisted session reads null.
"""

from __future__ import annotations

import json
import os
import tomllib
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .common import SID, fmt_ts, parse_ts

AGENT_COMM = "codex"
#: The hook events whose records make the open list complete (sessions and subagents both start and stop).
SEES_ALL_EVENTS = ("SessionStart", "SessionEnd", "SubagentStart", "SubagentStop")
#: The hook events that read asks (PermissionRequest opens one; the rest close it).
ASK_EVENTS = ("PermissionRequest", "PostToolUse", "Stop", "UserPromptSubmit", "Interrupt")
ALL_EVENTS = SEES_ALL_EVENTS + ASK_EVENTS
#: The marker a hook command carries, so doctor can tell our hooks from anyone else's.
HOOK_MARKERS = ("vt-adapter-codex", "vt_adapters.codex")
#: How long a record without process proof is still believed (then it is dropped, never ended).
UNSURE_FOR = timedelta(hours=24)


# ---------------------------------------------------------------- /proc


def proc_stat(pid: int, proc_root: str = "/proc") -> tuple[int, str] | None:
    """(parent pid, start time in clock ticks) from ``<proc_root>/<pid>/stat``; None when there is no such pid.
    WHY split after the LAST ")": the command name in field 2 may itself hold spaces and parentheses."""

    try:
        text = Path(proc_root, str(pid), "stat").read_text(encoding="utf-8", errors="replace")
        fields = text.rsplit(")", 1)[1].split()
        return int(fields[1]), fields[19]
    except (OSError, IndexError, ValueError):
        return None


def proc_comm(pid: int, proc_root: str = "/proc") -> str | None:
    try:
        return Path(proc_root, str(pid), "comm").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None


def boot_id(proc_root: str = "/proc") -> str | None:
    try:
        return Path(proc_root, "sys", "kernel", "random", "boot_id").read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def pid_namespace(proc_root: str = "/proc", pid: str = "self") -> str | None:
    path = Path(proc_root, pid, "ns", "pid")
    try:
        return os.readlink(path)
    except OSError:
        try:
            return path.read_text(encoding="utf-8").strip() or None  # a fixture's stand-in
        except OSError:
            return None


def has_proc(proc_root: str = "/proc") -> bool:
    return Path(proc_root, "self", "stat").exists() or Path(proc_root, "1", "stat").exists()


def find_agent(start_pid: int, proc_root: str = "/proc", comm: str = AGENT_COMM, depth: int = 24) -> tuple[int, str] | None:
    """Walk the real parent chain from ``start_pid`` to the first process named ``comm``: (pid, start ticks).
    Codex runs a hook through a shell (and sometimes its sandbox helper), so the hook's parent is rarely Codex
    itself. None when the chain reaches pid 1 or this namespace's root without one."""

    pid = start_pid
    for _ in range(depth):
        if pid <= 1:
            return None
        stat = proc_stat(pid, proc_root)
        if stat is None:
            return None
        if proc_comm(pid, proc_root) == comm:
            return pid, stat[1]
        pid = stat[0]
    return None


def agent_processes(proc_root: str = "/proc", comm: str = AGENT_COMM) -> list[int]:
    """Every running ``codex`` process whose parent is not one too (the npm wrapper's child, a TUI, an app-server)."""

    found: dict[int, int] = {}
    try:
        entries = os.listdir(proc_root)
    except OSError:
        return []
    for name in entries:
        if not name.isdigit():
            continue
        pid = int(name)
        if proc_comm(pid, proc_root) != comm:
            continue
        stat = proc_stat(pid, proc_root)
        if stat is not None:
            found[pid] = stat[0]
    return sorted(pid for pid, parent in found.items() if parent not in found)


# ---------------------------------------------------------------- records


@dataclass
class Record:
    sid: str
    thread: str
    root: str
    kind: str                 # "session" | "subagent"
    pid: int | None
    start: str | None
    boot: str | None
    pidns: str | None
    at: str
    source: str | None = None

    @classmethod
    def load(cls, path: Path) -> "Record | None":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            record = cls(**{k: data.get(k) for k in cls.__dataclass_fields__})
        except (OSError, ValueError, TypeError):
            return None
        if not isinstance(record.sid, str) or not SID.match(record.sid) or parse_ts(record.at) is None:
            return None
        return record


def records(state: Path) -> list[tuple[Path, Record]]:
    out = []
    for path in sorted((state / "pids").glob("*.json")):
        record = Record.load(path)
        if record is not None:
            out.append((path, record))
    return out


# ---------------------------------------------------------------- hooks config


def configured_events(homes: list[Path]) -> set[str]:
    """The hook events that run one of our commands, from each home's ``hooks.json`` and ``config.toml``."""

    found: set[str] = set()

    def scan(table: Any) -> None:
        if not isinstance(table, dict):
            return
        for event, groups in table.items():
            for group in groups if isinstance(groups, list) else []:
                hooks = group.get("hooks") if isinstance(group, dict) else None
                for hook in hooks if isinstance(hooks, list) else []:
                    command = hook.get("command") if isinstance(hook, dict) else None
                    if isinstance(command, str) and any(marker in command for marker in HOOK_MARKERS):
                        found.add(event)

    for home in homes:
        try:
            scan((json.loads((home / "hooks.json").read_text(encoding="utf-8")) or {}).get("hooks"))
        except (OSError, ValueError, AttributeError):
            pass
        try:
            scan(tomllib.loads((home / "config.toml").read_text(encoding="utf-8")).get("hooks"))
        except (OSError, ValueError, tomllib.TOMLDecodeError, AttributeError):
            pass
    return found


def hooks_seen(state: Path) -> dict | None:
    try:
        data = json.loads((state / "hooks-seen.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


# ---------------------------------------------------------------- the status


@dataclass
class Live:
    open: list[str] = field(default_factory=list)
    unsure: list[str] = field(default_factory=list)
    sees_all: bool = False
    why: list[str] = field(default_factory=list)      # why sees_all is false, in plain words (doctor shows it)
    problem: str | None = None
    processes: list[int] = field(default_factory=list)
    unaccounted: list[int] = field(default_factory=list)


def status(homes: list[Path], state: Path, now: datetime, proc_root: str = "/proc", prune: bool = True) -> Live:
    """The open and unsure lists from the pid records, and sees_all with its reasons."""

    live = Live()
    procfs = has_proc(proc_root)
    my_boot = boot_id(proc_root) if procfs else None
    my_ns = pid_namespace(proc_root) if procfs else None
    open_pids: set[int] = set()
    for path, record in records(state):
        age = now - (parse_ts(record.at) or now)
        if record.pid is None or record.start is None or not procfs:
            if age <= UNSURE_FOR:
                live.unsure.append(record.sid)
            elif prune:
                _unlink(path)
            continue
        if record.pidns and my_ns and record.pidns != my_ns:
            if age <= UNSURE_FOR:
                live.unsure.append(record.sid)   # another pid namespace: its pid is not ours to check
            continue
        alive = (record.boot is None or my_boot is None or record.boot == my_boot) and \
            (proc_stat(record.pid, proc_root) or (0, None))[1] == record.start
        if alive:
            live.open.append(record.sid)
            open_pids.add(record.pid)
        elif prune:
            _unlink(path)
    live.open = sorted(set(live.open))
    live.unsure = sorted(set(live.unsure) - set(live.open))

    events = configured_events(homes)
    missing = [event for event in SEES_ALL_EVENTS if event not in events]
    if not events:
        live.why.append("no Codex hooks configured (opt-in, N6b): liveness and asks read unknown")
    elif missing:
        live.why.append("hooks missing for " + ", ".join(missing))
    seen = hooks_seen(state)
    if events and seen is None:
        live.why.append("hooks configured but none has run yet")
        live.problem = "Codex hooks are configured but none has run: Codex shows new hooks for review; trust them once"
    if not procfs:
        live.why.append("no /proc on this host: a pid can't be proved")
    else:
        live.processes = agent_processes(proc_root)
        live.unaccounted = [pid for pid in live.processes if pid not in open_pids]
        if live.unaccounted:
            live.why.append(f"{len(live.unaccounted)} running codex process(es) have no hook record")
    live.sees_all = not live.why
    return live


def _unlink(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


def iso_now() -> str:
    return fmt_ts(datetime.now().astimezone())
