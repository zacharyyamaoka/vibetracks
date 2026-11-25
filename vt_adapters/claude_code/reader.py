"""What Claude Code writes on this host, read-only and stdlib only: the homes, their live session files and their
transcripts. Carried over from ``vibetracks/activity/harness.py`` (PEP 0011 §9: "Moved to the Claude Code adapter").

**Session files.** ``<home>/sessions/<pid>.json`` carries ``pid``, ``procStart``, ``pidDomain``, ``sessionId``,
``startedAt``, ``status`` (busy | idle | waiting), ``waitingFor``, ``name``, ``kind``, ``entrypoint``,
``hostSessionId`` and ``bridgeSessionId``. Claude Code deletes the file when a session exits cleanly and leaves it
behind when one crashes, and a pid is reused, so a file is never proof on its own:

- **open**: ``/proc/<pid>/stat`` exists and its field 22 (start time, clock ticks) equals ``procStart``; on macOS,
  ``TZ=UTC LC_ALL=C ps -o lstart= -p <pid>`` (whitespace collapsed, ``Mon Oct 26 00:39:08 2026``) equals it;
- **unsure**: the pid is alive but its identity can't be proved (no ``procStart``, /proc unreadable, ``ps`` failed,
  Windows);
- **dead**: no such pid, or a different process holds it;
- **foreign**: ``pidDomain`` names another machine or pid namespace. The pid means nothing here, so the file is not
  this adapter's to judge (build plan, lane B: "a foreign pidDomain is 'not mine'").

WHY never trust the file alone: 17 of 45 files on the workstation on 2026-10-09 named a dead pid.

**Transcripts.** ``<home>/projects/<project>/<session>.jsonl`` and, for subagents and workflow agents,
``<home>/projects/<project>/<session>/subagents/**/agent-<id>.jsonl``, whose lines carry the PARENT's sessionId.
"""

from __future__ import annotations

import glob
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

#: Only transcripts modified in this window are folded (harness.py's rule). WHY: the projects tree held 16 GB in
#: 8,674 files; the last 7 days were 2,000 files, and nothing older can move a state word.
WINDOW_S = 7 * 86400


def account_of(home: Path) -> str:
    """``~/.claude-bam`` -> ``bam``; ``~/.claude`` -> ``claude``. A label, never an email."""

    return home.name.lstrip(".").removeprefix("claude-") or home.name


def claude_homes(explicit: Iterable[str | os.PathLike[str]] | None = None, base: str | None = None) -> list[Path]:
    """Every Claude Code home on this host that holds ``sessions/`` or ``projects/``, one per real directory.

    ``explicit`` (``--home``) or ``$VT_CLAUDE_HOMES`` (os.pathsep-separated; the older ``$VIBETRACKS_CLAUDE_HOMES`` is
    still accepted, and the ``VT_`` one wins) replace the search. Otherwise: every
    ``~/.claude-*`` (sorted), then ``~/.claude`` and ``$CLAUDE_CONFIG_DIR``. WHY ``~/.claude-*`` first: on a
    multi-account machine ``~/.claude`` is a link to one of them, and the first spelling names the account.
    """

    named = os.environ.get("VT_CLAUDE_HOMES") or os.environ.get("VIBETRACKS_CLAUDE_HOMES")
    if explicit is None and named:
        explicit = [p for p in named.split(os.pathsep) if p]
    if explicit is not None:
        candidates = [Path(p) for p in explicit]
    else:
        root = base or str(Path.home())
        candidates = sorted(Path(p) for p in glob.glob(os.path.join(root, ".claude-*")))
        candidates.append(Path(root) / ".claude")
        if os.environ.get("CLAUDE_CONFIG_DIR"):
            candidates.append(Path(os.environ["CLAUDE_CONFIG_DIR"]))
    out, seen = [], set()
    for path in candidates:
        try:
            real = path.resolve()
        except OSError:
            continue
        if real in seen or not ((path / "sessions").is_dir() or (path / "projects").is_dir()):
            continue
        seen.add(real)
        out.append(path)
    return out


# ------------------------------------------------------------------------------------------------ session files


@dataclass
class SessionFile:
    home: str
    account: str
    path: str
    pid: int
    native: str                     # sessionId
    proc_start: str | None
    pid_domain: str | None
    started_at: float | None        # epoch seconds (startedAt is ms)
    status: str | None
    status_at: float | None         # statusUpdatedAt, epoch seconds
    status_ms: int | None           # statusUpdatedAt as written (ms), for the synthetic ask's id
    waiting_for: str | None
    kind: str | None
    entrypoint: str | None
    host_session: str | None
    bridge: str | None
    name: str | None
    cwd: str | None
    version: str | None
    verdict: str = "unknown"        # open | unsure | dead | foreign, set by verify()


def _str(data: dict, key: str) -> str | None:
    value = data.get(key)
    return value if isinstance(value, str) and value else None


def _ms(data: dict, key: str) -> int | None:
    value = data.get(key)
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def read_session_files(homes: Iterable[Path]) -> tuple[list[SessionFile], int]:
    """Every readable session file, unjudged, and the number that could not be read."""

    out: list[SessionFile] = []
    unreadable = 0
    for home in homes:
        for path in sorted((Path(home) / "sessions").glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                pid = data["pid"]
                native = data["sessionId"]
            except (OSError, ValueError, KeyError, TypeError):
                unreadable += 1
                continue
            if not isinstance(pid, int) or isinstance(pid, bool) or not isinstance(native, str) or not native:
                unreadable += 1
                continue
            started, status_ms = _ms(data, "startedAt"), _ms(data, "statusUpdatedAt")
            proc = data.get("procStart")
            out.append(SessionFile(
                home=str(home), account=account_of(Path(home)), path=str(path), pid=pid, native=native,
                proc_start=str(proc) if isinstance(proc, (str, int)) and not isinstance(proc, bool) else None,
                pid_domain=_str(data, "pidDomain"), started_at=started / 1000 if started is not None else None,
                status=_str(data, "status"), status_at=status_ms / 1000 if status_ms is not None else None,
                status_ms=status_ms, waiting_for=_str(data, "waitingFor"), kind=_str(data, "kind"),
                entrypoint=_str(data, "entrypoint"), host_session=_str(data, "hostSessionId"),
                bridge=_str(data, "bridgeSessionId"), name=_str(data, "name"), cwd=_str(data, "cwd"),
                version=_str(data, "version")))
    return out, unreadable


def proc_start(pid: int, proc_root: str | os.PathLike[str] = "/proc") -> str | None:
    """Field 22 of ``<proc_root>/<pid>/stat`` (start time, clock ticks since boot), or None when there is no such pid.
    WHY split after the LAST ")": the command name in field 2 may itself hold spaces and parentheses."""

    try:
        text = Path(proc_root, str(pid), "stat").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    try:
        return text.rsplit(")", 1)[1].split()[19]
    except IndexError:
        return None


def my_pid_domain(proc_root: str | os.PathLike[str] = "/proc", machine_id: str | os.PathLike[str] = "/etc/machine-id",
                  platform: str | None = None) -> str | None:
    """This process's pid domain in Claude Code's spelling, ``linux:<machine-id>:pid:[<namespace inode>]``, or None
    when it can't be read (no machine id). Measured on the workstation 2026-10-20: every session file's
    ``pidDomain`` is ``linux:`` + /etc/machine-id + ``:`` + readlink(/proc/self/ns/pid). On a Mac it is the bare
    word ``darwin`` (measured on 3 of 3 live session files, 2026-10-25): macOS has no pid namespaces."""

    if (platform or sys.platform) == "darwin":
        return "darwin"
    try:
        namespace = os.readlink(os.path.join(str(proc_root), "self", "ns", "pid"))
        machine = Path(machine_id).read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return f"linux:{machine}:{namespace}" if machine and namespace else None


def _windows_alive(pid: int) -> bool | None:
    """Whether a Windows pid names a running process, via ``OpenProcess`` + ``GetProcessTimes`` (a process that has
    exited reports a non-zero exit time). None when the call itself fails. Not exercised on Linux."""

    try:
        import ctypes  # noqa: PLC0415 - Windows only
        from ctypes import wintypes  # noqa: PLC0415

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            created, exited, kernel, user = (wintypes.FILETIME() for _ in range(4))
            if not kernel32.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(exited),
                                            ctypes.byref(kernel), ctypes.byref(user)):
                return None
            return (exited.dwHighDateTime, exited.dwLowDateTime) == (0, 0)
        finally:
            kernel32.CloseHandle(handle)
    except Exception:  # noqa: BLE001 - a failed probe is "can't tell", never a crash
        return None


def _posix_alive(pid: int) -> bool | None:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return None
    return True


def ps_lstart(pid: int, runner=subprocess.run) -> str | None:
    """A pid's start time as ``TZ=UTC LC_ALL=C ps -o lstart= -p <pid>`` prints it, whitespace collapsed
    (``Mon Oct 26 00:39:08 2026``, which is byte for byte what Claude Code writes as ``procStart`` on a Mac). ``""``
    when there is no such pid (ps exits 1 and prints nothing); None when it can't be told (no ps, a timeout, any
    other failure). ``runner`` is ``subprocess.run`` and is injected by tests, which never need a Mac."""

    try:
        done = runner(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, timeout=5,
                      env={**os.environ, "TZ": "UTC", "LC_ALL": "C"})
    except (OSError, subprocess.SubprocessError):
        return None
    text = " ".join((done.stdout or "").split())
    if done.returncode == 0 and text:
        return text
    return "" if done.returncode == 1 and not text and not (done.stderr or "").strip() else None


def verify(session: SessionFile, proc_root: str | os.PathLike[str] = "/proc", domain: str | None = None,
           platform: str | None = None, ps=None) -> str:
    """Judge one session file: ``open``, ``unsure``, ``dead`` or ``foreign`` (see the module docstring). ``ps`` is the
    subprocess runner the macOS branch asks for the start time (tests inject one)."""

    if session.pid_domain and domain and session.pid_domain != domain:
        return "foreign"
    explicit = platform is not None
    platform = platform or sys.platform
    # WHY a proc_root that exists beats a Windows or Mac host: a fixture's fake pids go to the host's own probe and read
    # dead otherwise (a Mac 2026-10-25, 28 tests; the windows CI job 2026-11-25, 21 tests); an explicit platform= still
    # wins, so those branches stay testable anywhere. A Windows host has no /proc, so there it never exists by itself.
    if platform.startswith("win") and (explicit or not Path(proc_root).is_dir()):
        # WHY unsure, never open, on Windows: what Claude Code writes as procStart there is unknown until a real
        # session file from the Windows box is a fixture (build plan, lane B), so an alive pid is not yet proof.
        alive = _windows_alive(session.pid)
        return "dead" if alive is False else "unsure"
    if platform == "darwin" and (explicit or not Path(proc_root).is_dir()):
        # WHY ps: macOS has no /proc. Claude Code's procStart there is ps's lstart, so the same proof as Linux's
        # applies: the same start time is the same process, and a different one is a reused pid.
        start = ps_lstart(session.pid, ps) if ps else ps_lstart(session.pid)
        if start is None:
            return "unsure"                      # ps itself failed: can't tell
        if start == "":
            return "dead"                        # no such pid
        if session.proc_start is None:
            return "unsure"
        return "open" if start == " ".join(str(session.proc_start).split()) else "dead"
    if Path(proc_root).is_dir():
        start = proc_start(session.pid, proc_root)
        if start is None:
            return "dead"                        # no such pid
        if session.proc_start is None:
            return "unsure"                      # alive, but nothing to prove it is the same process
        return "open" if start == session.proc_start else "dead"   # a different start time: a reused pid
    alive = _posix_alive(session.pid)            # macOS and other hosts without /proc
    return "dead" if alive is False else "unsure"


# ------------------------------------------------------------------------------------------------ transcripts


@dataclass
class Transcript:
    path: str
    home: str
    account: str
    kind: str                    # "top" | "sub"
    native: str                  # top: its session id; sub: the PARENT's session id
    agent_id: str | None         # sub only
    stat: os.stat_result

    @property
    def sid(self) -> str:
        return f"claude-code:{self.native}" + (f"/{self.agent_id}" if self.agent_id else "")


def walk_transcripts(homes: Iterable[Path]) -> tuple[list[Transcript], int]:
    """Every transcript under each home's projects/, one per real file (a symlinked transcript is the same file twice
    and kept once), and the number that could not be stat'ed. WHY os.scandir and strings: this lists thousands of
    files every poll, and Path objects tripled its cost (harness.py, measured)."""

    found: list[tuple[str, str, str, str, str, str | None, os.stat_result, bool]] = []
    failed = 0
    for home in homes:
        root = os.path.join(str(home), "projects")
        account = account_of(Path(home))
        stack = [(root, 0, "")]  # (directory, depth below projects/, the session folder's name at depth 2)
        while stack:
            directory, depth, parent = stack.pop()
            try:
                entries = list(os.scandir(directory))
            except OSError:
                continue
            for entry in entries:
                try:
                    if entry.is_dir(follow_symlinks=False):
                        if depth == 0:
                            stack.append((entry.path, 1, ""))
                        elif depth == 1:
                            stack.append((entry.path, 2, entry.name))
                        elif depth == 2 and entry.name != "subagents":
                            continue
                        else:
                            stack.append((entry.path, depth + 1, parent))
                        continue
                    if not entry.name.endswith(".jsonl"):
                        continue
                    if depth == 1:
                        kind, native, agent = "top", entry.name[:-6], None
                    elif depth >= 3 and entry.name.startswith("agent-"):
                        kind, native, agent = "sub", parent, entry.name[len("agent-"):-6]
                    else:
                        continue
                    link = entry.is_symlink()
                    if link and not os.path.exists(entry.path):
                        # WHY silent: a link left behind by a deleted transcript is not a file this adapter failed
                        # to read (7 on the workstation, 2026-10-20), and a standing problem would hide real ones.
                        continue
                    info = os.stat(entry.path) if link else entry.stat(follow_symlinks=False)
                    if not info.st_ino:
                        # WHY: on Windows a DirEntry's stat has st_ino and st_dev 0, so every transcript had the one
                        # key below and all but the first were dropped as its links (the windows CI job, 2026-11-25)
                        info = os.stat(entry.path)
                except OSError:
                    failed += 1
                    continue
                found.append((entry.path, str(home), account, kind, native, agent, info, link))
    found.sort(key=lambda item: (item[7], item[0]))  # real files before links, so the link is the one dropped
    out, seen = [], set()
    for path, home, account, kind, native, agent, info, _link in found:
        key = (info.st_dev, info.st_ino)
        if key in seen:
            continue
        seen.add(key)
        out.append(Transcript(path=path, home=home, account=account, kind=kind, native=native, agent_id=agent, stat=info))
    out.sort(key=lambda t: t.path)
    return out, failed


def find_transcript(home: str | os.PathLike[str], native: str) -> str | None:
    """A session's top-level transcript, found by name (any age)."""

    for match in sorted(Path(home, "projects").glob(f"*/{native}.jsonl")):
        return str(match)
    return None


def subagent_transcripts(home: str | os.PathLike[str], native: str) -> list[str]:
    """Every subagent and workflow-agent transcript of one session, any age (``<project>/<native>/subagents/**``)."""

    out: list[str] = []
    pattern = os.path.join(glob.escape(str(home)), "projects", "*", glob.escape(native), "subagents")
    for folder in sorted(glob.glob(pattern)):
        for root, _dirs, files in os.walk(folder):
            out += [os.path.join(root, f) for f in files if f.startswith("agent-") and f.endswith(".jsonl")]
    return sorted(out)


#: How much of a transcript's end :func:`running_commands` reads. WHY a tail: a transcript reaches tens of MB and this
#: runs inside every vt verb an agent calls, while a call and its result are written together at the end.
TAIL_B = 256 * 1024


def running_commands(path: str | os.PathLike[str], tail: int = TAIL_B) -> list[str]:
    """The commands of the tool calls at the end of a transcript that have no result yet: what that session (or
    subagent) is running now. Claude Code writes a call's line before it runs it (measured on 2.1.3xx: a Bash call's
    own command is in its transcript while it runs). A call with no ``command`` input (Read, Agent) is left out."""

    try:
        with open(path, "rb") as handle:
            size = handle.seek(0, os.SEEK_END)
            start = max(0, size - tail)
            handle.seek(start)
            data = handle.read()
    except OSError:
        return []
    lines = data.split(b"\n")
    if start:
        lines = lines[1:]                        # the first line of a tail is cut
    calls: dict[str, str] = {}
    answered: set[str] = set()
    for raw in lines:
        if b'"tool_' not in raw:
            continue
        try:
            row = json.loads(raw)
        except ValueError:
            continue
        message = row.get("message") if isinstance(row, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        for part in content if isinstance(content, list) else []:
            if not isinstance(part, dict):
                continue
            if part.get("type") == "tool_use" and isinstance(part.get("id"), str):
                given = part.get("input")
                command = given.get("command") if isinstance(given, dict) else None
                if isinstance(command, str) and command.strip():
                    calls[part["id"]] = command
            elif part.get("type") == "tool_result" and isinstance(part.get("tool_use_id"), str):
                answered.add(part["tool_use_id"])
    return [command for call, command in calls.items() if call not in answered]


def ancestors(pid: int, proc_root: str | os.PathLike[str] = "/proc", stop: int | None = None,
              limit: int = 64) -> list[list[str]]:
    """The argv of ``pid`` and of each process above it, up to (not including) ``stop`` or pid 1; empty when
    ``<proc_root>`` can't be read (a Mac, Windows). WHY: a Bash tool's shell holds its command in its argv."""

    out: list[list[str]] = []
    while pid > 1 and pid != stop and len(out) < limit:
        try:
            argv = Path(proc_root, str(pid), "cmdline").read_bytes().decode("utf-8", errors="replace")
            stat = Path(proc_root, str(pid), "stat").read_text(encoding="utf-8", errors="replace")
            parent = int(stat.rsplit(")", 1)[1].split()[1])
        except (OSError, IndexError, ValueError):
            break
        out.append([arg for arg in argv.split("\0") if arg])
        pid = parent
    return out
