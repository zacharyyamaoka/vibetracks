"""``vt-adapter-codex poll``: the new ``vt-event/1`` lines since the last poll, then one ``vt-adapter/1`` status line.

**The cursor** (``<state>/cursor.json``) holds each rollout's fold state (``rollout.Rollout``), keyed by the file's
device and inode so an archived (renamed) file is followed, not re-read; a tombstone ``[offset, size]`` for a file
idle past the window; and the titles already emitted. It is written atomically after the lines are printed. WHY
after: a poll killed between the two prints the same lines again next time, with the same ids, and readers dedupe
on ``(host, id)``; written before, they would be lost.

**The watermark.** Each poll emits transcript events at or before ``now - SETTLE_S``, in one order:
time, then sid, then the source line's position. Later ones wait in the cursor. WHY: a beat exists only once its
minute has closed, and an event a line describes is final once the line is written (Codex stamps a line when it
writes it), so every poll emits the next slice of one sorted sequence and three poll cadences give byte-identical
transcript events (PEP 0011 §2.3). The ``SETTLE_S`` margin covers a line stamped just before a poll but written just after.
A live CLI poll also reports native archive transitions at their observation time. A historical ``--since`` does not
sample current archives.

**The window.** A first poll (an empty cursor, or ``--since``) emits the last 7 days; a file first seen later starts
at ``now - 7 d``. Rollout modification times are used only to skip files that can't hold anything new (never as an
event's time, PEP 0011 §1 "Time"): the projects tree holds months of rollouts, and a resumed old session's file is in
an old date folder, so the folder names can't be used for that.
"""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Any, Callable
from uuid import UUID

from . import NAME, SESSION_ENV
from .common import eid, fmt_ts, parse_ts, repo_of, write_atomic
from .live import status
from .rollout import Context, Rollout, kind_of, open_links, sort_key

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


def _archive_index(home: Path, since: datetime) -> tuple[dict[str, dict], set[str]]:
    """Read native metadata for recent archives, including rollouts the transcript reader cannot decompress."""
    databases = [(int(path.stem[6:]), path) for path in home.glob("state_*.sqlite") if path.stem[6:].isdigit()]
    if not databases:
        return {}, set()
    database = max(databases)[1]
    observed = {}
    try:
        with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.1)) as db:
            rows = db.execute("SELECT id, source, cwd, title, git_branch, git_origin_url FROM threads "
                              "WHERE archived = 1 AND archived_at >= ?", (int(since.timestamp()),))
            for thread, source, cwd, title, branch, origin in rows:
                try:
                    thread = str(UUID(thread))
                    sid = f"{NAME}:{thread}"
                    source = json.loads(source) if isinstance(source, str) and source.startswith("{") else source
                except (ValueError, TypeError, AttributeError):
                    continue
                kind = kind_of({"source": source})
                if kind == "subagent":
                    continue
                fields: dict[str, Any] = {"agent": NAME, "kind": kind,
                                          "open": [link for link in open_links(thread, kind, None) if "href" in link]}
                if isinstance(cwd, str):
                    fields["cwd"] = cwd
                if isinstance(title, str):
                    fields["title"] = title[:200]
                if isinstance(branch, str):
                    fields["branch"] = branch
                repo = repo_of(cwd, origin)
                if repo:
                    fields["repo"] = repo
                observed[sid] = fields
            active = {f"{NAME}:{thread}" for (thread,) in db.execute("SELECT id FROM threads WHERE archived = 0")}
    except (OSError, sqlite3.Error):
        return {}, set()
    return observed, active


class Poller:
    def __init__(self, homes: list[Path], state: Path, host: str, now: datetime, tz: tzinfo | None = None,
                 since: datetime | None = None, proc_root: str = "/proc", settle_s: float = SETTLE_S,
                 save: bool = True, observe_archives: bool = False):
        self.homes = [Path(h) for h in homes]
        self.state = Path(state)
        self.ctx = Context(host=host, tz=tz)
        self.now = now
        self.since = since
        self.proc_root = proc_root
        self.settle_s = settle_s
        self.save = save
        # Native location is today's observation, separate from a repeatable historical transcript fold.
        self.observe_archives = observe_archives and since is None

    # -------------------------------------------------------------- cursor

    def _load(self) -> dict:
        try:
            data = json.loads((self.state / "cursor.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = None
        if not isinstance(data, dict) or data.get("version") != CURSOR_VERSION or self.since is not None:
            start = self.since or (self.now - WINDOW)
            cursor = {"version": CURSOR_VERSION, "since": fmt_ts(start), "fresh": True, "files": {}, "tombs": {},
                      "titles": {}}
            # A replay rebuilds transcript folds without discarding today's last native archive observation.
            if isinstance(data, dict) and "archived" in data:
                cursor["archived"] = data["archived"]
            return cursor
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

    def run(self, publish: Callable[[Result], None] | None = None) -> Result:
        result = Result()
        cursor = self._load()
        files = {key: Rollout.from_json(data) for key, data in (cursor.get("files") or {}).items()}
        tombs: dict[str, list] = cursor.get("tombs") or {}
        window_start = fmt_ts(self.now - WINDOW)
        since_new = cursor["since"] if cursor["fresh"] else window_start
        # a backfill (--since) reaches as far back as it asks; a steady poll looks at files touched in the window
        scope = min(parse_ts(since_new) or self.now - WINDOW, self.now - WINDOW)
        watermark = fmt_ts(self.now - timedelta(seconds=self.settle_s))
        compressed = 0
        unreadable = 0
        present: set[str] = set()
        locations = {}
        homes_found = [home for home in self.homes if (home / "sessions").is_dir()]
        for home in homes_found:
            listing, zst = rollout_files(home)
            compressed += zst
            for path, info in listing:
                key = f"{info.st_dev}:{info.st_ino}"
                present.add(key)
                if self.observe_archives:
                    locations[key] = (home, path)
                state = files.get(key)
                if state is None:
                    tomb = tombs.get(key)
                    if tomb is not None and tomb[1] == info.st_size:
                        continue                       # idle past the window and unchanged
                    if tomb is None and datetime.fromtimestamp(info.st_mtime).astimezone() < scope:
                        continue                       # untouched since the scope began: nothing to emit
                    state = Rollout(key=key, path=path, home=str(home), since=since_new)
                    if tomb is not None:
                        # woken: its start was emitted before; read its meta for the sid, then go on from the offset
                        state.identify(self.ctx, path)
                        state.offset, state.size = tomb[0], tomb[0]
                        state.since = window_start
                        tombs.pop(key, None)
                    files[key] = state
                state.path = path
                if info.st_size < state.offset:
                    files[key] = state = Rollout(key=key, path=path, home=str(home), since=since_new)  # rewritten
                if info.st_size != state.size:
                    state.fold_file(self.ctx, path)
                    state.size = info.st_size
                unreadable += state.bad
        self._titles(cursor, files, {tomb[2] for tomb in tombs.values() if len(tomb) > 2})
        ready: list[list] = []
        for state in files.values():
            state.close_minutes(self.ctx, watermark)
            ready.extend(state.take(watermark))
        ready.sort(key=sort_key)
        result.events = [event for _seq, event in ready]
        archived_sids = set()
        if self.observe_archives:
            archive_events, archived_sids = self._archives(cursor, files, tombs, locations)
            result.events.extend(archive_events)
        # memory stays bounded: a file with nothing in flight and idle past the window becomes a tombstone
        for key, state in list(files.items()):
            idle = state.last_activity is None or state.last_activity < window_start
            if key not in present and not state.pending:
                del files[key]
            elif idle and not state.pending and not state.minutes and state.turn is None and \
                    state.offset == state.size and key in present:
                tombs[key] = [state.offset, state.size, state.thread, state.sid]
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
                         "open": [sid for sid in live.open if sid not in archived_sids][:500],
                         "unsure": [sid for sid in live.unsure if sid not in archived_sids][:500],
                         "session_env": SESSION_ENV}
        result.stats = {"files": len(files), "tombs": len(tombs), "compressed": compressed, "why": live.why,
                        "processes": live.processes, "unaccounted": live.unaccounted, "watermark": watermark}
        if publish:
            publish(result)
        if self.save:
            self._save(cursor, files)
        return result

    def _archives(self, cursor: dict, files: dict[str, Rollout], tombs: dict[str, list],
                  locations: dict[str, tuple[Path, str]]) -> tuple[list[dict], set[str]]:
        """Record confirmed moves for known threads, including files that have aged to cursor tombstones."""
        previous = set(cursor.get("archived") or [])
        observed: dict[str, bool] = {}
        for key, (home, path) in locations.items():
            archived = Path(path).is_relative_to(home / "archived_sessions")
            state = files.get(key)
            tomb = tombs.get(key)
            sid = state.sid if state else tomb[3] if tomb and len(tomb) > 3 else None
            if sid is None and tomb and (archived or (len(tomb) > 2 and f"{NAME}:{tomb[2]}" in previous)):
                # Cursors created before the archive observer held the thread id but not the qualified sid.
                old = Rollout(key=key, path=path, home=str(home), since=cursor["since"])
                old.identify(self.ctx, path)
                sid = old.sid
                if sid:
                    tomb[2:] = [old.thread, sid]
            if sid and "/" not in sid:
                observed[sid] = archived and observed.get(sid, True)
        indexed = {}
        indexed_active: set[str] = set()
        for home in self.homes:
            archived, active = _archive_index(home, self.now - WINDOW)
            indexed.update(archived)
            indexed_active.update(active)
        index_only = indexed.keys() - observed.keys()
        for sid in indexed:
            observed.setdefault(sid, True)
        # An unarchived copy in any configured home wins, including copies with compressed rollouts.
        for sid in indexed_active & (previous | observed.keys()):
            observed[sid] = False
        now = self.now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        updates = [{"schema": "vt-event/1", "id": eid(sid, "archive", now, str(archived)),
                    "ts": now, "host": self.ctx.host, "src": "codex/log", "sid": sid,
                    "type": "session.update", "archived": archived, "archive_observed_at": now,
                    **(indexed[sid] if archived and sid in index_only else {})}
                   for sid, archived in sorted(observed.items()) if archived != (sid in previous)]
        # WHY absence leaves the last verdict intact: a folder can be temporarily unavailable. Only a positive
        # finding in sessions/ clears an archive; suppress even a lingering hook PID until then.
        current = (previous - observed.keys()) | {sid for sid, archived in observed.items() if archived}
        cursor["archived"] = sorted(current)
        return updates, current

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


def poll(homes: list[Path], state: Path, host: str, now: datetime, **kwargs: Any) -> Result:
    return Poller(homes, state, host, now, **kwargs).run()
