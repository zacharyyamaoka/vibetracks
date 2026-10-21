"""Fold one Codex rollout file into ``vt-event/1`` lines: the session, its turns, and one beat per closed minute.

A :class:`Rollout` is one file's fold state. It reads only the bytes appended since its offset (always at a line
boundary, so a torn last line is read again once it is complete), keeps the events it has built in ``pending`` and
the minutes it is still counting in ``minutes``, and is saved in the poll cursor between polls.

**Which lines count** (everything else, most of the bytes, is skipped without parsing):

- ``session_meta`` (the first one only: a fork repeats its source's): the ``session.start``.
- ``turn_context``: a ``session.update`` when the model or the cwd changes.
- ``event_msg`` ``task_started``: ``turn.start``; ``task_complete``: ``turn.end`` (``done``, or ``error`` with its kind
  and reset time); ``turn_aborted``: ``turn.end`` ``interrupted``. WHY Codex's turn id and nothing else: PEP 0011
  §2.3 takes turn ids from one source per agent.
- ``response_item`` the model wrote (reasoning, a message with role assistant, a tool call, an agent message) and an
  error turn end: activity, counted into the minute it falls in. A tool's *output* is not the agent acting.
- ``inter_agent_communication_metadata`` with ``trigger_turn``: the turn was started by another agent, not a person.

Only the ``type`` keys, ids, times, cwd, git branch and origin, model and originator are read from a line. The text of
messages, reasoning, tool calls, outputs and error messages never leaves this module: an error message is read only
to classify it, and only the kind and the reset time are written.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, tzinfo
from pathlib import Path
from typing import Any

from . import NAME
from .common import SID, account_of, eid, floor_minute, fmt_ts, parse_ts, repo_of

SRC = f"{NAME}/log"
#: response_item types the model writes: the agent acting (a tool's output, a user or developer message is not).
ACTIVITY = frozenset({"reasoning", "function_call", "custom_tool_call", "local_shell_call", "web_search_call",
                      "tool_search_call", "image_generation_call", "agent_message"})
#: The order events of one session take within one second, after the source line's own position.
RANK = {"session.start": 0, "session.update": 1, "turn.start": 2, "beat": 3, "ask.open": 4, "ask.close": 5,
        "turn.end": 6, "session.end": 7, "bind": 8}
#: Sequence numbers that are not a line's byte offset: a beat sorts before any line of the second its minute closes
#: in; a title (from session_index.jsonl) after every line of its second.
SEQ_BEAT = -1
SEQ_TITLE = 1 << 50
CHUNK = 8 << 20

_HEAD_TS = re.compile(rb'"timestamp":"([^"]{10,40})"')
_HEAD_TYPE = re.compile(rb'"type":"([a-z_]+)"')
_PAYLOAD_TYPE = re.compile(rb'"payload":\{"type":"([a-z_]+)"')
_ROLE = re.compile(rb'"role":"([a-z]+)"')
_TRY_DATE = re.compile(r"try again at ([A-Z][a-z]{2})[a-z]*\.? (\d{1,2})(?:st|nd|rd|th)?,? (\d{4}),? (\d{1,2}):(\d{2}) ?([AaPp][Mm])")
_TRY_TIME = re.compile(r"try again at (\d{1,2}):(\d{2}) ?([AaPp][Mm])")
_MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                       "dec"), 1)}


@dataclass
class Context:
    """What every fold needs: the machine id, the local zone Codex wrote its reset times in."""

    host: str
    tz: tzinfo | None = None


# ---------------------------------------------------------------- the session from session_meta


def _parent_thread(meta: dict) -> str | None:
    parent = meta.get("parent_thread_id")
    if isinstance(parent, str) and parent:
        return parent
    source = meta.get("source")
    spawn = source.get("subagent", {}).get("thread_spawn") if isinstance(source, dict) and \
        isinstance(source.get("subagent"), dict) else None
    parent = spawn.get("parent_thread_id") if isinstance(spawn, dict) else None
    return parent if isinstance(parent, str) and parent else None


def kind_of(meta: dict) -> str:
    """interactive (TUI, IDE, Desktop), headless (``codex exec``), subagent (a spawned thread), background (a thread
    Codex made for itself, such as an approval review)."""

    source = meta.get("source")
    if _parent_thread(meta) or meta.get("thread_source") == "subagent" or \
            (isinstance(source, dict) and "subagent" in source):
        return "subagent"
    if source == "exec" or meta.get("originator") == "codex_exec":
        return "headless"
    if meta.get("thread_source") in ("guardian_review", "agent_created_thread"):
        return "background"
    return "interactive"


def sids_of(meta: dict) -> tuple[str, str | None] | None:
    """(this thread's sid, its parent's sid). A top-level thread is ``codex:<id>``. A subagent is
    ``codex:<root>/<id>`` (PEP 0011 §2.3: ``<agent>:<parent>/<agent id>``, the parent being the root session, which
    every thread's meta names as ``session_id``), and its ``parent`` names its immediate parent's sid. WHY from the
    thread's own meta only: the sid must not depend on whether the parent's rollout was read first."""

    thread = meta.get("id")
    if not isinstance(thread, str) or not thread:
        return None
    parent = _parent_thread(meta)
    if parent is None:
        sid, parent_sid = f"{NAME}:{thread}", None
    else:
        root = meta.get("session_id") if isinstance(meta.get("session_id"), str) and meta.get("session_id") != thread \
            else parent
        sid = f"{NAME}:{root}/{thread}"
        parent_sid = f"{NAME}:{root}" if parent == root else f"{NAME}:{root}/{parent}"
    if len(sid) > 200 or not SID.match(sid) or (parent_sid and (len(parent_sid) > 200 or not SID.match(parent_sid))):
        return None
    return sid, parent_sid


def default_by(meta: dict, kind: str) -> str | None:
    """Who starts this session's turns, when it is known from the session alone; None (an interactive session) means
    each turn is read: a person's message, or another agent's (``trigger_turn``)."""

    if kind in ("subagent", "background"):
        return "agent"
    if kind == "headless":
        return "agent" if meta.get("originator") == "Claude Code" else "unknown"
    return None


def open_links(thread: str, kind: str, account: str | None) -> list[dict]:
    """Where a person can open the session: the Codex app's thread link and, for a top-level session, the resume
    command. WHY no ``--sandbox`` or ``exec resume`` form: ``codex exec resume`` drops the sandbox (Zach's audit rule)."""

    links = [{"label": "Open in Codex", "href": f"codex://threads/{thread}"}]
    if kind != "subagent" and account is None:
        links.append({"label": "Resume", "command": f"codex resume {thread}"})
    return links


# ---------------------------------------------------------------- errors


def error_of(error: Any, at: datetime, tz: tzinfo | None) -> dict:
    """``{kind, resets_at}`` from a task_complete's ``error``. Only the kind and the reset time leave: the message is
    read to classify it and is never written (it can quote the request)."""

    info = error.get("codex_error_info") if isinstance(error, dict) else None
    if isinstance(info, dict):
        info = next(iter(info), None)
    text = error.get("message") if isinstance(error, dict) and isinstance(error.get("message"), str) else ""
    low = text.lower()
    if info == "usage_limit_exceeded" or "usage limit" in low:
        kind = "rate_limit"
    elif info == "server_overloaded" or "at capacity" in low or "overloaded" in low:
        kind = "overloaded"
    elif info in ("unauthorized", "auth") or "401 unauthorized" in low or "unauthorized" in low:
        kind = "auth"
    elif info in ("bad_request", "invalid_request") or "invalid_request_error" in low or '"status":400' in low:
        kind = "invalid_request"
    else:
        kind = "other"
    return {"kind": kind, "resets_at": resets_at(text, at, tz) if kind == "rate_limit" else None}


def resets_at(text: str, at: datetime, tz: tzinfo | None) -> str | None:
    """The time a usage-limit message names, in the zone Codex wrote it in (the host's), as UTC: "try again at Oct
    24th, 2026 6:21 PM." or "try again at 9:21 PM." (the next such time at or after the error)."""

    zone = tz or at.astimezone().tzinfo
    local = at.astimezone(zone)
    match = _TRY_DATE.search(text or "")
    if match:
        month = _MONTHS.get(match.group(1).lower()[:3])
        if month is None:
            return None
        hour = int(match.group(4)) % 12 + (12 if match.group(6).lower() == "pm" else 0)
        try:
            when = datetime(int(match.group(3)), month, int(match.group(2)), hour, int(match.group(5)), tzinfo=zone)
        except ValueError:
            return None
        return fmt_ts(when)
    match = _TRY_TIME.search(text or "")
    if match:
        hour = int(match.group(1)) % 12 + (12 if match.group(3).lower() == "pm" else 0)
        when = local.replace(hour=hour, minute=int(match.group(2)), second=0, microsecond=0)
        if when < local:
            when += timedelta(days=1)
        return fmt_ts(when)
    return None


# ---------------------------------------------------------------- one file's fold


@dataclass
class Rollout:
    """One rollout file's fold state, saved in the cursor between polls."""

    key: str                         # "<st_dev>:<st_ino>": follows the file when Codex archives (renames) it
    path: str
    home: str
    since: str                       # turns and beats before this are not emitted (the backfill window)
    offset: int = 0                  # bytes folded, always at a line boundary
    size: int = 0
    thread: str | None = None
    sid: str | None = None
    kind: str | None = None
    by: str | None = None            # default_by(); None = read each turn
    model: str | None = None
    cwd: str | None = None
    turn: list | None = None         # [turn id, ts, seq]: a turn.start waiting to learn who started it
    minutes: dict[str, list] = field(default_factory=dict)   # minute ts -> [t0, t1, n]
    pending: list[list] = field(default_factory=list)       # [seq, event] built, not yet emitted
    last_activity: str | None = None
    bad: int = 0                     # unreadable lines (counted, never fatal)

    def to_json(self) -> dict:
        return asdict(self)

    @classmethod
    def from_json(cls, data: dict) -> "Rollout":
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in known})

    # -------------------------------------------------------------- building events

    def _event(self, ctx: Context, etype: str, key: str, ts: str, seq: int, **fields: Any) -> None:
        event = {"schema": "vt-event/1", "id": eid(self.sid or "", etype, key), "ts": ts, "host": ctx.host,
                 "src": SRC, "sid": self.sid, "type": etype, **fields}
        self.pending.append([seq, event])

    def _activity(self, when: datetime) -> None:
        stamp = fmt_ts(when)
        if stamp < self.since:
            return
        minute = fmt_ts(floor_minute(when))
        slot = self.minutes.get(minute)
        if slot is None:
            self.minutes[minute] = [stamp, stamp, 1]
        else:
            slot[0] = min(slot[0], stamp)
            slot[1] = max(slot[1], stamp)
            slot[2] += 1
        if self.last_activity is None or stamp > self.last_activity:
            self.last_activity = stamp

    def _resolve(self, ctx: Context, by: str) -> None:
        if self.turn is None:
            return
        turn, ts, seq = self.turn
        self.turn = None
        if ts >= self.since:
            self._event(ctx, "turn.start", turn, ts, seq, turn=turn, by=by)

    # -------------------------------------------------------------- lines

    def start_from_meta(self, ctx: Context, meta: dict, line_ts: str, seq: int, emit: bool = True) -> bool:
        ids = sids_of(meta)
        if ids is None:
            return False
        self.thread = meta["id"]
        self.sid, parent = ids
        self.kind = kind_of(meta)
        self.by = default_by(meta, self.kind)
        self.cwd = meta.get("cwd") if isinstance(meta.get("cwd"), str) else None
        if not emit:
            return True
        started = parse_ts(meta.get("timestamp")) or parse_ts(line_ts)
        if started is None:
            return True
        account = account_of(Path(self.home))
        git = meta.get("git") if isinstance(meta.get("git"), dict) else {}
        fields: dict[str, Any] = {"agent": NAME}
        if account:
            fields["account"] = account
        fields["kind"] = self.kind
        fields["parent"] = parent
        if self.cwd:
            fields["cwd"] = self.cwd
        repo = repo_of(self.cwd, git.get("repository_url"))
        if repo:
            fields["repo"] = repo
        fields["branch"] = git.get("branch") if isinstance(git.get("branch"), str) and git.get("branch") else None
        if isinstance(meta.get("originator"), str) and meta["originator"]:
            fields["entrypoint"] = meta["originator"][:60]
        fields["open"] = open_links(self.thread, self.kind, account)
        # WHY the thread's own start time as the incarnation: the logs show no process; a resume appends to the same
        # file. The opt-in SessionStart hook adds a fresh start line, keyed by the process, for each resume.
        incarnation = "log:" + (meta.get("timestamp") if isinstance(meta.get("timestamp"), str) else line_ts)
        self._event(ctx, "session.start", incarnation, fmt_ts(started), seq, **fields)
        return True

    def fold_line(self, ctx: Context, raw: bytes, seq: int) -> None:
        """Fold one complete line (``seq`` is its byte offset in the file: the order of events within a second)."""

        head = raw[:400]
        ts_match = _HEAD_TS.search(head)
        type_match = _HEAD_TYPE.search(head)
        payload_at = head.find(b'"payload"')
        row: dict | None = None
        if ts_match and type_match and (payload_at == -1 or max(ts_match.start(), type_match.start()) < payload_at):
            raw_ts = ts_match.group(1).decode("ascii", "replace")
            line_type = type_match.group(1).decode()
        else:
            row = self._parse(raw)  # another key order (an older or newer writer): read the line properly
            if row is None:
                return
            raw_ts, line_type = row.get("timestamp"), row.get("type")
            if not isinstance(raw_ts, str) or not isinstance(line_type, str):
                self.bad += 1
                return
        when = parse_ts(raw_ts)
        if when is None:
            self.bad += 1
            return
        stamp = fmt_ts(when)

        if line_type == "session_meta":
            if self.sid is None:
                row = row or self._parse(raw)
                payload = row.get("payload") if row and isinstance(row.get("payload"), dict) else None
                if payload is not None:
                    self.start_from_meta(ctx, payload, raw_ts, seq)
            return
        if self.sid is None:
            return  # nothing before a thread's own meta belongs to it
        if line_type == "response_item":
            ptype = _PAYLOAD_TYPE.search(head)
            item = ptype.group(1).decode() if ptype else ((row or self._parse(raw) or {}).get("payload") or {}).get("type")
            if item == "message":
                role = _ROLE.search(head) or _ROLE.search(raw)
                role = role.group(1).decode() if role else None
                if role == "user":
                    self._resolve(ctx, "human")
                elif role == "assistant":
                    self._resolve(ctx, "human")
                    self._activity(when)
            elif item in ACTIVITY:
                self._resolve(ctx, "human")
                self._activity(when)
            return
        if line_type == "event_msg":
            ptype = _PAYLOAD_TYPE.search(head)
            item = ptype.group(1).decode() if ptype else None
            if row is None and item not in ("task_started", "task_complete", "turn_aborted"):
                return
            row = row or self._parse(raw)
            payload = row.get("payload") if row and isinstance(row.get("payload"), dict) else {}
            item = payload.get("type")
            turn = payload.get("turn_id") if isinstance(payload.get("turn_id"), str) else None
            if item == "task_started" and turn:
                self._resolve(ctx, "human")
                self.turn = [turn, stamp, seq]
                if self.by is not None:
                    self._resolve(ctx, self.by)
            elif item in ("task_complete", "turn_aborted") and turn:
                self._resolve(ctx, "human")
                if stamp < self.since:
                    return
                if item == "turn_aborted":
                    self._event(ctx, "turn.end", turn, stamp, seq, turn=turn, outcome="interrupted")
                elif payload.get("error"):
                    self._activity(when)  # an API error is the agent's last entry, as in Claude's transcripts
                    self._event(ctx, "turn.end", turn, stamp, seq, turn=turn, outcome="error",
                                error=error_of(payload["error"], when, ctx.tz))
                else:
                    self._event(ctx, "turn.end", turn, stamp, seq, turn=turn, outcome="done")
            return
        if line_type == "turn_context":
            row = row or self._parse(raw)
            payload = row.get("payload") if row and isinstance(row.get("payload"), dict) else {}
            model = payload.get("model") if isinstance(payload.get("model"), str) and payload.get("model") else None
            cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) and payload.get("cwd") else None
            if model and model != self.model:
                self.model = model
                # WHY the line's offset in the key: a model can flip and flip back within one millisecond
                self._event(ctx, "session.update", f"model@{raw_ts}@{seq}", stamp, seq, model=model)
            if cwd and cwd != self.cwd:
                self.cwd = cwd
                self._event(ctx, "session.update", f"cwd@{raw_ts}@{seq}", stamp, seq, cwd=cwd)
            return
        if line_type == "inter_agent_communication_metadata" and self.turn is not None:
            row = row or self._parse(raw)
            payload = row.get("payload") if row and isinstance(row.get("payload"), dict) else {}
            if payload.get("trigger_turn") is True:
                self._resolve(ctx, "agent")

    def _parse(self, raw: bytes) -> dict | None:
        try:
            row = json.loads(raw)
        except ValueError:
            self.bad += 1
            return None
        if not isinstance(row, dict):
            self.bad += 1
            return None
        return row

    def fold_file(self, ctx: Context, path: str) -> int:
        """Fold what was appended to ``path`` since ``offset``, in chunks, up to the last complete line (a torn last
        line is read again once it is complete). Returns the bytes consumed. WHY chunks: one real rollout is 379 MB,
        and reading it whole took the process to 1.15 GB."""

        consumed = 0
        try:
            with open(path, "rb") as handle:
                handle.seek(self.offset)
                buffer = b""
                while True:
                    chunk = handle.read(CHUNK)
                    if not chunk:
                        break
                    buffer += chunk
                    cut = buffer.rfind(b"\n")
                    if cut < 0:
                        continue
                    position = 0
                    for raw in buffer[:cut].split(b"\n"):
                        if raw.strip():
                            self.fold_line(ctx, raw, self.offset + position)
                        position += len(raw) + 1
                    self.offset += cut + 1
                    consumed += cut + 1
                    buffer = buffer[cut + 1:]
        except OSError:
            return consumed
        return consumed

    def identify(self, ctx: Context, path: str) -> None:
        """Only the sid, kind and cwd, from the first line: a file woken from a tombstone, whose start was emitted."""

        try:
            with open(path, "rb") as handle:
                raw = handle.readline()
        except OSError:
            return
        row = self._parse(raw) if raw.endswith(b"\n") else None
        payload = row.get("payload") if row and row.get("type") == "session_meta" else None
        if isinstance(payload, dict):
            self.start_from_meta(ctx, payload, str(row.get("timestamp")), 0, emit=False)

    def close_minutes(self, ctx: Context, watermark: str) -> None:
        """Turn every counted minute that closed at or before the watermark into a beat (PEP 0011 §2.3: a beat only
        for a closed minute, so three poll cadences give the same lines)."""

        for minute in sorted(self.minutes):
            close = fmt_ts(parse_ts(minute) + timedelta(minutes=1))
            if close > watermark:
                break
            t0, t1, n = self.minutes.pop(minute)
            self._event(ctx, "beat", minute, close, SEQ_BEAT, t0=t0, t1=t1, n=n)

    def take(self, watermark: str) -> list[list]:
        """The pending events at or before the watermark, removed from pending."""

        ready = [item for item in self.pending if item[1]["ts"] <= watermark]
        if ready:
            self.pending = [item for item in self.pending if item[1]["ts"] > watermark]
        return ready

    def title(self, ctx: Context, updated_raw: str, title: str) -> None:
        when = parse_ts(updated_raw)
        if when is None or self.sid is None:
            return
        self._event(ctx, "session.update", f"title@{updated_raw}={title}", fmt_ts(when), SEQ_TITLE,
                    title=title[:200])


def sort_key(item: list) -> tuple:
    seq, event = item
    return (event["ts"], event["sid"], seq, RANK.get(event["type"], 9), event["id"])
