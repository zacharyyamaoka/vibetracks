"""``vt ingest [--once] [--flush] [--json]``: adapters and the spool into this host's event log, records and live file.

PEP 0011 §2.3, §3. Only ``vt ingest`` on a host writes that host's ``events/<host>/`` and ``records/<host>/`` folders.

One pass, under an OS lock on an open handle (``flock``, or ``msvcrt.locking`` on Windows; released by the kernel if
the process dies, so a stale ``ingest.lock`` file never blocks):

1. **Drain the spool.** Hooks and CLI verbs never write the log themselves: they drop one spool file each
   (:func:`spool`). Every spool folder is drained in name order: ``$VT_SPOOL``, ``~/.vibetracks/spool/``, the fallback
   under the temp dir (``vt-spool-<user>``) and any ``[ingest] spools`` in config.toml. Events go to
   ``~/.vibetracks/pending.jsonl``; records are appended at once to ``<space>/records/<host>/<UTC day>.jsonl`` in the
   space of the track they name (``spool_space`` overrides; else the home space). A spool file is deleted only after
   its lines are appended and fsynced. WHY crash-safe: every id was minted when the spool file was written, and
   every append skips ids the file already holds, so a kill between append and delete adds 0 lines on the next drain.
   A failed append leaves the file for the next pass; repeated failures show in the live file (an ``ingest`` entry).
   A file with a bad line is moved to ``bad/`` beside it after its good lines are taken. The pytest plugin's spool
   (``spool/pytest/*.json``, docs/peps/0012 §2.4) is filed under tracks by vibetracks/spec/spool.py.
2. **Poll the adapters.** Each ``vt-adapter-<agent>`` executable on PATH (on Windows through PATHEXT; config.toml's
   ``[ingest] adapters`` may name the ones to run) is run as ``vt-adapter-<agent> poll`` with ``VT_HOST_ID``,
   ``VT_HOST`` (the name the adapters read) and ``VT_HOME`` set. Every stdout line but the last is a ``vt-event/1`` line (into ``pending.jsonl``); the last is its
   ``vt-adapter/1`` status, which goes into the live file. An adapter that fails is ``ok: false`` with its problem.
3. **This host's own files, every poll:** ``~/.vibetracks/live.json`` (``vt-live/1``) and ``pending.jsonl``, so local
   views are never behind the flush. The live file is rewritten on the poll that changes what it says, and an idle
   poll only refreshes its ``ts`` once a ``LIVE_REFRESH_S`` (an idle pass leaves HOME byte for byte).
4. **The synced copies, batched** (folder-sync re-uploads every changed file and keeps the old one in ``_trash/``):
   pending events are appended to ``<home space>/events/<host>/<UTC day>.jsonl`` at most once a minute, or on the next
   10 s poll when an ``ask.*``, a ``session.end`` or an error ``turn.end`` is waiting; the live file is copied to
   ``events/<host>/live.json`` at most once a minute, or on the next poll when an ``open`` list changed. Day files roll
   to ``<date>.1.jsonl`` past 4 MB; a file is opened, appended and closed, never held open.

``--flush`` flushes now (``vt tick`` uses it, so a session's end is in the synced log before a cloud VM stops).
Without ``--once`` it polls every 10 s until stopped. Exit 0, 75 when another ingest holds the lock, 1 on an error.
"""

from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
import secrets
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator

from .. import oslock
from . import config as cfg
from . import rules, schema
from . import space as spaces_mod

POLL_S = 10
FLUSH_EVERY_S = 60
LIVE_EVERY_S = 60
TTL_S = 600
#: An idle pass (nothing new from the spool or the adapters) refreshes this host's live file and the cursor's
#: ``last_pass`` at most this often, and otherwise writes nothing: vt serve passes every 10 s, and a file rewritten with
#: only a new time each pass is churn (vibetracks_agent's S1.5 compares HOME by content around a refused ``vt add``,
#: and a pass landing in its window failed it, 2026-11-25). WHY a minute: the live file's ttl is TTL_S (10 min), so its
#: ``ts`` is never more than a minute behind and never near stale; a change is written in the pass that sees it.
LIVE_REFRESH_S = 60
ROLL_BYTES = 4 * 1024 * 1024
ADAPTER_PREFIX = "vt-adapter-"
ADAPTER_TIMEOUT_S = 120
BUSY_EXIT = 75
KINDS = {"vt-event/1": "vt-event-1", "vt-record/1": "vt-record-1"}
#: Events that go out on the next poll instead of waiting for the minute (PEP 0011 §3, "Writes are batched").
URGENT = frozenset({"ask.open", "ask.close", "session.end"})
#: After this many passes in a row with a failed append, the live file carries an ``ingest`` entry with the problem.
FAILURES_SHOWN = 3
#: A host id that passes the schema's pattern, used only to validate a spool line whose host ingest fills in later.
_PLACEHOLDER_HOST = "00000000-0000-4000-8000-000000000000"
#: Called after a spool file's lines are appended and before it is deleted (tests kill the process here).
_after_append: Callable[[Path], None] | None = None


class Busy(RuntimeError):
    """Another ``vt ingest`` holds this host's lock."""


# ------------------------------------------------------------------------------------------------ small helpers


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _dump(line: dict) -> str:
    return json.dumps(line, ensure_ascii=False, separators=(",", ":")) + "\n"


def _day(line: dict) -> str:
    return rules.parse_ts(line["ts"]).astimezone(timezone.utc).strftime("%Y-%m-%d")


def _urgent(line: dict) -> bool:
    return line.get("type") in URGENT or (line.get("type") == "turn.end" and line.get("outcome") == "error")


def mint_id() -> str:
    """A fresh line id (24 hex), minted when the spool file is written so a re-drain never makes a second one."""

    return secrets.token_hex(12)


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    try:
        # newline="\n": LF on Windows too, since every reader splits on LF
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _write_changed(path: Path, text: str) -> bool:
    """``_write_atomic`` when the file does not already hold exactly ``text``; True when it wrote. WHY: a rewrite of
    the same bytes still makes a temp file and a new mtime, which a watcher of HOME sees as a change."""

    try:
        if path.read_text(encoding="utf-8") == text:
            return False
    except (OSError, ValueError):
        pass
    _write_atomic(path, text)
    return True


def _same_but(old: Any, new: dict[str, Any], stamp: str) -> bool:
    """Whether ``old`` (a file's JSON as read) equals ``new`` in every key but ``stamp``."""

    return isinstance(old, dict) and {k: v for k, v in old.items() if k != stamp} == {
        k: v for k, v in new.items() if k != stamp}


def _fresh(stamp: Any, now: datetime, within: float) -> bool:
    """Whether a file's own time ``stamp`` (RFC 3339) is less than ``within`` seconds before ``now``."""

    try:
        return 0 <= (now - rules.parse_ts(stamp)).total_seconds() < within
    except (TypeError, ValueError):
        return False


def _append(path: Path, payload: str) -> None:
    """Open, append, fsync and close (never held open). A torn last line left by a crash gets its newline first, so
    it stays one bad line and never swallows the first new one."""

    path.parent.mkdir(parents=True, exist_ok=True)
    lead = ""
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            if handle.tell() > 0:
                handle.seek(-1, os.SEEK_END)
                lead = "" if handle.read(1) == b"\n" else "\n"
    except FileNotFoundError:
        pass
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(lead + payload)
        handle.flush()
        os.fsync(handle.fileno())


# ------------------------------------------------------------------------------------------------ the spool


def fallback_spool() -> Path:
    """The spool a sandboxed session can still write: ``<temp dir>/vt-spool-<user>``."""

    try:
        user = getpass.getuser()
    except Exception:  # noqa: BLE001 - no user name (a container): the uid, else a fixed word
        user = str(os.getuid()) if hasattr(os, "getuid") else "user"
    return Path(tempfile.gettempdir()) / f"vt-spool-{user}"


def spool_dirs(config: cfg.Config | None = None) -> list[Path]:
    """Every spool folder ingest drains, in order (PEP 0011 §3, "Spool writes are best-effort")."""

    out = []
    if os.environ.get("VT_SPOOL"):
        out.append(Path(os.environ["VT_SPOOL"]).expanduser())
    out.append(cfg.local_dir() / "spool")
    out.append(fallback_spool())
    try:
        extra = (config or cfg.read_config()).section("ingest").get("spools") or []
    except cfg.ConfigError:
        extra = []
    out += [Path(os.path.expanduser(p)) for p in extra if isinstance(p, str)]
    return list(dict.fromkeys(out))


def _check_line(line: dict) -> str | None:
    """Why a spool or adapter line can't go into a log (read mode), or None. An unknown type passes: a newer
    adapter's line is kept for newer readers, and older readers skip it and count it (PEP 0011 §2)."""

    name = KINDS.get(line.get("schema"))
    if name is None:
        got, why = schema.contract_for(line.get("schema"))
        return why or f"{line.get('schema')} is not an event or a record"
    probe = dict(line)
    probe.setdefault("host", _PLACEHOLDER_HOST)
    if probe.get("type") not in schema.known_types(name):
        missing = [key for key in ("id", "ts", "host", "type") if not isinstance(probe.get(key), str)]
        return f"missing {', '.join(missing)}" if missing else None
    errors = schema.validator(name, "read").errors(probe)
    return str(errors[0]) if errors else None


def spool(lines: Iterable[dict], *, space: str | None = None, now: datetime | None = None) -> Path:
    """Write one spool file holding ``lines`` (``vt-event/1`` or ``vt-record/1``) and return its path.

    Fills ``ts`` (now), ``id`` (minted here, once) and ``host`` (this machine, when it has an id) where absent. ``space``
    routes the records in it to that space (``vt new <space>``). Tries ``$VT_SPOOL``, then ``~/.vibetracks/spool``,
    then :func:`fallback_spool`; raises OSError when none is writable and ValueError on a line that isn't a contract.
    Never prints: a hook stays silent (PEP 0011 §2.7)."""

    now = now or _now()
    host = cfg.this_host_or_none()
    ready = []
    for raw in lines:
        line = dict(raw)
        line.setdefault("ts", rules.fmt_ts(now))
        line.setdefault("id", mint_id())
        if host:
            line.setdefault("host", host)
        why = _check_line(line)
        if why:
            raise ValueError(f"not a spool line: {why}")
        if space and line.get("schema") == "vt-record/1":
            line["spool_space"] = space
        ready.append(line)
    if not ready:
        raise ValueError("nothing to spool")
    name = f"{now.strftime('%Y%m%dT%H%M%S%fZ')}-{os.getpid()}-{secrets.token_hex(4)}.jsonl"
    payload = "".join(_dump(line) for line in ready)
    candidates = ([Path(os.environ["VT_SPOOL"]).expanduser()] if os.environ.get("VT_SPOOL") else [])
    candidates += [cfg.local_dir() / "spool", fallback_spool()]
    last: OSError | None = None
    for folder in dict.fromkeys(candidates):
        try:
            _write_atomic(folder / name, payload)    # a reader never sees a half-written spool file
            return folder / name
        except OSError as exc:
            last = exc
    raise last or OSError("no spool folder is writable")


# ------------------------------------------------------------------------------------------------ the log files


class DayLog:
    """``<folder>/<YYYY-MM-DD>[.N].jsonl`` with the ids each day already holds, so an append never repeats one."""

    _cache: dict[str, tuple[int, set[str]]] = {}

    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def _ids(self, path: Path) -> set[str]:
        try:
            size = path.stat().st_size
        except FileNotFoundError:
            return set()
        cached = self._cache.get(str(path))
        if cached and cached[0] == size:
            return cached[1]
        ids: set[str] = set()
        for body in path.read_bytes().decode("utf-8", errors="replace").split("\n"):
            try:
                line = json.loads(body)
            except ValueError:
                continue
            if isinstance(line, dict) and isinstance(line.get("id"), str):
                ids.add(line["id"])
        self._cache[str(path)] = (size, ids)
        return ids

    def holds(self, line: dict) -> bool:
        """Does the line's UTC day already hold its id?"""

        day = _day(line)
        return any(line["id"] in self._ids(path) for path in spaces_mod.day_files(self.folder)
                   if path.name.split(".", 1)[0] == day)

    def append(self, lines: Iterable[dict]) -> int:
        """Append the lines whose id the day doesn't hold yet, by UTC day; returns how many were written."""

        by_day: dict[str, list[dict]] = {}
        for line in lines:
            by_day.setdefault(_day(line), []).append(line)
        written = 0
        for day, group in sorted(by_day.items()):
            files = [p for p in spaces_mod.day_files(self.folder) if p.name.split(".", 1)[0] == day]
            held: set[str] = set()
            for path in files:
                held |= self._ids(path)
            new = []
            for line in group:
                if line["id"] not in held:
                    held.add(line["id"])
                    new.append(line)
            if not new:
                continue
            payload = "".join(_dump(line) for line in new)
            target = files[-1] if files else self.folder / f"{day}.jsonl"
            size = target.stat().st_size if target.exists() else 0
            if size and size + len(payload.encode("utf-8")) > ROLL_BYTES:
                match = spaces_mod.DAY_FILE.match(target.name)
                target = self.folder / f"{day}.{int(match.group(2) or 0) + 1}.jsonl"
            _append(target, payload)
            ids = self._ids(target) if target.exists() else set()
            ids |= {line["id"] for line in new}
            self._cache[str(target)] = (target.stat().st_size, ids)
            written += len(new)
        return written


class Pending:
    """``~/.vibetracks/pending.jsonl``: this host's events not yet flushed into the space."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.lines: list[dict] = []
        self.torn = 0
        try:
            raw = path.read_bytes().decode("utf-8", errors="replace")
        except FileNotFoundError:
            raw = ""
        chunks = raw.split("\n")
        if chunks and chunks[-1].strip():
            self.torn += 1            # a crash mid-append: that line was never acknowledged; its source still has it
        for body in chunks[:-1]:
            try:
                line = json.loads(body)
            except ValueError:
                continue
            if isinstance(line, dict) and isinstance(line.get("id"), str):
                self.lines.append(line)
        self.ids = {line["id"] for line in self.lines}

    def add(self, lines: Iterable[dict], flushed: "DayLog | None" = None) -> int:
        """Append the lines neither pending nor already flushed into ``flushed`` (a re-emitted line is not new)."""

        new = []
        for line in lines:
            if line["id"] not in self.ids and not (flushed is not None and flushed.holds(line)):
                self.ids.add(line["id"])
                new.append(line)
        if new:
            _append(self.path, "".join(_dump(line) for line in new))
            self.lines.extend(new)
        return len(new)

    def clear(self) -> None:
        _write_atomic(self.path, "")
        self.lines, self.ids = [], set()


# ------------------------------------------------------------------------------------------------ the lock


#: This process's holder line for ingest.lock, by pid (a forked child writes its own).
_HOLDER: dict[int, str] = {}


@contextmanager
def ingest_lock(local: Path) -> Iterator[None]:
    """This host's ingest lock: an OS lock on an open handle of ``ingest.lock``, released by the kernel when the
    process dies. WHY never a lock file's existence: a crashed ingest would leave it behind and block every later one.
    Raises Busy when another process holds it."""

    local.mkdir(parents=True, exist_ok=True)
    handle = open(local / "ingest.lock", "a+", encoding="utf-8")
    locked = False
    try:
        try:
            locked = oslock.try_lock(handle)
        except OSError:
            locked = False
        if not locked:
            try:
                handle.seek(0)
                holder = handle.read().strip()
            except OSError:
                holder = ""
            raise Busy(f"another vt ingest holds {local / 'ingest.lock'}" + (f" ({holder})" if holder else "")) from None
        # WHY one line per process, written only when it is not already there: vt serve takes this lock twice a pass,
        # every 10 s, and a line with the time of each hold rewrote the file each time (see LIVE_REFRESH_S). It names
        # who holds the lock (a waiting ingest's Busy says so), and since when this process first held it.
        line = _HOLDER.setdefault(os.getpid(), f"pid {os.getpid()} since {rules.fmt_ts(_now())}\n")
        handle.seek(0)
        if handle.read() != line:
            handle.seek(0)
            handle.truncate()
            handle.write(line)
            handle.flush()
        yield
    finally:
        if locked:
            try:
                oslock.unlock(handle)
            except OSError:
                pass
        handle.close()


# ------------------------------------------------------------------------------------------------ the adapters


#: The agents whose adapter ships beside this package (``<package parent>/vt_adapters/<module>``), by agent name.
BUNDLED = {"claude-code": "claude_code", "codex": "codex", "notes": "notes"}
#: The bundled adapters' package folder: a name, never imported (PEP 0011 §8: the core never imports vt_adapters).
BUNDLED_PACKAGE = "vt_adapters"


def bundled_root() -> Path:
    """The folder holding the ``vibetracks`` package (a checkout's root, or site-packages)."""

    return Path(__file__).resolve().parents[2]


def is_bundled(exe: Path) -> bool:
    return exe.name == "__main__.py" and exe.parent.parent.name == BUNDLED_PACKAGE


def adapter_command(exe: Path, mode: str) -> list[str]:
    """How to run an adapter :func:`find_adapters` found in ``mode`` (poll, doctor, session-env): its executable, or
    for one bundled beside this package, ``[python, -m, <package>.<module>, mode]``."""

    if is_bundled(exe):
        return [sys.executable, "-m", f"{exe.parent.parent.name}.{exe.parent.name}", mode]
    return [str(exe), mode]


def adapter_env(exe: Path, env: dict[str, str]) -> dict[str, str]:
    """``env`` for :func:`adapter_command`: a bundled adapter gets its package's parent first on PYTHONPATH, so
    ``-m`` finds it from any cwd."""

    if not is_bundled(exe):
        return env
    root = str(exe.parents[2])
    rest = env.get("PYTHONPATH")
    return {**env, "PYTHONPATH": root + (os.pathsep + rest if rest else "")}


def find_adapters(config: cfg.Config | None = None) -> dict[str, Path]:
    """``{agent: executable}`` for every ``vt-adapter-<agent>`` on PATH, first hit per agent (git's ``git-<cmd>``
    rule); on Windows only names with a PATHEXT extension. config.toml ``[ingest] adapters = [...]`` limits the set.

    PATH first. An agent in :data:`BUNDLED` with no executable on PATH, whose ``<package parent>/vt_adapters/<module>/
    __main__.py`` exists, maps to that file: :func:`adapter_command` runs it as ``python -m``. WHY (fix round C-14):
    vt run from a branch checkout (``python -m vibetracks``) found no adapter, because only the installed Stable puts
    them on PATH, so it ingested nothing and every track read 0 sessions; this shows agents from a checkout without
    replacing the installed Stable. The core checks the path and never imports the package."""

    try:
        allow = (config or cfg.read_config()).section("ingest").get("adapters")
    except cfg.ConfigError:
        allow = None
    exts = [e.lower() for e in os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD").split(";") if e] if os.name == "nt" else []
    found: dict[str, Path] = {}
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        if not folder:
            continue
        try:
            # WHY only the adapter names become Paths (2026-11-13): this runs every 10 s pass, and a Path for each of
            # /usr/bin's thousands of entries, sorted, was ~6 % of the tick; the order among the adapters is the same
            with os.scandir(folder) as scan:
                entries = sorted(Path(entry.path) for entry in scan if entry.name.startswith(ADAPTER_PREFIX))
        except OSError:
            continue
        for path in entries:
            if not path.name.startswith(ADAPTER_PREFIX):
                continue
            name = path.name[len(ADAPTER_PREFIX):]
            if os.name == "nt":
                stem, dot, ext = name.rpartition(".")
                if not dot or f".{ext.lower()}" not in exts:
                    continue
                name = stem
            elif not (path.is_file() and os.access(path, os.X_OK)):
                continue
            if not name or name in found or (isinstance(allow, list) and name not in allow):
                continue
            found[name] = path
    root = bundled_root()
    for name, module in BUNDLED.items():
        main = root / BUNDLED_PACKAGE / module / "__main__.py"
        if name in found or (isinstance(allow, list) and name not in allow) or not main.is_file():
            continue
        found[name] = main
    return found


@dataclass
class AdapterPoll:
    name: str
    events: list[dict] = field(default_factory=list)
    status: dict[str, Any] = field(default_factory=dict)
    dropped: int = 0
    session_env: str | None = None


def poll_adapter(name: str, exe: Path, host: str, timeout: int = ADAPTER_TIMEOUT_S) -> AdapterPoll:
    """Run ``<exe> poll`` and split its stdout into events and its status line (a failure is ``ok: false``)."""

    result = AdapterPoll(name)
    # WHY VT_HOST too: the adapters read ``--host`` > ``$VT_HOST`` > host.json. Without overriding it, a VT_HOST left in
    # this process's environment made every adapter line name another host; they were all dropped below, after the
    # adapter had already saved its cursor past them, so they were lost.
    env = adapter_env(exe, dict(os.environ, VT_HOST_ID=host, VT_HOST=host, VT_HOME=str(cfg.local_dir())))
    try:
        done = subprocess.run(adapter_command(exe, "poll"), capture_output=True, timeout=timeout, env=env,
                              stdin=subprocess.DEVNULL)
        out, code, problem = done.stdout.decode("utf-8", errors="replace"), done.returncode, None
        if code != 0:
            tail = done.stderr.decode("utf-8", errors="replace").strip().splitlines()[-1:] or [f"exit {code}"]
            problem = f"poll exited {code}: {tail[0]}"[:200]
    except subprocess.TimeoutExpired:
        out, problem = "", f"poll took longer than {timeout} s"
    except OSError as exc:
        out, problem = "", f"could not start {exe.name}: {exc.strerror or exc}"[:200]
    bodies = [b for b in out.splitlines() if b.strip()]
    status = None
    if bodies:
        try:
            last = json.loads(bodies[-1])
        except ValueError:
            last = None
        if isinstance(last, dict) and last.get("schema") == "vt-adapter/1":
            status, bodies = last, bodies[:-1]
    for body in bodies:
        try:
            line = json.loads(body)
        except ValueError:
            result.dropped += 1
            continue
        if not isinstance(line, dict) or line.get("schema") != "vt-event/1" or not isinstance(line.get("id"), str):
            result.dropped += 1
            continue
        line.setdefault("host", host)
        if line["host"] != host or _check_line(line):
            result.dropped += 1
            continue
        result.events.append(line)
    if status is None or schema.validator("vt-adapter-1", "read").errors(status):
        result.status = {"name": name, "ok": False, "problem": problem or "no vt-adapter/1 status line",
                         "sees_all": False, "open": [], "unsure": []}
        return result
    result.session_env = status.get("session_env")
    result.status = {"name": status.get("name") or name, "ok": bool(status.get("ok")) and problem is None,
                     "problem": (problem or status.get("problem") or None),
                     "sees_all": bool(status.get("sees_all")),
                     "open": list(dict.fromkeys(status.get("open") or []))[:500],
                     "unsure": list(dict.fromkeys(status.get("unsure") or []))[:500]}
    if result.dropped:
        # WHY first, never only when there is no other problem: the codex adapter always reports its skipped .zst
        # rollouts, and that note hid a drop of every line it printed.
        dropped = f"{result.dropped} line(s) were not vt-event/1 lines for this host; dropped"
        result.status["problem"] = f"{dropped}; {result.status['problem']}" if result.status["problem"] else dropped
    if result.status["problem"]:
        result.status["problem"] = str(result.status["problem"])[:200]
    return result


# ------------------------------------------------------------------------------------------------ one pass


def _os_word() -> str:
    return {"linux": "linux", "darwin": "darwin", "win32": "windows"}.get(sys.platform, "other")


def _version() -> str:
    try:
        from .. import __version__  # noqa: PLC0415

        return str(__version__)
    except Exception:  # noqa: BLE001
        return "unknown"


def _read_state(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _late_id(spool_name: str, index: int, body: str) -> str:
    """An id for a spool line written without one: derived from the spool file and the line, so a re-drain derives
    the same id and the dedupe still holds."""

    return hashlib.sha256(f"{spool_name}\n{index}\n{body}".encode("utf-8")).hexdigest()[:24]


@dataclass
class Pass:
    host: str
    now: datetime
    spooled_events: int = 0
    spooled_records: int = 0
    adapter_events: int = 0
    pending_added: int = 0
    #: of ``pending_added``, the URGENT ones (an ask, a session's end, an error turn): the tick computes them at once
    urgent_added: int = 0
    records_written: int = 0
    flushed: int = 0
    live_copied: bool = False
    spool_files: int = 0
    bad_files: int = 0
    bad_lines: int = 0
    late_ids: int = 0
    failures: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    adapters: list[dict] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(self.pending_added or self.records_written or self.flushed or self.live_copied)

    def as_dict(self) -> dict[str, Any]:
        return {"host": self.host, "now": rules.fmt_ts(self.now), "changed": self.changed,
                "spool_files": self.spool_files, "spooled_events": self.spooled_events,
                "spooled_records": self.spooled_records, "adapter_events": self.adapter_events,
                "pending_added": self.pending_added, "urgent_added": self.urgent_added,
                "records_written": self.records_written,
                "flushed": self.flushed, "live_copied": self.live_copied, "bad_files": self.bad_files,
                "bad_lines": self.bad_lines, "late_ids": self.late_ids, "failures": self.failures,
                "notes": self.notes, "adapters": self.adapters}


class Ingest:
    """One ``vt ingest`` pass; :func:`run_once` takes the lock and runs it."""

    def __init__(self, config: cfg.Config, host: str, now: datetime) -> None:
        self.config = config
        self.host = host
        self.now = now
        self.local = cfg.local_dir()
        self.result = Pass(host, now)
        self.spaces = spaces_mod.spaces(config)
        home = config.home_space()
        self.home = home.path if home is not None else None
        self.pending = Pending(self.local / "pending.jsonl")
        self.home_log = DayLog(self.home / "events" / host) if self.home is not None else None

    # -- routing
    def _record_root(self, line: dict) -> Path | None:
        wanted = line.pop("spool_space", None)
        if isinstance(wanted, str) and wanted:
            for space in self.spaces:
                if space.name == wanted:
                    return space.root
            self.result.notes.append(f"record {line.get('id')}: no space {wanted!r} here; filed in the home space")
            return self.home
        track = line.get("track")
        if isinstance(track, str):
            found = spaces_mod.find_track(track, self.config, self.host, only=self.spaces)
            if found is not None:
                return found[0].root
        # WHY the home space is a safe fallback: the core reads a track's records from every space (PEP 0011 §2.5)
        return self.home

    def write_records(self, lines: list[dict]) -> int:
        by_root: dict[Path, list[dict]] = {}
        for line in lines:
            root = self._record_root(line)
            if root is None:
                raise OSError("no home space to file records in: run `vt init`")
            by_root.setdefault(root, []).append(line)
        written = 0
        for root, group in by_root.items():
            written += DayLog(root / "records" / self.host).append(group)
        return written

    # -- 1. the spool
    def drain(self) -> None:
        for folder in spool_dirs(self.config):
            try:
                names = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix == ".jsonl"
                               and not p.name.startswith("."))
            except OSError:
                continue
            for path in names:
                self._drain_file(path)

    def _drain_file(self, path: Path) -> None:
        try:
            text = path.read_bytes().decode("utf-8", errors="replace")
        except OSError as exc:
            self.result.failures.append(f"{path}: {exc}")
            return
        self.result.spool_files += 1
        events: list[dict] = []
        records: list[dict] = []
        bad = 0
        for index, body in enumerate(text.split("\n")):
            if not body.strip():
                continue
            try:
                line = json.loads(body)
            except ValueError:
                bad += 1
                continue
            if not isinstance(line, dict):
                bad += 1
                continue
            line.setdefault("host", self.host)
            target = line.pop("spool_space", None)
            if target is not None and line.get("schema") == "vt-record/1":
                line["spool_space"] = target          # routing only: _record_root pops it before the line is written
            if not isinstance(line.get("id"), str) or not line["id"]:
                line["id"] = _late_id(path.name, index, body)
                self.result.late_ids += 1
            if line["host"] != self.host or _check_line(line):
                bad += 1
                continue
            (events if line.get("schema") == "vt-event/1" else records).append(line)
        try:
            self._pend(events)
            self.result.records_written += self.write_records(records)
        except OSError as exc:
            self.result.failures.append(f"{path.name}: {exc}")   # stays in the spool; retried next pass
            return
        self.result.spooled_events += len(events)
        self.result.spooled_records += len(records)
        if _after_append is not None:
            _after_append(path)
        if bad:
            self.result.bad_files += 1
            self.result.bad_lines += bad
            target = path.parent / "bad" / path.name
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(path, target)
            self.result.notes.append(f"{path.name}: {bad} bad line(s); the file is kept in {target.parent}")
        else:
            try:
                path.unlink()
            except FileNotFoundError:
                pass

    def _pend(self, events: list[dict]) -> None:
        """Into pending.jsonl, counting what is new (and of it, what is urgent: core/service.py computes those at once)."""

        held = len(self.pending.lines)
        self.result.pending_added += self.pending.add(events, self.home_log)
        self.result.urgent_added += sum(1 for line in self.pending.lines[held:] if _urgent(line))

    # -- 2. the adapters
    def poll(self, adapters: dict[str, Path] | None = None) -> list[dict]:
        statuses = []
        envs: dict[str, Any] = {}
        for name, exe in (adapters if adapters is not None else find_adapters(self.config)).items():
            polled = poll_adapter(name, exe, self.host)
            try:
                self._pend(polled.events)
            except OSError as exc:
                self.result.failures.append(f"pending.jsonl: {exc}")
            self.result.adapter_events += len(polled.events)
            statuses.append(polled.status)
            envs[polled.status["name"]] = {"path": str(exe), "session_env": polled.session_env}
            self.result.adapters.append({"name": polled.status["name"], "ok": polled.status["ok"],
                                         "events": len(polled.events), "open": len(polled.status["open"]),
                                         "problem": polled.status.get("problem")})
        if envs:
            # WHY kept locally: the person-only CLI verbs refuse inside an agent session, detected by the env var each
            # adapter names (PEP 0011 §2.5); vt-live/1 has no field for it, so it lives beside the cursors.
            try:
                _write_changed(self.local / "adapters.json", json.dumps(envs, indent=1, sort_keys=True) + "\n")
            except OSError:
                pass
        return statuses

    # -- 3, 4. live file and flush
    def live_doc(self, statuses: list[dict], failures: int, problem: str | None) -> dict[str, Any]:
        try:
            name = cfg.load_host().get("name") or ""
        except cfg.ConfigError:
            name = ""
        adapters = [dict(s) for s in statuses]
        if failures >= FAILURES_SHOWN and problem:
            # WHY an entry of its own: vt-live/1 carries problems per adapter only, and a failing append must be seen
            # ("repeated failures show in the live file's problem", PEP 0011 §3). No session's sid starts "ingest:".
            adapters.append({"name": "ingest", "ok": False, "problem": f"{failures} passes failed: {problem}"[:200],
                             "sees_all": False, "open": [], "unsure": []})
        doc = {"schema": "vt-live/1", "ts": rules.fmt_ts(self.now), "ttl_s": TTL_S, "host": self.host,
               "host_name": name[:80], "os": _os_word(), "vt": _version(), "adapters": adapters}
        if not name:
            doc.pop("host_name")
        return doc

    def flush(self, force: bool) -> int:
        if not self.pending.lines:
            return 0
        if self.home is None:
            self.result.notes.append("no home space: events stay in pending.jsonl (run `vt init`)")
            return 0
        written = DayLog(self.home / "events" / self.host).append(self.pending.lines)
        self.pending.clear()
        return written


def run_once(config: cfg.Config | None = None, now: datetime | None = None, flush: bool = False,
             adapters: dict[str, Path] | None = None, poll: bool = True) -> Pass:
    """One ingest pass under the lock. Raises Busy when another ingest holds it, ConfigError with no machine id."""

    config = config or cfg.read_config()
    host = cfg.this_host()
    now = now or _now()
    local = cfg.local_dir()
    with ingest_lock(local):
        run = Ingest(config, host, now)
        state_path = local / "cursors" / "ingest.json"
        state = _read_state(state_path)
        held_state = dict(state)
        run.drain()
        # ad-hoc pytest runs the vt_pytest_json plugin spooled, filed under the track whose suite they ran (PEP 0012
        # §2.4); best-effort, it never raises
        from ..spec.spool import drain as drain_pytest  # noqa: PLC0415 - spec code loads only here
        run.result.notes.extend(drain_pytest(config, now))
        # WHY no live file without a poll: a live file's ts says "this is what runs now"; rewriting it from old statuses
        # would make stale open lists look fresh.
        statuses = run.poll(adapters) if poll else None
        failures = int(state.get("failures") or 0) + 1 if run.result.failures else 0
        problem = run.result.failures[-1] if run.result.failures else None
        if statuses is not None:
            # every poll: this host's own current live file (vt state reads it for this host); one that says the same
            # but its time is left as it is for up to LIVE_REFRESH_S (an idle pass writes nothing)
            doc = run.live_doc(statuses, failures, problem)
            held = _read_state(local / "live.json")
            if not (_same_but(held, doc, "ts") and _fresh(held.get("ts"), now, LIVE_REFRESH_S)):
                try:
                    _write_atomic(local / "live.json", json.dumps(doc, indent=1) + "\n")
                except OSError as exc:
                    run.result.failures.append(f"live.json: {exc}")
        # the synced copies, batched
        last_flush = state.get("last_flush")
        due = (flush or last_flush is None or any(_urgent(line) for line in run.pending.lines)
               or (now - rules.parse_ts(last_flush)).total_seconds() >= FLUSH_EVERY_S)
        if due and run.pending.lines:
            try:
                run.result.flushed = run.flush(flush)
                state["last_flush"] = rules.fmt_ts(now)
            except OSError as exc:
                run.result.failures.append(f"flush: {exc}")
        elif due:
            state["last_flush"] = rules.fmt_ts(now)
        if statuses is None:
            pass
        elif run.home is not None:
            live = run.live_doc(statuses, failures, problem)
            opened = {a["name"]: sorted(a.get("open") or []) for a in live["adapters"]}
            synced_at = state.get("live_synced_at")
            if (flush or synced_at is None or opened != state.get("live_open")
                    or (now - rules.parse_ts(synced_at)).total_seconds() >= LIVE_EVERY_S):
                try:
                    _write_atomic(run.home / "events" / host / "live.json", json.dumps(live, indent=1) + "\n")
                    run.result.live_copied = True
                    state["live_synced_at"] = rules.fmt_ts(now)
                    state["live_open"] = opened
                except OSError as exc:
                    run.result.failures.append(f"live copy: {exc}")
        else:
            run.result.notes.append("no home space: the live file stays local (run `vt init`)")
        state["failures"] = int(state.get("failures") or 0) + 1 if run.result.failures else 0
        state["last_problem"] = run.result.failures[-1] if run.result.failures else None
        # WHY the same rule as the live file: ``last_pass`` alone moving is not worth a write each pass (``vt status``
        # shows it; it is never more than LIVE_REFRESH_S behind), anything else in the cursor is written at once
        if not (_same_but(held_state, state, "last_pass") and _fresh(held_state.get("last_pass"), now, LIVE_REFRESH_S)):
            state["last_pass"] = rules.fmt_ts(now)
            try:
                _write_atomic(state_path, json.dumps(state, indent=1, sort_keys=True) + "\n")
            except OSError as exc:
                run.result.failures.append(f"cursor: {exc}")
        return run.result


# ------------------------------------------------------------------------------------------------ the command


def _say(result: Pass) -> str:
    parts = [f"spool {result.spool_files} file(s) → {result.spooled_events} event(s), {result.spooled_records} record(s)",
             f"adapters {len(result.adapters)} → {result.adapter_events} event(s)",
             f"pending +{result.pending_added}", f"flushed {result.flushed}",
             "live copied" if result.live_copied else "live local"]
    text = "vt ingest: " + " · ".join(parts)
    for note in result.notes + [f"failed: {f}" for f in result.failures]:
        text += f"\n  {note}"
    return text


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vt ingest", description=__doc__.split("\n\n")[0])
    parser.add_argument("--once", action="store_true", help="one pass, then exit (default: poll every 10 s)")
    parser.add_argument("--flush", action="store_true", help="flush pending events and the live file now")
    parser.add_argument("--no-adapters", action="store_true", help="drain the spool only")
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    stop = {"now": False}

    def _stop(_signum: int, _frame: Any) -> None:
        stop["now"] = True

    if not args.once:
        signal.signal(signal.SIGTERM, _stop)
        signal.signal(signal.SIGINT, _stop)
    while True:
        started = time.monotonic()
        try:
            result = run_once(flush=args.flush, poll=not args.no_adapters)
        except Busy as exc:
            print(f"vt ingest: {exc}", file=sys.stderr)
            if args.once:
                return BUSY_EXIT
        except cfg.ConfigError as exc:
            print(f"vt ingest: {exc}", file=sys.stderr)
            return 1
        else:
            print(json.dumps(result.as_dict()) if args.json else _say(result), flush=True)
            if args.once:
                return 1 if result.failures else 0
        while not stop["now"] and time.monotonic() - started < POLL_S:
            time.sleep(0.2)
        if stop["now"]:
            return 0


__all__ = ["BUSY_EXIT", "Busy", "DayLog", "Ingest", "Pass", "Pending", "find_adapters", "fallback_spool",
           "ingest_lock", "main", "mint_id", "poll_adapter", "run_once", "spool", "spool_dirs"]
