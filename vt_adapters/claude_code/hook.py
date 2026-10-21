"""``vt-adapter-claude-code hook``: a Claude Code hook, opt-in (N6), that writes one spool file and prints nothing
(PEP 0011 §2.7). Log mode already sees everything a hook would; a hook adds two things it can't:

- **SessionEnd**: the session ended on purpose (``reason: exit``), with the same id log mode mints for that
  incarnation's end, so whichever reaches ingest first is kept and the other is dropped;
- **/clear**: SessionEnd(reason clear) notes the old session for this process, and SessionStart(source clear) links the
  new one to it, so log mode's ``prev`` holds even when a poll never saw the old session's file.

Spool files are complete vt-event/1 lines, written to a temp name and renamed, so ingest never reads half a file
(``$VT_SPOOL`` > ``<VT_HOME or ~/.vibetracks>/spool``). A hook never fails its agent: every error exits 0, silently.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
from pathlib import Path

from . import reader
from .fold import AGENT, FIRST_SLACK_S, eid, fmt, parse_ts
from .poll import cursor_dir

HOOK = "claude-code/hook"
SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,100}$")


def spool_dir(base: Path) -> Path:
    return Path(os.environ["VT_SPOOL"]) if os.environ.get("VT_SPOOL") else base / "spool"


def write_spool(folder: Path, lines: list[dict]) -> Path | None:
    if not lines:
        return None
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{AGENT}-{time.time_ns()}-{os.getpid()}.jsonl"
    fd, tmp = tempfile.mkstemp(dir=str(folder), prefix=".", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        for line in lines:
            handle.write(json.dumps(line, ensure_ascii=False) + "\n")
    os.replace(tmp, folder / name)
    return folder / name


def first_line_ts(transcript: str | None) -> float | None:
    """The time of a transcript's first user or assistant line (the first incarnation's key)."""

    if not transcript:
        return None
    try:
        with open(transcript, "rb") as handle:
            for raw in handle:
                if b'"user"' not in raw and b'"assistant"' not in raw:
                    continue
                try:
                    row = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(row, dict) and row.get("type") in ("user", "assistant"):
                    when = parse_ts(row.get("timestamp"))
                    if when is not None:
                        return when
    except OSError:
        return None
    return None


def claude_process(home: Path, proc_root: str = "/proc") -> reader.SessionFile | None:
    """The session file of the Claude Code process running this hook: ``$CLAUDE_PID``'s, else the nearest ancestor
    process that has one. WHY by process, not by session id: around a ``/clear`` the file may already name the new
    session when the old one's SessionEnd runs."""

    files, _ = reader.read_session_files([home])
    by_pid = {f.pid: f for f in files}
    pids = []
    if os.environ.get("CLAUDE_PID", "").isdigit():
        pids.append(int(os.environ["CLAUDE_PID"]))
    pid = os.getppid()
    for _ in range(16):
        if pid <= 1:
            break
        pids.append(pid)
        try:
            stat = Path(proc_root, str(pid), "stat").read_text(encoding="utf-8", errors="replace")
            pid = int(stat.rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
    return next((by_pid[p] for p in pids if p in by_pid), None)


def run_hook(payload: dict, *, base: Path, host: str | None, now: float | None = None,
             proc_root: str = "/proc") -> list[dict]:
    """The spool lines for one hook call (the caller writes them)."""

    event = payload.get("hook_event_name")
    native = payload.get("session_id")
    transcript = payload.get("transcript_path") if isinstance(payload.get("transcript_path"), str) else None
    # WHY the id is checked: it names a file under the cursor folder, and the payload is input from outside.
    if not isinstance(native, str) or not SAFE_ID.match(native) or not host:
        return []
    now = time.time() if now is None else now
    home = Path(transcript).parents[2] if transcript and len(Path(transcript).parents) > 2 else \
        Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    session = claude_process(home, proc_root)
    clears = cursor_dir(base) / "clear"
    if event == "SessionEnd":
        if payload.get("reason") == "clear" and session is not None:
            clears.mkdir(parents=True, exist_ok=True)
            (clears / str(session.pid)).write_text(native, encoding="utf-8")
        first = first_line_ts(transcript)
        if first is None:
            return []
        started = session.started_at if session is not None else None
        key = fmt(started) if started is not None and started > first + FIRST_SLACK_S else fmt(first)
        sid = f"{AGENT}:{native}"
        return [{"schema": "vt-event/1", "id": eid(sid, "session.end", key), "ts": fmt(now), "host": host, "src": HOOK,
                 "sid": sid, "type": "session.end", "reason": "exit", "last_seen": fmt(now)}]
    if event == "SessionStart" and payload.get("source") == "clear" and session is not None:
        note = clears / str(session.pid)
        try:
            old = note.read_text(encoding="utf-8").strip()
        except OSError:
            return []
        if old and old != native:
            prevs = cursor_dir(base) / "prev"
            prevs.mkdir(parents=True, exist_ok=True)
            (prevs / native).write_text(old, encoding="utf-8")
        return []
    return []
