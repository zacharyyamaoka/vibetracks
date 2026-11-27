"""Live push (PEP 0017): ``vt serve`` notices a new file as it lands and tells the open page, instead of a timer.

Two parts, each one daemon thread:

- :class:`Watcher` (only while vt serve ticks) looks at the files ``vt state`` reads: each space folder (notes,
  producer folders, peers' synced copies), the host-local producer folders the notes declare (``{local}``,
  ``{repo, path}``), the spools a click lands in, and ``config.toml``. Every ``WATCH_S`` it compares each file's size,
  modification time and inode with the last look; on a change it waits for the writer to finish (``SETTLE_S`` of quiet,
  at most ``SETTLE_MAX_S``), then sets the tick's ``wake``, so the next pass runs at once and recomputes state (the
  same pass under the same lock, only sooner: core/service.loop). WHY a scan and not inotify: the standard library has
  no file-change API, and vt runs on Linux, macOS and Windows; a look at the ~2k files of a real machine costs ~13 ms.
  WHY a file's modification time is fine here although vt state never reads one (PEP 0011 §1, "Time"): it is only
  the trigger to look again, never a value that reaches the bundle.
- :class:`Hub` looks at the bundle this launch serves (``state.json`` and ``tracks/*.json``; not ``bundle.json``, which
  every pass rewrites with its compute time) after each tick pass and every ``BUNDLE_S``, and on a change raises its
  version and wakes every ``GET /api/events`` stream. WHY watch the served bundle and not the tick: a lane serving
  with ``--no-tick`` shows a bundle someone else's ``vt state`` writes, and its page goes live the same way.

Never watched: a space's ``exports/`` (what an export writes), this host's own ``events/<host>/`` and
``records/<host>/`` (what the tick's own ingest writes), names starting with a dot (a writer's temp file before its
rename), ``<vt home>`` apart from its spool (the bundle, cursors, live.json and pending.jsonl are the tick's own
output: watching them would wake the tick with its own writes, pass after pass).

**A person's file or a producer's** (2026-11-13, PEP 0017 §7). Every change wakes the tick; a change to a file a person
writes also sets ``person``, so with no page open the pass computes it at once, while a producer's data waits for the
minute floor. A producer's data: a host-local folder a note declares (``vibe-kpi``, ``vibe-history``), a space's
``producers/`` and ``events/``, and a peer's copies of them (``hosts/<peer>/producers/``, ``hosts/<peer>/events/``). The
spools too: what a spool file says is ingest's to judge (a record or an ask computes at once, a beat waits). Everything
else is a person's: config.toml, a note, ``space.yaml``, a share, a view file, a raw file, a feedback note or its
attachment, a peer's records and notes.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

from ..core import rawfile

WATCH_S = 1.0
#: The feedback notes' own look (PEP 0023): a saved note reaches the page in about a second
NOTES_S = 0.25
SETTLE_S = 0.15
SETTLE_MAX_S = 1.0
ROOTS_EVERY_S = 10.0
BUNDLE_S = 1.0
#: The longest a stream stays silent: a comment line, so the page (and a proxy) can tell a quiet stream from a dead one
HEARTBEAT_S = 15.0
#: Past this many files a look stops descending (a note that declares a whole checkout as its producer folder)
MAX_FILES = 20000


def _now() -> str:
    from ..core import rules  # noqa: PLC0415

    return rules.fmt_ts(datetime.now(timezone.utc))


#: Under a space (and under each peer's copy in it), the folders that hold a producer's or an adapter's data
DATA_DIRS = frozenset({"producers", "events"})


class Root:
    """A folder looked at recursively, or one file; ``skip`` are paths under it never looked at. ``kind`` says whose files
    it holds: ``person`` (config.toml, a feedback folder), ``data`` (a producer's folder, a spool) or ``space`` (a
    person's, apart from :data:`DATA_DIRS` at its root and in each ``hosts/<peer>/``)."""

    def __init__(self, path: Path, skip: Iterable[Path] = (), kind: str = "person") -> None:
        if kind not in ("person", "data", "space"):
            raise ValueError(f"a root holds person, data or space files, not {kind!r}")
        self.path = Path(path)
        self.skip = frozenset(str(p) for p in skip)
        self.kind = kind

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Root) and (self.path, self.skip, self.kind) == (other.path, other.skip, other.kind)

    def __hash__(self) -> int:
        return hash((self.path, self.skip, self.kind))

    def holds(self, path: str) -> bool:
        return path == str(self.path) or path.startswith(str(self.path) + os.sep)

    def is_data(self, path: str) -> bool:
        """Whether a changed file under this root is a producer's data (it waits for the floor with no page open)."""

        if self.kind != "space":
            return self.kind == "data"
        parts = Path(path).relative_to(self.path).parts
        if parts[:1] == ("hosts",) and len(parts) > 2:
            parts = parts[2:]
        return len(parts) > 1 and parts[0] in DATA_DIRS


def inputs() -> list[Root]:
    """What ``vt state`` reads on this machine, as the tick finds it: config.toml's spaces, the host-local producer
    folders the notes declare, the spools ingest drains, and config.toml itself."""

    from ..core import config as cfg  # noqa: PLC0415
    from ..core import ingest, state  # noqa: PLC0415

    try:
        config = cfg.read_config()
    except cfg.ConfigError:
        return []
    from ..core import feedback_notes  # noqa: PLC0415

    me = cfg.this_host_or_none()
    roots = [Root(config.path)]
    for space in config.spaces.values():
        skip = [space.path / "exports"]
        if me:
            skip += [space.path / "events" / me, space.path / "records" / me]
        roots.append(Root(space.path, skip, kind="space"))
    # WHY data: a spool file is a record, an ask or a beat, and ingest tells them apart in the pass this wakes
    roots += [Root(folder, kind="data") for folder in ingest.spool_dirs(config)]
    try:
        ctx = state.context_of(config, datetime.now(timezone.utc))
        local = state.local_roots(ctx)
        folders = feedback_notes.folders(ctx.feedback_folder, {space.name: space.path for space in ctx.spaces})
        people = {os.path.realpath(root) for folder in folders for root in (folder, feedback_notes.attachments_of(folder))}
    except Exception:  # noqa: BLE001 - no machine id yet, or a note vt state reports itself: the spaces still count
        local, people = {}, set()
    # a declared local folder is a producer's (vibe-kpi, vibe-history); the feedback notes and attachments are a person's
    roots += [Root(held.path, kind="person" if os.path.realpath(held.path) in people else "data")
              for held in local.values() if held.kind == "dir"]
    return list(dict.fromkeys(roots))


def look(roots: Iterable[Root], limit: int = MAX_FILES) -> dict[str, tuple[int, int, int]]:
    """path -> (size, mtime_ns, inode) of every file under the roots, dot names and ``skip`` left out."""

    out: dict[str, tuple[int, int, int]] = {}
    stack: list[tuple[str, frozenset[str]]] = []
    for root in roots:
        try:
            info = os.stat(root.path)
        except OSError:
            continue
        if os.path.isdir(root.path):
            stack.append((str(root.path), root.skip))
        else:
            out[str(root.path)] = (info.st_size, info.st_mtime_ns, info.st_ino)
    while stack and len(out) < limit:
        folder, skip = stack.pop()
        try:
            entries = list(os.scandir(folder))
        except OSError:
            continue
        for entry in entries:
            if entry.name.startswith(".") or entry.path in skip:
                continue
            try:
                if entry.is_dir(follow_symlinks=False):
                    stack.append((entry.path, skip))
                elif entry.is_file():
                    info = entry.stat()
                    out[entry.path] = (info.st_size, info.st_mtime_ns, info.st_ino)
            except OSError:
                continue
    return out


class Watcher:
    """The thread that wakes the tick when a file vt state reads changes (see the module's docstring)."""

    def __init__(self, wake: threading.Event, roots: Callable[[], list[Root]] = inputs, interval: float = WATCH_S,
                 settle: float = SETTLE_S, settle_max: float = SETTLE_MAX_S,
                 person: threading.Event | None = None) -> None:
        self.wake = wake
        #: set with ``wake`` when a change is a person's file (see the module's docstring); None: not told apart
        self.person = person
        self.roots_of = roots
        self.interval = interval
        self.settle = settle
        self.settle_max = settle_max
        self.stop = threading.Event()
        self.roots: list[Root] = []
        self.files = 0
        self.changes = 0
        self.person_changes = 0
        self.last_change: str | None = None
        self.last_path: str | None = None
        self.thread = threading.Thread(target=self._run, name="vt-serve-watch", daemon=True)

    def start(self) -> "Watcher":
        self.thread.start()
        return self

    def close(self) -> None:
        self.stop.set()

    def _look(self) -> dict[str, tuple[int, int, int]]:
        seen = look(self.roots)
        self.files = len(seen)
        return seen

    def _run(self) -> None:
        self.roots = self.roots_of()
        roots_at = time.monotonic()
        seen = self._look()
        while not self.stop.wait(self.interval):
            if time.monotonic() - roots_at >= ROOTS_EVERY_S:
                # WHY again and again: a note that starts declaring a producer folder, or a space joined, is watched
                # from its next look without a restart
                fresh = self.roots_of()
                roots_at = time.monotonic()
                if fresh != self.roots:
                    self.roots = fresh
                    seen = self._look()
                    continue
            now = self._look()
            if now == seen:
                continue
            # the writer may be mid-way (a series line, then its catalog): wait for a quiet look, briefly
            deadline = time.monotonic() + self.settle_max
            while time.monotonic() < deadline and not self.stop.wait(self.settle):
                after = self._look()
                if after == now:
                    break
                now = after
            moved = [path for path in set(now) | set(seen) if now.get(path) != seen.get(path)]
            seen = now
            # PEP 0020: a raw file this process just wrote is the tick's own output, not a person's edit
            moved = [path for path in moved if not rawfile.is_own(path, now.get(path))]
            if not moved:
                continue
            self.changes += 1
            self.last_change = _now()
            self.last_path = sorted(moved)[0] if moved else None
            if self.person is not None and any(not self.is_data(path) for path in moved):
                self.person_changes += 1
                self.person.set()       # WHY before wake: the loop reads person once wake has ended its wait
            self.wake.set()

    def is_data(self, path: str) -> bool:
        """A producer's data, by the deepest root that holds it; a path no root holds counts as a person's."""

        held = [root for root in self.roots if root.holds(path)]
        return bool(held) and max(held, key=lambda root: len(str(root.path))).is_data(path)

    def health(self) -> dict[str, Any]:
        return {"files": self.files, "roots": len(self.roots), "changes": self.changes,
                "person_changes": self.person_changes, "last_change": self.last_change,
                "capped": self.files >= MAX_FILES}


#: A child process's whole program: the look at the feedback folders, each change a line, a blank line after each look that found any,
#: gone when vt serve is (its stdin closes). Stdlib, no imports of vt, -S: a few milliseconds of startup and no module of ours to keep in step.
NOTES_LOOK = r"""
import os, sys, threading, time
threading.Thread(target=lambda: (sys.stdin.read(), os._exit(0)), daemon=True).start()
pause, folders = float(sys.argv[1]), sys.argv[2:]
def look():
    out = {}
    for folder in folders:
        try:
            entries = list(os.scandir(folder))
        except OSError:
            continue
        for entry in entries:
            if entry.name.endswith(".md") and not entry.name.startswith("."):
                try:
                    info = entry.stat()
                except OSError:
                    continue
                out[entry.path] = (info.st_size, info.st_mtime_ns, info.st_ino)
    return out
seen = look()
while True:
    time.sleep(pause)
    now = look()
    moved = [p for p in set(now) | set(seen) if now.get(p) != seen.get(p)]
    seen = now
    if moved:
        sys.stdout.write("".join(p + "\n" for p in moved) + "\n")
        sys.stdout.flush()
"""


class NotesWatch:
    """The feedback folders, looked at 4 times a second by a process of its own (PEP 0023). WHY a process: each ``stat`` gives up the GIL
    to the pass running beside it, which keeps it for 5 ms, so a look at 600 notes took up to 3 s in vt serve's own process, measured, and
    a saved note took 7 s to reach the page; in a child it takes a millisecond. ``moved(paths)`` runs on this thread."""

    def __init__(self, folders: list[Path], moved: Callable[[list[str]], None], interval: float = NOTES_S) -> None:
        self.moved = moved
        # WHY cwd: Windows refuses to delete a folder that is a process's working directory, and this child can outlive vt
        # serve for a moment (a killed parent): it must not pin the caller's folder (a checkout, a scratch HOME, a test's
        # temp dir). vibetracks-dev CI run 45693736250 (windows, 2026-11-25); tests/test_child_cwd.py
        self.proc = subprocess.Popen([sys.executable, "-S", "-c", NOTES_LOOK, str(interval), *map(str, folders)], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                                     cwd=os.path.dirname(os.path.abspath(__file__)))
        self.thread = threading.Thread(target=self._run, name="vt-serve-notes", daemon=True)

    def start(self) -> "NotesWatch":
        self.thread.start()
        return self

    def _run(self) -> None:
        batch: list[str] = []
        for line in self.proc.stdout:
            path = line.rstrip("\n")
            if path:
                batch.append(path)
                continue
            try:
                self.moved(batch)
            except Exception:  # noqa: BLE001 - the full pass reads the same files and says what is wrong
                pass
            batch = []

    def close(self) -> None:
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=2)
        except (OSError, subprocess.TimeoutExpired):
            self.proc.kill()


class Hub:
    """The served bundle's version, raised when ``state.json`` or a track file changes; ``GET /api/events`` waits on
    it. One per launch."""

    def __init__(self, bundle: Path, interval: float = BUNDLE_S) -> None:
        self.bundle = Path(bundle)
        self.interval = interval
        self.version = 0
        self.at: str | None = None
        self.changed: list[str] = []
        self.clients = 0
        self.closed = False
        lock = threading.Lock()
        self._cond = threading.Condition(lock)
        # WHY a separate notification: tree readiness must not wake the bundle scanner or change bundle versions.
        self._updates = threading.Condition(lock)
        self._tree_serial = 0
        self._tree_ready: tuple[tuple[str, str, str], ...] = ()
        self._tree_at: float | None = None
        self._check_lock = threading.Lock()
        self._seen = self._look()
        self.thread = threading.Thread(target=self._run, name="vt-serve-push", daemon=True)

    def start(self) -> "Hub":
        self.thread.start()
        return self

    def _look(self) -> dict[str, tuple[int, int, int]]:
        files = [self.bundle / "state.json"]
        tracks = self.bundle / "tracks"
        try:
            files += sorted(p for p in tracks.iterdir() if p.suffix == ".json")
        except OSError:
            pass
        out = {}
        for path in files:
            try:
                info = os.stat(path)
            except OSError:
                continue
            out[path.relative_to(self.bundle).as_posix()] = (info.st_size, info.st_mtime_ns, info.st_ino)
        return out

    def check(self) -> bool:
        """Look at the bundle now (after a tick pass, and every ``interval``); True when it changed."""

        with self._check_lock:
            now = self._look()
            if now == self._seen:
                return False
            changed = sorted(name for name in set(now) | set(self._seen) if now.get(name) != self._seen.get(name))
            self._seen = now
        with self._cond:
            self.version += 1
            self.changed = changed
            self.at = _now()
            self._cond.notify_all()
            self._updates.notify_all()
        return True

    def _run(self) -> None:
        while True:
            with self._cond:
                if self.closed:
                    return
                self._cond.wait(self.interval)
                if self.closed:
                    return
            try:
                self.check()
            except Exception:  # noqa: BLE001 - a bundle mid-rename is looked at again next time
                pass

    def event(self, seen: int | None = None) -> dict[str, Any]:
        """What a stream sends: the version, when it was raised, and the files it changed (null when the reader missed
        a version in between: then everything is re-read)."""

        with self._cond:
            changed = self.changed if seen is None or seen == self.version - 1 else None
            return {"version": self.version, "at": self.at, "changed": changed}

    def tree_ready(self, ready: tuple[tuple[str, str, str], ...]) -> None:
        with self._updates:
            if self.closed or ready == self._tree_ready:
                return
            self._tree_ready = ready
            self._tree_serial += 1
            self._tree_at = time.time_ns() / 1_000_000
            self._updates.notify_all()

    def tree_event(self) -> dict[str, Any]:
        with self._updates:
            return {"serial": self._tree_serial, "at": self._tree_at,
                    "ready": [{"id": track, "head": head, "token": token} for track, head, token in self._tree_ready]}

    def wait(self, seen: int, timeout: float, *, tree: int | None = None) -> bool:
        """Wait until the version is past ``seen`` (True) or ``timeout`` passes or the hub closes (False)."""

        if tree is not None:
            with self._updates:
                self._updates.wait_for(lambda: self.closed or self.version != seen or self._tree_serial != tree, timeout)
                return not self.closed and (self.version != seen or self._tree_serial != tree)
        with self._cond:
            if self.version == seen and not self.closed:
                self._cond.wait(timeout)
            return self.version != seen and not self.closed

    def join(self) -> None:
        with self._cond:
            self.clients += 1

    def leave(self) -> None:
        with self._cond:
            self.clients -= 1

    def close(self) -> None:
        with self._cond:
            self.closed = True
            self._cond.notify_all()
            self._updates.notify_all()

    def health(self) -> dict[str, Any]:
        with self._cond:
            return {"version": self.version, "at": self.at, "clients": self.clients}
