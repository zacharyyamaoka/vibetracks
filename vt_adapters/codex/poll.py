"""``vt-adapter-codex poll``: the new ``vt-event/1`` lines since the last poll, then one ``vt-adapter/1`` status line.

**The cursor** (``<state>/cursor.json``) holds each rollout's fold state (``rollout.Rollout``), keyed by the file's
device and inode so an archived (renamed) file is followed, not re-read; a tombstone ``[offset, size]`` for a file
idle past the window; and the titles already emitted. It is written atomically after the lines are printed. WHY
after: a poll killed between the two prints the same lines again next time, with the same ids, and readers dedupe
on ``(host, id)``; written before, they would be lost.

**The watermark.** Each poll emits exactly the events whose time is at or before ``now - SETTLE_S``, in one order:
time, then sid, then the source line's position. Later ones wait in the cursor. WHY: a beat exists only once its
minute has closed, and an event a line describes is final once the line is written (Codex stamps a line when it
writes it), so every poll emits the next slice of one sorted sequence and three poll cadences give byte-identical
event files (PEP 0011 §2.3). The ``SETTLE_S`` margin covers a line stamped just before a poll but written just after.

**The window.** A first poll (an empty cursor, or ``--since``) emits the last 7 days; a file first seen later starts
at ``now - 7 d``. Rollout modification times are used only to skip files that can't hold anything new (never as an
event's time, PEP 0011 §1 "Time"): the projects tree holds months of rollouts, and a resumed old session's file is in
an old date folder, so the folder names can't be used for that.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta, tzinfo
from pathlib import Path
from typing import Any

from . import NAME, SESSION_ENV
from .common import fmt_ts, parse_ts, write_atomic
from .live import status
from .rollout import Context, Rollout, sort_key

CURSOR_VERSION = 1
WINDOW = timedelta(days=7)
#: Seconds an event waits before it is emitted (see the module docstring): one ingest cadence.
SETTLE_S = 10


@dataclass
class Result:
    events: list[dict] = field(default_factory=list)
    status: dict = field(default_factory=dict)
    stats: dict = field(default_factory=dict)


def rollout_files(home: Path) -> tuple[list[tuple[str, os.stat_result]], int]:
    """Every ``rollout-*.jsonl`` under ``sessions/`` and ``archived_sessions/`` with its stat, and the number of
    compressed ``.jsonl.zst`` rollouts skipped."""

    found: list[tuple[str, os.stat_result]] = []
    compressed = 0
    for base in (home / "sessions", home / "archived_sessions"):
        for directory, _dirs, files in os.walk(base):
            for name in files:
                if not name.startswith("rollout-"):
                    continue
                if name.endswith(".jsonl.zst"):
                    compressed += 1
                    continue
                if not name.endswith(".jsonl"):
                    continue
                path = os.path.join(directory, name)
                try:
                    found.append((path, os.stat(path)))
                except OSError:
                    continue
    return found, compressed


def _reader(path: str):
    def read(offset: int) -> bytes | None:
        try:
            with open(path, "rb") as handle:
                handle.seek(offset)
                return handle.read()
        except OSError:
            return None
    return read


class Poller:
    def __init__(self, homes: list[Path], state: Path, host: str, now: datetime, tz: tzinfo | None = None,
                 since: datetime | None = None, proc_root: str = "/proc", settle_s: float = SETTLE_S,
                 save: bool = True):
        self.homes = [Path(h) for h in homes]
        self.state = Path(state)
        self.ctx = Context(host=host, tz=tz)
        self.now = now
        self.since = since
        self.proc_root = proc_root
        self.settle_s = settle_s
        self.save = save

    # -------------------------------------------------------------- cursor

    def _load(self) -> dict:
        try:
            data = json.loads((self.state / "cursor.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = None
        if not isinstance(data, dict) or data.get("version") != CURSOR_VERSION or self.since is not None:
            start = self.since or (self.now - WINDOW)
            return {"version": CURSOR_VERSION, "since": fmt_ts(start), "fresh": True, "files": {}, "tombs": {},
                    "titles": {}}
        data["fresh"] = False
        return data

    def _save(self, cursor: dict, files: dict[str, Rollout]) -> None:
        cursor = dict(cursor)
        cursor.pop("fresh", None)
        cursor["files"] = {key: r.to_json() for key, r in sorted(files.items())}
        # WHY never sort_keys: a pending event comes back from the cursor with the key order it was built in, so an
        # event printed after a poll boundary has the same bytes as one printed in the poll that built it (the
        # three-cadence test caught exactly this).
        write_atomic(self.state / "cursor.json", json.dumps(cursor, separators=(",", ":")) + "\n")

    # -------------------------------------------------------------- poll

    def run(self) -> Result:
        result = Result()
        cursor = self._load()
        files = {key: Rollout.from_json(data) for key, data in (cursor.get("files") or {}).items()}
        tombs: dict[str, list] = cursor.get("tombs") or {}
        window_start = fmt_ts(self.now - WINDOW)
        since_new = cursor["since"] if cursor["fresh"] else window_start
        watermark = fmt_ts(self.now - timedelta(seconds=self.settle_s))
        compressed = 0
        unreadable = 0
        present: set[str] = set()
        homes_found = [home for home in self.homes if (home / "sessions").is_dir()]
        for home in homes_found:
            listing, zst = rollout_files(home)
            compressed += zst
            for path, info in listing:
                key = f"{info.st_dev}:{info.st_ino}"
                present.add(key)
                state = files.get(key)
                if state is None:
                    tomb = tombs.get(key)
                    if tomb is not None and tomb[1] == info.st_size:
                        continue                       # idle past the window and unchanged
                    if tomb is None and datetime.fromtimestamp(info.st_mtime).astimezone() < self.now - WINDOW:
                        continue                       # never in the window: nothing to emit
                    state = Rollout(key=key, path=path, home=str(home), since=since_new)
                    if tomb is not None:
                        # woken: its start was emitted before; read its meta for the sid, then go on from the offset
                        state.quiet = True
                        state.fold_bytes(self.ctx, _first_line(path))
                        state.quiet = False
                        state.offset, state.size = tomb[0], tomb[0]
                        state.since = window_start
                        tombs.pop(key, None)
                    files[key] = state
                state.path = path
                if info.st_size < state.offset:
                    files[key] = state = Rollout(key=key, path=path, home=str(home), since=since_new)  # rewritten
                if info.st_size != state.size:
                    state.fold_bytes(self.ctx, _reader(path))
                    state.size = info.st_size
                unreadable += state.bad
        self._titles(cursor, files, {tomb[2] for tomb in tombs.values() if len(tomb) > 2})
        ready: list[list] = []
        for state in files.values():
            state.close_minutes(self.ctx, watermark)
            ready.extend(state.take(watermark))
        ready.sort(key=sort_key)
        result.events = [event for _seq, event in ready]
        # memory stays bounded: a file with nothing in flight and idle past the window becomes a tombstone
        for key, state in list(files.items()):
            idle = state.last_activity is None or state.last_activity < window_start
            if key not in present and not state.pending:
                del files[key]
            elif idle and not state.pending and not state.minutes and state.turn is None and \
                    state.offset == state.size and key in present:
                tombs[key] = [state.offset, state.size, state.thread]
                del files[key]
        for key in [k for k in tombs if k not in present]:
            del tombs[key]
        cursor["tombs"] = tombs

        live = status(self.homes, self.state, self.now, self.proc_root, prune=self.save)
        problems = []
        if compressed:
            problems.append(f"{compressed} compressed rollout(s) skipped (.jsonl.zst needs zstd)")
        if unreadable:
            problems.append(f"{unreadable} unreadable rollout line(s) skipped")
        if live.problem:
            problems.append(live.problem)
        ok = bool(homes_found)
        if not ok:
            problems.insert(0, "no Codex sessions folder (" + ", ".join(str(h / "sessions") for h in self.homes) + ")")
        result.status = {"schema": "vt-adapter/1", "name": NAME, "ok": ok,
                         "problem": ("; ".join(problems)[:200] or None), "sees_all": live.sees_all,
                         "open": live.open[:500], "unsure": live.unsure[:500], "session_env": SESSION_ENV}
        result.stats = {"files": len(files), "tombs": len(tombs), "compressed": compressed, "why": live.why,
                        "processes": live.processes, "unaccounted": live.unaccounted, "watermark": watermark}
        if self.save:
            self._save(cursor, files)
        return result

    def _titles(self, cursor: dict, files: dict[str, Rollout], resting: set[str]) -> None:
        """Titles from ``session_index.jsonl`` (``{id, thread_name, updated_at}``), one ``session.update`` each time a
        known thread's name changes, at the time the index gives. Read whole each poll: it is small and appended."""

        by_thread = {state.thread: state for state in files.values() if state.thread}
        titles: dict[str, list] = cursor.setdefault("titles", {})
        for home in self.homes:
            try:
                lines = (home / "session_index.jsonl").read_bytes().split(b"\n")[:-1]
            except OSError:
                continue
            for raw in lines:
                try:
                    row = json.loads(raw)
                except ValueError:
                    continue
                if not isinstance(row, dict):
                    continue
                thread, name, updated = row.get("id"), row.get("thread_name"), row.get("updated_at")
                state = by_thread.get(thread)
                when = parse_ts(updated)
                if state is None or not isinstance(name, str) or not name.strip() or when is None:
                    continue
                last = titles.get(thread)
                if last is not None and (parse_ts(last[0]) or when) >= when:
                    continue
                if last is None or last[1] != name.strip():
                    state.title(self.ctx, updated, name.strip())
                titles[thread] = [updated, name.strip()]
        for thread in [t for t in titles if t not in by_thread and t not in resting]:
            del titles[thread]


def _first_line(path: str):
    def read(_offset: int) -> bytes | None:
        try:
            with open(path, "rb") as handle:
                return handle.readline()
        except OSError:
            return None
    return read


def poll(homes: list[Path], state: Path, host: str, now: datetime, **kwargs: Any) -> Result:
    return Poller(homes, state, host, now, **kwargs).run()
