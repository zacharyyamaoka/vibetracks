"""The process registry: one JSON file per process Vibe Tracks started or knows about (docs/peps/0007, "Processes").

    ~/.vibetracks/processes/<id>.json        (PEP 0011 §1: local, never synced; ``$VT_HOME`` moves it)
    $VIBETRACKS_SPEC_HOME/_processes/<id>.json   when that is set (tests, and pre-0011 setups that set it)

The home's bottom panel lists them (``GET /processes``, vibetracks/home/processes.py) and needs no change when a new
kind of runner appears: a runner writes its own record, with the URLs of its log and its results and how to stop it.

    {schema: "vt-process/1", id, kind, label, track, state, started_at, ended_at, pid,
     log_url, results_url, cancel: {route, body} | null, ...the runner's own fields}

- ``state`` is one of ``STATES``. A record still ``queued`` or ``running`` whose pid is gone is read as ``failed``,
  with a ``note`` saying so; the file is not rewritten by a read.
- ``log_url`` and ``results_url`` are relative to the backend's root (``spec/log?...``); the page prefixes ``../``.
- ``cancel`` is the POST that stops it: ``route`` relative to the backend's root, ``body`` the JSON to send. null when
  this backend cannot stop it (a run started from a terminal).

v1's only writer is the spec runner (vibetracks/spec/run.py and api.py's ``start_run``). WHY files and not the
server's memory: a run started from a terminal, or one that outlives a backend restart, is still listed. WHY under the
results home: tests point ``VIBETRACKS_SPEC_HOME`` at a temporary folder, so a fixture run never lands in Zach's panel.
The ``_`` keeps the folder clear of track slugs, which start with a letter.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import results_home
from .files import write_atomic

SCHEMA = "vt-process/1"
STATES = ("queued", "running", "passed", "failed", "cancelled")
FINAL = ("passed", "failed", "cancelled")
#: The newest records kept; older finished ones are deleted when a new one is written.
KEEP = 60
ID = re.compile(r"^[a-z][A-Za-z0-9-]{0,95}$")
#: Set by the backend for a runner it starts: the record it already wrote, which the runner then keeps up to date.
ENV = "VT_PROCESS_ID"


def home() -> Path:
    """``$VIBETRACKS_SPEC_HOME/_processes`` when that is set, else ``<local dir>/processes`` (PEP 0011 §1).

    WHY the override wins: tests point ``VIBETRACKS_SPEC_HOME`` at a temporary folder so a fixture run never lands in
    Zach's panel; the processes stay beside those results."""

    if os.environ.get("VIBETRACKS_SPEC_HOME"):
        return results_home() / "_processes"
    from ..core.config import local_dir  # noqa: PLC0415

    return local_dir() / "processes"


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def new_id(kind: str = "spec") -> str:
    return f"{kind}-{datetime.now().strftime('%Y%m%dT%H%M%S')}-{secrets.token_hex(3)}"


def _path(process_id: str) -> Path:
    if not isinstance(process_id, str) or not ID.match(process_id):
        raise ValueError(f"not a process id: {process_id!r}")
    return home() / f"{process_id}.json"


def read(process_id: str) -> dict[str, Any] | None:
    """The record (None when there is none, or it is unreadable). ValueError for a string that is not an id."""

    path = _path(process_id)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write(record: dict[str, Any]) -> dict[str, Any]:
    path = _path(record["id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {"schema": SCHEMA, **record}
    # WHY not mkstemp: its 0600 differs from every other file vt writes here (P-03); the umask decides
    write_atomic(path, json.dumps(record, ensure_ascii=False, indent=1))
    return record


def create(record: dict[str, Any]) -> dict[str, Any]:
    """Write a new record and drop the oldest finished ones beyond ``KEEP``. ``created`` (epoch seconds) orders them:
    ``started_at`` is to the second, and two runs can start in one."""

    written = write({**record, "created": record.get("created") or time.time()})
    prune()
    return written


def update(process_id: str, **fields: Any) -> dict[str, Any] | None:
    """Merge ``fields`` into the record (None when there is none). One writer at a time by construction: the runner
    while it runs, the backend that started it after it exits."""

    record = read(process_id)
    if record is None:
        return None
    record.update(fields)
    return write(record)


def command_line(pid: int, platform: str | None = None, ps=subprocess.run) -> bytes | None:
    """The pid's command line, or None when it can't be read. Linux reads ``/proc/<pid>/cmdline``; elsewhere (macOS has
    no /proc) ``ps -o command= -p <pid>``, with ``b""`` when ps says there is no such pid. ``platform`` and ``ps`` are
    injected by tests, which never need a Mac."""

    if (platform or sys.platform).startswith("linux"):
        try:
            return Path(f"/proc/{pid}/cmdline").read_bytes()
        except OSError:
            return None
    try:
        done = ps(["ps", "-o", "command=", "-p", str(pid)], capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    out = done.stdout or b""
    if done.returncode == 0:
        return out
    return b"" if done.returncode == 1 and not out.strip() else None


def _windows_alive(pid: int) -> bool:
    """Whether a Windows pid names a running process (``OpenProcess`` + ``GetExitCodeProcess``). WHY not
    ``os.kill(pid, 0)`` there: on Windows signal 0 is ``CTRL_C_EVENT``, so the probe sends Ctrl+C to the console, and
    vt serve (and the windows CI job's pytest beside it) got a KeyboardInterrupt (2026-11-25)."""

    import ctypes  # noqa: PLC0415 - Windows only
    from ctypes import wintypes  # noqa: PLC0415

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ctypes.get_last_error() == 5             # ERROR_ACCESS_DENIED: it exists, as another user's
    try:
        code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return True                                 # can't tell: as the POSIX branch does with a PermissionError
        return code.value == 259                        # STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def alive(pid: Any, platform: str | None = None, ps=subprocess.run) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == "nt":
        return _windows_alive(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    # WHY read the command line: a pid is reused; a record's process is a Python running vibetracks. WHY off Linux it
    # asks ps: with no /proc to read, every reused pid on a Mac read as the runner (found 2026-10-25).
    line = command_line(pid, platform, ps)
    return True if line is None else b"vibetracks" in line


def seen(record: dict[str, Any]) -> dict[str, Any]:
    """The record as a reader should see it: a queued or running one whose process is gone has failed."""

    if record.get("state") in ("queued", "running") and not alive(record.get("pid")):
        return {**record, "state": "failed", "cancel": None,
                "note": record.get("note") or "the process ended without saying how (it is gone)"}
    return record


def records(track: str | None = None) -> list[dict[str, Any]]:
    """Every record, newest first (``seen``)."""

    folder = home()
    out: list[dict[str, Any]] = []
    if folder.is_dir():
        for path in folder.glob("*.json"):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(record, dict) and isinstance(record.get("id"), str) and (track is None or record.get("track") == track):
                out.append(seen(record))
    out.sort(key=lambda r: (float(r.get("created") or 0), str(r.get("started_at") or ""), r["id"]), reverse=True)
    return out


def prune(keep: int = KEEP) -> None:
    for record in records()[keep:]:
        if record.get("state") in FINAL:
            try:
                _path(record["id"]).unlink()
            except (OSError, ValueError):
                pass


__all__ = ["ENV", "FINAL", "SCHEMA", "STATES", "alive", "create", "home", "new_id", "now_iso", "read", "records", "seen",
           "update", "write"]
