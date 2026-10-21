"""``vt-adapter-claude-code poll``: what changed since the last poll, as vt-event/1 lines, then one vt-adapter/1
status line (PEP 0011 §2.3, §2.7).

The poll keeps a cursor in ``<VT_HOME or ~/.vibetracks>/cursors/claude-code/``: every transcript's byte
offset and fold state, and which (pid, start time) last held which session (for ``prev`` after a ``/clear``). It
prints first and saves after, so a crash re-sends rather than loses; ids are stable, and readers dedupe.

**The status line** says what is running now, never as an event (PEP 0011 §2.3, ``vt-live/1``):

- ``open``: sessions whose process is proved alive (its pid holds the start time its session file recorded);
- ``unsure``: believed running, no proof: a pid alive but unprovable, or a subagent of a running parent that wrote in
  the last 15 minutes (a subagent has no process of its own);
- ``sees_all``: every Claude home here has a ``sessions/`` folder, so a sid in neither list has ended. Without it the
  poll never ends a session or a turn by absence.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, TextIO

from . import reader
from .fold import AGENT, GAP_S, STATUS, Context, Draft, Fold, eid, fmt
from .repo import repo_of

NAME = AGENT
#: The env var that holds the current session id inside a Claude Code session (measured: Claude Code sets it for
#: every Bash tool call and hook).
SESSION_ENV = "CLAUDE_CODE_SESSION_ID"
CURSOR_VERSION = 1
_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,100}$")


def state_dir(explicit: str | os.PathLike[str] | None = None) -> Path:
    """``--state-dir`` > ``$VT_HOME`` > ``~/.vibetracks`` (on Windows ``%USERPROFILE%\\.vibetracks``, never AppData)."""

    if explicit:
        return Path(explicit)
    if os.environ.get("VT_HOME"):
        return Path(os.environ["VT_HOME"])
    return Path.home() / ".vibetracks"


def cursor_dir(base: Path) -> Path:
    return base / "cursors" / NAME


def host_id(explicit: str | None = None, host_file: str | os.PathLike[str] | None = None) -> str | None:
    """This machine's id: ``--host`` > ``$VT_HOST`` > ``~/.folder-sync/host.json`` (folder-sync-host/1, PEP 0011 §3).
    The adapter only reads it; ``vt init`` writes it when it is absent."""

    value = explicit or os.environ.get("VT_HOST")
    if value:
        return value
    path = Path(host_file) if host_file else Path.home() / ".folder-sync" / "host.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    value = data.get("id") if isinstance(data, dict) else None
    return value if isinstance(value, str) and value else None


# ------------------------------------------------------------------------------------------------ the cursor


def _write_atomic(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _shard(path: str) -> str:
    return hashlib.sha1(path.encode("utf-8", "surrogateescape")).hexdigest()[:2]


@dataclass
class Cursor:
    """The poll's memory between runs, in ``cursors/claude-code/``: ``meta.json`` (pids and prevs) and the folds in
    up to 256 shard files by path. WHY shards written only when changed: the whole cursor is about 2 MB for 1,750
    transcripts (measured 2026-10-20); rewriting it every 10 s would be 17 GB a day, while a poll changes the few
    shards that hold the active sessions."""

    folds: dict[str, Fold] = field(default_factory=dict)
    pids: dict[str, str] = field(default_factory=dict)     # "<home>|<pid>|<procStart>" -> the session it last held
    prevs: dict[str, str] = field(default_factory=dict)    # native -> the sid it continues (after a /clear)
    written: dict[str, str] = field(default_factory=dict, repr=False)   # file name -> the text last read or written

    @classmethod
    def load(cls, base: Path) -> "Cursor":
        folder = cursor_dir(base) / f"v{CURSOR_VERSION}"
        cursor = cls()
        try:
            text = (folder / "meta.json").read_text(encoding="utf-8")
            meta = json.loads(text)
        except (OSError, ValueError):
            return cursor
        if not isinstance(meta, dict):
            return cursor
        cursor.pids, cursor.prevs = dict(meta.get("pids") or {}), dict(meta.get("prevs") or {})
        cursor.written["meta.json"] = text
        for shard in sorted(folder.glob("folds-*.json")):
            try:
                text = shard.read_text(encoding="utf-8")
                rows = json.loads(text)
            except (OSError, ValueError):
                continue
            cursor.written[shard.name] = text
            for raw in rows if isinstance(rows, list) else []:
                try:
                    fold = Fold.from_json(raw)
                except (TypeError, ValueError):
                    continue
                cursor.folds[fold.path] = fold
        return cursor

    def save(self, base: Path) -> int:
        """Write the shards whose text changed; returns how many files were written."""

        folder = cursor_dir(base) / f"v{CURSOR_VERSION}"
        folder.mkdir(parents=True, exist_ok=True)
        wanted: dict[str, list] = {}
        for path in sorted(self.folds):
            wanted.setdefault(f"folds-{_shard(path)}.json", []).append(self.folds[path].to_json())
        texts = {name: json.dumps(rows, separators=(",", ":")) for name, rows in wanted.items()}
        texts["meta.json"] = json.dumps({"version": CURSOR_VERSION, "pids": self.pids, "prevs": self.prevs},
                                        separators=(",", ":"), sort_keys=True)
        written = 0
        for name, text in texts.items():
            if self.written.get(name) != text:
                _write_atomic(folder / name, text)
                self.written[name] = text
                written += 1
        for name in [n for n in self.written if n not in texts]:
            try:
                (folder / name).unlink()
            except OSError:
                pass
            del self.written[name]
        return written


# ------------------------------------------------------------------------------------------------ links and kinds


def resume_command(home: str, native: str) -> str:
    """Today's compose.py form, moved here (PEP 0011 §9): the account's own config dir, so a session of a second
    account resumes from a fresh terminal."""

    return f"CLAUDE_CONFIG_DIR={shlex.quote(str(home))} claude --resume {shlex.quote(native)}"


def open_links(session: reader.SessionFile | None, home: str, native: str) -> list[dict]:
    """``open[]``: Claude Desktop's own deep link and Remote Control while the session runs, then the resume command.
    WHY desktop first (compose.py, Oct 9): ``claude://code/continue?session=<hostSessionId>`` is the Desktop's handoff
    route; the system handler gives claude:// links to the primary Desktop profile."""

    out: list[dict] = []
    if session is not None and session.host_session:
        out.append({"label": "Open in Claude", "href": f"claude://code/continue?session={session.host_session}"})
    if session is not None and session.bridge:
        out.append({"label": "Remote control", "href": f"https://claude.ai/code/{session.bridge}"})
    out.append({"label": "Resume", "command": resume_command(home, native)})
    return out


def kind_of(fold: Fold, session: reader.SessionFile | None) -> str:
    if fold.kind == "sub":
        return "subagent"
    if session is not None and session.kind == "bg":
        return "background"
    entrypoint = (session.entrypoint if session is not None else None) or fold.entrypoint or ""
    return "headless" if entrypoint.startswith("sdk") else "interactive"


def ask_kind(waiting_for: str | None) -> str:
    text = (waiting_for or "").lower()
    if "permission" in text:
        return "permission"
    if "plan" in text:
        return "plan"
    if any(word in text for word in ("auth", "login", "log in", "sign in")):
        return "auth"
    return "input"


# ------------------------------------------------------------------------------------------------ the poll


@dataclass
class Result:
    lines: list[dict]
    status: dict
    stats: dict


class Poll:
    def __init__(self, homes: Iterable[Path], *, now: float, host: str, cursor: Cursor | None = None,
                 proc_root: str | os.PathLike[str] = "/proc", pid_domain: str | None = None, ask_text: bool = False,
                 platform: str | None = None, prev_dir: Path | None = None) -> None:
        self.homes = [Path(h) for h in homes]
        self.now = now
        self.host = host
        self.cursor = cursor or Cursor()
        self.proc_root = proc_root
        self.domain = pid_domain
        self.ask_text = ask_text
        self.platform = platform
        self.prev_dir = prev_dir
        self.window_start = now - reader.WINDOW_S
        self._repos: dict[str, dict | None] = {}
        self.files: dict[str, list[reader.SessionFile]] = {}
        #: sessions with a file in another machine's or pid namespace's domain: never ended or closed by absence here
        self.foreign: set[str] = set()
        self.ctx = Context(now=now, ask_text=ask_text, start=self._start, repo=self._repo)

    # -------------------------------------------------------------------------------------------- helpers

    def _repo(self, cwd: str | None) -> dict | None:
        if not cwd:
            return None
        if cwd not in self._repos:
            self._repos[cwd] = repo_of(cwd)
        return self._repos[cwd]

    def _alive(self, native: str) -> reader.SessionFile | None:
        """The running process's session file for a session: proved first, then the newest start."""

        alive = [f for f in self.files.get(native, []) if f.verdict in ("open", "unsure")]
        alive.sort(key=lambda f: (f.verdict != "open", -(f.started_at or 0)))
        return alive[0] if alive else None

    def _state(self, native: str) -> str:
        files = self.files.get(native, [])
        if any(f.verdict == "open" for f in files):
            return "open"
        if any(f.verdict == "unsure" for f in files):
            return "unsure"
        if files:
            return "gone"
        return "foreign" if native in self.foreign else "none"

    def _any_file(self, native: str) -> reader.SessionFile | None:
        files = sorted(self.files.get(native, []), key=lambda f: -(f.started_at or 0))
        return self._alive(native) or (files[0] if files else None)

    def _start_fields(self, fold: Fold, session: reader.SessionFile | None, *, live: bool) -> dict[str, Any]:
        fields: dict[str, Any] = {"agent": AGENT, "account": fold.account, "kind": kind_of(fold, session),
                                  "parent": fold.parent}
        prev = self.cursor.prevs.get(fold.native) if fold.kind == "top" else None
        if prev:
            fields["prev"] = prev
            fold.prev, fold.prev_sent = prev, True
        cwd = fold.cwd or (session.cwd if session is not None else None)
        if cwd:
            fields["cwd"] = cwd
            repo = self._repo(cwd)
            if repo is not None:
                fields["repo"] = repo
        title = fold.title or (session.name if session is not None and fold.kind == "top" else None)
        fields.update({"branch": fold.branch, "title": title, "model": fold.model})
        entrypoint = (session.entrypoint if session is not None else None) or fold.entrypoint
        if entrypoint:
            fields["entrypoint"] = entrypoint
        if fold.kind == "top":
            fields["open"] = open_links(session if live else None, fold.home, fold.native)
            fold.open_sent = fields["open"]
        return fields

    def _start(self, fold: Fold) -> None:
        """The first incarnation's session.start, at the session's first agent entry."""

        session = self._first_file(fold) if fold.kind == "top" else None
        live = session is not None and session.verdict in ("open", "unsure")
        fold.begin(self._start_fields(fold, session, live=live))
        if fold.kind == "top" and session is not None and session.name and not fold.title:
            fold.emitted["title"] = session.name

    def _first_file(self, fold: Fold) -> reader.SessionFile | None:
        """The session file of the process that wrote the transcript's first line (started at or before it), or None.
        WHY never a later process's file: a backfill after a resume must mint the same first start as a poll that
        ran before it (the resume gets its own start, with its own file's links)."""

        files = self.files.get(fold.native, [])
        first = [f for f in files if fold.is_first_process(f.started_at) is not False]
        first.sort(key=lambda f: (f.verdict not in ("open", "unsure"), -(f.started_at or 0)))
        return first[0] if first else None

    def _inc_files(self, fold: Fold, key: str, inc: dict) -> list[reader.SessionFile]:
        files = self.files.get(fold.native, [])
        if inc.get("first"):
            return [f for f in files if fold.is_first_process(f.started_at)]
        return [f for f in files if f.started_at is not None and fmt(f.started_at) == key]

    # -------------------------------------------------------------------------------------------- the run

    def run(self) -> Result:
        sessions, unreadable = reader.read_session_files(self.homes)
        foreign = 0
        for session in sessions:
            session.verdict = reader.verify(session, self.proc_root, self.domain, self.platform)
            if session.verdict == "foreign":
                foreign += 1
                self.foreign.add(session.native)
                continue
            self.files.setdefault(session.native, []).append(session)
        self._track_pids()
        listing, failed = reader.walk_transcripts(self.homes)
        alive_natives = {native for native in self.files if self._state(native) in ("open", "unsure")}
        folds: dict[str, Fold] = {}
        unreadable_transcripts = failed
        for item in listing:
            if item.stat.st_mtime < self.window_start and not (item.kind == "top" and item.native in alive_natives):
                continue
            fold = self.cursor.folds.get(item.path)
            if fold is None or (fold.home, fold.kind, fold.native, fold.agent_id) != (item.home, item.kind, item.native, item.agent_id):
                fold = Fold(path=item.path, home=item.home, account=item.account, kind=item.kind,
                            native=item.native, agent_id=item.agent_id)
            if fold.kind == "top":
                for session in self.files.get(fold.native, []):
                    if session.started_at is not None:
                        fold.register(session.started_at)
            if not self._read(fold, item.stat):
                unreadable_transcripts += 1
            fold.settle_incarnations()
            folds[item.path] = fold
        sees_all = bool(self.homes) and all((home / "sessions").is_dir() for home in self.homes)
        drafts: list[tuple[Fold, Draft]] = []
        for fold in folds.values():
            self._after(fold, sees_all)
            drafts.extend((fold, d) for d in fold.take())
        self.cursor.folds = folds
        known = {fold.native for fold in folds.values()} | set(self.files)
        self.cursor.prevs = {native: prev for native, prev in self.cursor.prevs.items() if native in known}
        lines = [self._stamp(fold, d) for fold, d in drafts]
        lines = [line for line in lines if line is not None]
        lines.sort(key=lambda l: (l["ts"], l["type"] != "session.start", l["type"] == "session.end", l["id"]))
        status = self._status(folds, sees_all, unreadable, unreadable_transcripts)
        stats = {"session_files": len(sessions), "foreign": foreign, "unreadable_session_files": unreadable,
                 "transcripts": len(folds), "unreadable_transcripts": unreadable_transcripts,
                 "bad_lines": self.ctx.bad_lines, "events": len(lines)}
        return Result(lines=lines, status=status, stats=stats)

    def _track_pids(self) -> None:
        """``prev``: the same process (pid and start time) now holding another session means a ``/clear``."""

        present: dict[str, str] = {}
        for native, files in self.files.items():
            for session in files:
                if session.verdict != "open" or not session.proc_start:
                    continue
                key = f"{session.home}|{session.pid}|{session.proc_start}"
                present[key] = native
                old = self.cursor.pids.get(key)
                if old and old != native and native not in self.cursor.prevs:
                    self.cursor.prevs[native] = f"{AGENT}:{old}"
        if self.prev_dir is not None and self.prev_dir.is_dir():
            for path in self.prev_dir.iterdir():
                try:
                    old = path.read_text(encoding="utf-8").strip()
                except OSError:
                    continue
                if old and old != path.name and _SAFE_ID.match(old) and _SAFE_ID.match(path.name):
                    self.cursor.prevs.setdefault(path.name, f"{AGENT}:{old}")
        self.cursor.pids = present

    def _read(self, fold: Fold, info: os.stat_result) -> bool:
        """Fold what was appended since the cursor (from 0 when the file was replaced or truncated)."""

        if (info.st_dev, info.st_ino) != (fold.dev, fold.ino) or info.st_size < fold.offset:
            fold.reset()
            fold.dev, fold.ino = info.st_dev, info.st_ino
            if fold.kind == "top":
                for session in self.files.get(fold.native, []):
                    if session.started_at is not None:
                        fold.register(session.started_at)
        fold.size = info.st_size
        if info.st_size == fold.offset:
            return True
        try:
            with open(fold.path, "rb") as handle:
                handle.seek(fold.offset)
                buffer = b""
                while True:
                    chunk = handle.read(8 << 20)
                    if not chunk:
                        break
                    buffer += chunk
                    cut = buffer.rfind(b"\n")
                    if cut < 0:
                        continue
                    complete, buffer = buffer[:cut], buffer[cut + 1:]
                    fold.feed(complete, self.ctx)
                    fold.offset += len(complete) + 1
        except OSError:
            return False
        return True

    def _after(self, fold: Fold, sees_all: bool) -> None:
        """What the clock and the session files close or open, once the new lines are folded."""

        if fold.kind == "sub":
            if sees_all and self._state(fold.native) in ("gone", "none"):
                fold.close_turn_by_state("done")
            fold.close_minutes(self.ctx)
            return
        state = self._state(fold.native)
        alive = self._alive(fold.native)
        if fold.started:
            self._incarnations(fold)
            if fold.prev is None and self.cursor.prevs.get(fold.native):
                fold.prev = self.cursor.prevs[fold.native]
            if fold.prev and not fold.prev_sent:
                fold.emit("session.update", "prev:" + fold.prev, fold.first_ts or 0.0, prev=fold.prev)
                fold.prev_sent = True
            if alive is not None:
                want = open_links(alive, fold.home, fold.native)
                if want != fold.open_sent and fold.last_ts is not None:
                    fold.emit("session.update", "open:" + json.dumps(want, sort_keys=True), fold.last_ts, open=want)
                    fold.open_sent = want
        self._status_ask(fold, alive)
        if alive is not None:
            if alive.status == "idle":
                fold.close_turn_by_state("done", alive.status_at)
        elif sees_all and state in ("gone", "none"):
            dead = self._any_file(fold.native)
            outcome = "interrupted" if dead is not None and dead.status in ("busy", "waiting") else "done"
            fold.close_turn_by_state(outcome)
        fold.close_minutes(self.ctx)
        if sees_all and fold.started:
            self._ends(fold, state)

    def _incarnations(self, fold: Fold) -> None:
        """A later process on the same session (a resume) gets its own session.start, keyed on its start time."""

        for key, inc in sorted(fold.incs.items(), key=lambda kv: kv[1]["ts"]):
            if inc.get("first") or inc["started"]:
                continue
            files = self._inc_files(fold, key, inc)
            session = next((f for f in files if f.verdict in ("open", "unsure")), files[0] if files else None)
            live = session is not None and session.verdict in ("open", "unsure")
            fold.emit("session.start", key, inc["ts"], **self._start_fields(fold, session, live=live))
            inc["started"] = True

    def _ends(self, fold: Fold, state: str) -> None:
        started = sorted(((k, v) for k, v in fold.incs.items() if v["started"]), key=lambda kv: kv[1]["ts"])
        for index, (key, inc) in enumerate(started):
            if inc["ended"]:
                continue
            if index + 1 < len(started):
                after = started[index + 1][1]["end_before"]
                when = max(after, inc["ts"]) if after is not None else inc["ts"]
            elif state in ("gone", "none"):
                when = max(fold.last_agent, inc["ts"]) if fold.last_agent is not None else inc["ts"]
            else:
                continue
            files = self._inc_files(fold, key, inc)
            # WHY gone only with a file: Claude Code deletes its file on a clean exit and leaves it when it dies.
            reason = "gone" if files and all(f.verdict == "dead" for f in files) else "unknown"
            fold.emit("session.end", key, when, reason=reason, last_seen=fmt(when))
            inc["ended"] = True

    def _status_ask(self, fold: Fold, alive: reader.SessionFile | None) -> None:
        """Log mode's synthetic ask (PEP 0011 §2.6): open while the session file says ``waiting`` and no question of
        the transcript is open; closed when the waiting reason changes or the session stops waiting."""

        if alive is None:
            fold.status_ask = None   # the core closes a gone session's asks itself
            return
        when = alive.status_at if alive.status_at is not None else fold.last_ts
        if alive.status == "waiting" and not fold.asks and when is not None:
            ask_id = f"status-{alive.pid}-{alive.status_ms if alive.status_ms is not None else int(when * 1000)}"
            if fold.status_ask and fold.status_ask[0] != ask_id:
                fold.emit("ask.close", fold.status_ask[0], when, STATUS, ask=fold.status_ask[0], how="unknown")
                fold.status_ask = None
            if fold.status_ask is None:
                kind, label = ask_kind(alive.waiting_for), (alive.waiting_for or "input")[:40]
                fold.emit("ask.open", ask_id, when, STATUS, ask=ask_id, kind=kind, label=label)
                fold.status_ask = [ask_id, kind, label]
        elif fold.status_ask and when is not None:
            fold.emit("ask.close", fold.status_ask[0], when, STATUS, ask=fold.status_ask[0], how="unknown")
            fold.status_ask = None

    def _stamp(self, fold: Fold, draft: Draft) -> dict | None:
        if draft.ts < self.window_start and draft.type != "session.start":
            return None
        return {"schema": "vt-event/1", "id": eid(fold.sid, draft.type, draft.key), "ts": fmt(draft.ts),
                "host": self.host, "src": draft.src, "sid": fold.sid, "type": draft.type, **draft.fields}

    def _status(self, folds: dict[str, Fold], sees_all: bool, unreadable: int, unreadable_transcripts: int) -> dict:
        open_, unsure = set(), set()
        for native in self.files:
            state = self._state(native)
            if state == "open":
                open_.add(f"{AGENT}:{native}")
            elif state == "unsure":
                unsure.add(f"{AGENT}:{native}")
        for fold in folds.values():
            if fold.kind == "sub" and self._state(fold.native) in ("open", "unsure") and fold.last_agent is not None \
                    and self.now - fold.last_agent <= GAP_S:
                unsure.add(fold.sid)
        problems = []
        if not self.homes:
            problems.append("no Claude Code home (~/.claude or ~/.claude-*) on this host")
        if unreadable:
            problems.append(f"{unreadable} unreadable session file(s)")
        if unreadable_transcripts:
            problems.append(f"{unreadable_transcripts} unreadable transcript(s)")
        if self.ctx.bad_lines:
            problems.append(f"{self.ctx.bad_lines} transcript line(s) not JSON")
        return {"schema": "vt-adapter/1", "name": NAME, "ok": bool(self.homes),
                "problem": "; ".join(problems)[:200] or None, "sees_all": sees_all,
                "open": sorted(open_)[:500], "unsure": sorted(unsure - open_)[:500], "session_env": SESSION_ENV}


def dumps(line: dict) -> str:
    """One JSONL line, the way fixtures/make_spaces.py writes them."""

    return json.dumps(line, ensure_ascii=False)


def poll(homes: Iterable[Path], *, now: float, host: str, base: Path | None, backfill: bool = False,
         proc_root: str | os.PathLike[str] = "/proc", pid_domain: str | None = None, ask_text: bool = False,
         out: TextIO = sys.stdout, platform: str | None = None) -> Result:
    """One poll: print the new events, then the status line; save the cursor unless ``backfill``."""

    cursor = Cursor() if backfill or base is None else Cursor.load(base)
    prev_dir = cursor_dir(base) / "prev" if base is not None else None
    result = Poll(homes, now=now, host=host, cursor=cursor, proc_root=proc_root, pid_domain=pid_domain,
                  ask_text=ask_text, platform=platform, prev_dir=prev_dir).run()
    for line in result.lines:
        out.write(dumps(line) + "\n")
    out.write(json.dumps(result.status, ensure_ascii=False) + "\n")
    out.flush()
    if not backfill and base is not None:
        result.stats["cursor_files_written"] = cursor.save(base)
    return result
