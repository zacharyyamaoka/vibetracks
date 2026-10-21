"""Fold one Claude Code transcript into vt-event/1 drafts, incrementally (PEP 0011 §2.3).

A :class:`Fold` holds one file's byte cursor and the little state its events need. It is saved between polls, so a
warm poll parses only appended lines (harness.py's rule, kept). The poller stamps each draft with its id, host and sid.

**Metadata only.** A line's prompt text, assistant text, thinking, tool input and output, question body and the
API-error card are read only to classify the line (a prompt or a tool result, an interrupt, a reset time) and are never
copied into a draft. The one opt-in is ``--ask-text``: an open question's text, at most 120 characters.

**Every event is a function of the transcript, never of when it was polled**, so polling at any cadence gives the same
lines (PEP 0011 §2.3, "Ids and cadence"):

- ``session.start`` waits for the session's first agent entry, so its model is known; its key is the incarnation
  (the first line's time, or a later process's ``startedAt`` for a resumed session).
- ``turn.start`` / ``turn.end`` are keyed on the transcript's ``promptId``, the only turn id (a status-file change never
  makes a turn). A turn ends at its first ``end_turn`` line, an API error, an interrupt, the next prompt, or (when the
  transcript has no marker) the session going idle or away, at its last agent entry.
- ``beat``: one per session per closed UTC minute with agent entries, ``t0``/``t1`` its first and last entry (whole
  seconds, as the home counted them), stamped at the minute's end. A minute closes ``LAG_S`` after it ends.
- ``ask.open`` / ``ask.close``: an ``AskUserQuestion`` tool_use opens one; its tool_result closes it as answered, and
  an agent entry from a later message closes it as unknown (harness.py's rule: the API needs the result first).
- ``session.update``: a changed branch, cwd, model or title, at the line that changed it.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from .errors import error_kind, parse_reset

AGENT = "claude-code"
LOG = "claude-code/log"
STATUS = "claude-code/status"
#: How long after a minute ends before its beat goes out. WHY a minute: an assistant line may be written a little
#: after its own timestamp; a line that lands later than this is folded into no beat (counted, never re-sent).
LAG_S = 60
#: The home's gap rule (derive.GAP_S): only for the subagent "recently active" test in the status line.
GAP_S = 15 * 60
#: A user line this long that holds a tool_result is skipped unparsed (tool output is most of a transcript's bytes),
#: unless it names an open question.
BIG_USER_LINE = 16384
FOLD_VERSION = 1
#: A session file whose process started up to this long after the transcript's first line is still the process that
#: wrote it. WHY slack: a headless or SDK run writes its prompt in the same second it starts, and its session file
#: may land a moment later; a real resume comes minutes after the first line.
FIRST_SLACK_S = 5.0


def fmt(epoch: float) -> str:
    """UTC, whole seconds (floored, as int() did in harness.py), ``Z``: the one form vt writes."""

    return datetime.fromtimestamp(int(epoch // 1), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ts(value: Any) -> float | None:
    if not isinstance(value, str):
        return None
    try:
        when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        return None
    return when.timestamp()


def eid(*parts: str) -> str:
    """A stable id from the agent's own key (PEP 0011 §2.3): re-reading a transcript mints the same ids. Same scheme
    as fixtures/make_spaces.py, so the golden's ids match wherever the keys do."""

    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()[:16]


def _leading_tag(text: str) -> str | None:
    text = text.lstrip()
    if not text.startswith("<"):
        return None
    end = 1
    while end < len(text) and end < 40 and (text[end].isalnum() or text[end] == "-"):
        end += 1
    return text[1:end] or None


@dataclass
class Draft:
    type: str
    key: str
    ts: float
    src: str
    fields: dict


@dataclass
class Fold:
    """One transcript: its byte cursor and the state its events need. Plain data, saved as JSON between polls."""

    path: str
    home: str
    account: str
    kind: str                         # "top" | "sub"
    native: str                       # top: its session id; sub: the parent's
    agent_id: str | None = None
    dev: int = 0
    ino: int = 0
    offset: int = 0                   # bytes folded (always at a line boundary)
    size: int = 0
    first_ts: float | None = None     # first user or assistant line
    last_ts: float | None = None      # newest timestamped line
    last_agent: float | None = None   # newest agent entry
    entrypoint: str | None = None
    cwd: str | None = None
    branch: str | None = None
    model: str | None = None
    custom_title: str | None = None
    agent_title: str | None = None
    emitted: dict = field(default_factory=dict)       # field -> value as last sent in a start or update
    held: list = field(default_factory=list)          # drafts waiting for the session.start
    turn: str | None = None
    turn_ts: float | None = None
    turn_last: float | None = None
    turn_open: bool = False
    buckets: dict = field(default_factory=dict)       # minute (epoch, as text) -> [t0, t1, n]
    asks: dict = field(default_factory=dict)          # tool_use id -> [asked at, message id]
    #: incarnation key -> {"ts", "end_before", "started", "ended", "first"}; the first is the first line's time
    incs: dict = field(default_factory=dict)
    first_key: str | None = None
    prev: str | None = None
    prev_sent: bool = False
    status_ask: list | None = None    # [ask id, kind, label] of the open synthetic ask
    open_sent: list | None = None     # the open[] last sent
    lines: int = 0

    out: list = field(default_factory=list, repr=False)

    # -------------------------------------------------------------------------------------------- persistence

    def to_json(self) -> dict:
        data = asdict(self)
        data.pop("out", None)
        data["held"] = [asdict(d) if isinstance(d, Draft) else d for d in self.held]
        return data

    @classmethod
    def from_json(cls, data: dict) -> "Fold":
        data = dict(data)
        data.pop("out", None)
        fold = cls(**data)
        fold.held = [Draft(**d) if isinstance(d, dict) else d for d in fold.held]
        return fold

    def reset(self) -> None:
        keep = {"path": self.path, "home": self.home, "account": self.account, "kind": self.kind,
                "native": self.native, "agent_id": self.agent_id}
        self.__dict__.update(Fold(**keep).__dict__)

    # -------------------------------------------------------------------------------------------- identity

    @property
    def sid(self) -> str:
        return f"{AGENT}:{self.native}" + (f"/{self.agent_id}" if self.agent_id else "")

    @property
    def parent(self) -> str | None:
        return f"{AGENT}:{self.native}" if self.kind == "sub" else None

    @property
    def started(self) -> bool:
        return bool(self.first_key and self.incs.get(self.first_key, {}).get("started"))

    @property
    def title(self) -> str | None:
        return self.custom_title or self.agent_title

    # -------------------------------------------------------------------------------------------- emitting

    def emit(self, event_type: str, key: str, ts: float, src: str = LOG, /, **fields: Any) -> None:
        draft = Draft(event_type, key, ts, src, fields)
        if self.started or event_type == "session.start":
            self.out.append(draft)
        else:
            self.held.append(draft)

    def take(self) -> list[Draft]:
        out, self.out = self.out, []
        return out

    # -------------------------------------------------------------------------------------------- folding

    def feed(self, data: bytes, ctx: "Context") -> None:
        for raw in data.split(b"\n"):
            if raw:
                self.lines += 1
                self._line(raw, ctx)

    def _line(self, raw: bytes, ctx: "Context") -> None:
        # WHY loose byte checks (no `"type":"assistant"` with its exact spacing): a writer that changes its JSON
        # spacing must never make every line invisible; a false match only costs one parse.
        wanted = (b'"assistant"' in raw or b"isApiErrorMessage" in raw or b'"custom-title"' in raw
                  or b'"agent-name"' in raw or b'"stop_hook_summary"' in raw)
        if not wanted and b'"user"' in raw:
            wanted = (b'"tool_result"' not in raw or len(raw) < BIG_USER_LINE
                      or any(tool_id.encode() in raw for tool_id in self.asks))
        if not wanted:
            return
        try:
            row = json.loads(raw)
        except ValueError:
            ctx.bad_lines += 1
            return
        if not isinstance(row, dict):
            return
        kind = row.get("type")
        if kind == "assistant":
            self._assistant(row, ctx)
        elif kind == "user":
            self._user(row, ctx)
        elif kind == "system" and row.get("subtype") == "stop_hook_summary":
            when = parse_ts(row.get("timestamp"))
            if when is not None:
                self._seen(when)
                self._close_turn("done", self.turn_last if self.turn_last is not None else when)
        elif kind == "custom-title" and isinstance(row.get("customTitle"), str) and row["customTitle"].strip():
            self.custom_title = row["customTitle"].strip()[:200]
            self._sync(ctx, self.last_ts)
        elif kind == "agent-name" and isinstance(row.get("agentName"), str) and row["agentName"].strip():
            self.agent_title = row["agentName"].strip()[:200]
            self._sync(ctx, self.last_ts)

    def _seen(self, when: float) -> None:
        if self.last_ts is None or when > self.last_ts:
            self.last_ts = when

    def _place(self, row: dict, when: float, ctx: "Context") -> None:
        self._seen(when)
        if self.first_ts is None:
            self.first_ts = when
            self.first_key = fmt(when)
            # WHY overwrite: a process registered before this line was read, started in the same second (a headless
            # or SDK run writes its prompt at once), is this first incarnation, not a later one.
            self.incs[self.first_key] = {"ts": when, "end_before": None, "started": False, "ended": False,
                                         "first": True}
        if isinstance(row.get("entrypoint"), str) and row["entrypoint"]:
            self.entrypoint = row["entrypoint"]
        if isinstance(row.get("cwd"), str) and row["cwd"]:
            self.cwd = row["cwd"]
        if isinstance(row.get("gitBranch"), str) and row["gitBranch"]:
            self.branch = row["gitBranch"]

    def _user(self, row: dict, ctx: "Context") -> None:
        when = parse_ts(row.get("timestamp"))
        if when is None:
            return
        self._place(row, when, ctx)
        self._sync(ctx, when)
        message = row.get("message") if isinstance(row.get("message"), dict) else {}
        content = message.get("content")
        if isinstance(content, list) and any(isinstance(i, dict) and i.get("type") == "tool_result" for i in content):
            for item in content:
                if isinstance(item, dict) and item.get("type") == "tool_result" and item.get("tool_use_id") in self.asks:
                    tool_id = item["tool_use_id"]
                    del self.asks[tool_id]
                    self.emit("ask.close", tool_id, when, ask=tool_id, how="answered")
            return
        if isinstance(content, str):
            text = content
        elif isinstance(content, list):
            text = " ".join(i.get("text", "") for i in content
                            if isinstance(i, dict) and i.get("type") == "text" and isinstance(i.get("text"), str))
        else:
            return
        if text.lstrip().startswith("[Request interrupted by user"):
            self._close_turn("interrupted", when)
            return
        prompt = row.get("promptId")
        if not isinstance(prompt, str) or not prompt or prompt == self.turn:
            return
        self._close_turn("done", self.turn_last if self.turn_last is not None else self.turn_ts)
        self.turn, self.turn_ts, self.turn_last, self.turn_open = prompt, when, None, True
        self.emit("turn.start", prompt, when, turn=prompt, by=self._by(row, text))

    def _by(self, row: dict, text: str) -> str:
        if self.kind == "sub":
            return "agent"
        if row.get("isMeta") is True:
            return "unknown"
        tag = _leading_tag(text)
        if tag == "scheduled-task":
            return "schedule"
        if tag == "task-notification":
            return "agent"
        return "human"

    def _assistant(self, row: dict, ctx: "Context") -> None:
        when = parse_ts(row.get("timestamp"))
        if when is None:
            return
        self._place(row, when, ctx)
        message = row.get("message") if isinstance(row.get("message"), dict) else {}
        content = message.get("content") if isinstance(message.get("content"), list) else []
        message_id = message.get("id") if isinstance(message.get("id"), str) else None
        model = message.get("model")
        # WHY skip "<synthetic>": Claude Code writes that for messages it made itself (an API error, an interrupt).
        if isinstance(model, str) and model and not model.startswith("<"):
            self.model = model
        error = row.get("isApiErrorMessage") is True
        entry = error
        opened: list[tuple[str, dict]] = []
        if not error:
            for item in content:
                if not isinstance(item, dict):
                    continue
                kind = item.get("type")
                if kind in ("tool_use", "text", "thinking"):
                    entry = True
                if kind == "tool_use" and item.get("name") == "AskUserQuestion" and isinstance(item.get("id"), str):
                    opened.append((item["id"], item))
        if not entry:
            self._sync(ctx, when)
            return
        for tool_id, (asked, asked_in) in list(self.asks.items()):
            if asked < when and asked_in != message_id:
                del self.asks[tool_id]
                self.emit("ask.close", tool_id, when, ask=tool_id, how="unknown")
        self._entry(when, ctx)
        if not self.started:
            ctx.start(self)
        else:
            self._sync(ctx, when)
        for tool_id, item in opened:
            self.asks[tool_id] = [when, message_id]
            label, text = _question(item)
            fields: dict[str, Any] = {"ask": tool_id, "kind": "question", "label": label}
            if ctx.ask_text and text:
                fields["text"] = text
            self.emit("ask.open", tool_id, when, **fields)
        if error:
            quota = row.get("quotaLimits") if isinstance(row.get("quotaLimits"), dict) else {}
            resets = quota.get("resetsAt") if isinstance(quota.get("resetsAt"), (int, float)) else None
            if resets is None:
                card = " ".join(c.get("text", "") for c in content if isinstance(c, dict) and isinstance(c.get("text"), str))
                resets = parse_reset(card, when)
            self._close_turn("error", when, {"kind": error_kind(row.get("error")),
                                             "resets_at": fmt(resets) if resets is not None else None})
        elif message.get("stop_reason") == "end_turn":
            self._close_turn("done", when)

    def _entry(self, when: float, ctx: "Context") -> None:
        second = int(when // 1)
        minute = second - second % 60
        key = str(minute)
        # WHY no bookkeeping of sent minutes: an entry that lands after its minute's beat went out makes a second beat
        # with the same id, which readers drop (first line wins), the same as dropping the late entry; and a minute
        # that had no beat yet gets its only one.
        if key in self.buckets:
            bucket = self.buckets[key]
            bucket[0], bucket[1], bucket[2] = min(bucket[0], second), max(bucket[1], second), bucket[2] + 1
        else:
            self.buckets[key] = [second, second, 1]
        for inc in self.incs.values():
            if not inc.get("first") and when < inc["ts"]:
                inc["end_before"] = when if inc["end_before"] is None else max(inc["end_before"], when)
        self.last_agent = when if self.last_agent is None else max(self.last_agent, when)
        if self.turn_open:
            self.turn_last = when if self.turn_last is None else max(self.turn_last, when)

    def register(self, started_at: float) -> None:
        """A process that ran this session, from its session file's ``startedAt``. A start after the transcript's first
        line is a later incarnation (a resume); one at or before it is the process that wrote the first line."""

        if self.is_first_process(started_at) is True:
            return
        key = fmt(started_at)
        if key in self.incs:
            return
        before = self.last_agent if self.last_agent is not None and self.last_agent < started_at else None
        self.incs[key] = {"ts": started_at, "end_before": before, "started": False, "ended": False, "first": False}

    def is_first_process(self, started_at: float | None) -> bool | None:
        """Whether a process that started at ``started_at`` wrote this transcript's first line (None: not read yet)."""

        if started_at is None:
            return True
        if self.first_ts is None:
            return None
        return started_at <= self.first_ts + FIRST_SLACK_S

    def settle_incarnations(self) -> None:
        """Drop candidates registered before the first line was read that turned out to be the first process."""

        if self.first_ts is None:
            return
        for key in [k for k, v in self.incs.items() if not v.get("first") and self.is_first_process(v["ts"])]:
            del self.incs[key]

    def begin(self, fields: dict) -> None:
        """Send the session.start (the first incarnation) with ``fields``, then everything held for it."""

        self.first_key = self.first_key or fmt(self.first_ts or 0)
        self.emit("session.start", self.first_key, self.first_ts or 0.0, **fields)
        self.incs.setdefault(self.first_key, {"ts": self.first_ts or 0.0, "end_before": None, "started": False,
                                              "ended": False, "first": True})["started"] = True
        self.emitted = {"cwd": self.cwd, "branch": self.branch, "title": self.title, "model": self.model}
        self.out.extend(self.held)
        self.held = []

    def _close_turn(self, outcome: str, ts: float | None, error: dict | None = None) -> None:
        if not self.turn or not self.turn_open:
            return
        fields: dict[str, Any] = {"turn": self.turn, "outcome": outcome}
        if error is not None:
            fields["error"] = error
        self.emit("turn.end", self.turn, ts if ts is not None else (self.turn_ts or 0.0), **fields)
        self.turn_open = False

    def _sync(self, ctx: "Context", when: float | None) -> None:
        """A session.update for whatever changed since the last start or update, stamped at ``when``."""

        if not self.started or when is None:
            return
        now = {"cwd": self.cwd, "branch": self.branch, "title": self.title, "model": self.model}
        changed = {k: v for k, v in now.items() if v is not None and self.emitted.get(k) != v}
        if not changed:
            return
        fields: dict[str, Any] = dict(changed)
        if "cwd" in changed:
            repo = ctx.repo(self.cwd)
            if repo is not None:
                fields["repo"] = repo
        self.emitted.update(changed)
        self.emit("session.update", json.dumps(changed, sort_keys=True) + "@" + fmt(when), when, **fields)

    # -------------------------------------------------------------------------------------------- the clock

    def close_minutes(self, ctx: "Context") -> None:
        for key in sorted(self.buckets, key=int):
            minute = int(key)
            if ctx.now < minute + 60 + LAG_S:
                continue
            t0, t1, n = self.buckets.pop(key)
            self.emit("beat", fmt(minute), minute + 60, t0=fmt(t0), t1=fmt(t1), n=n)

    def close_turn_by_state(self, outcome: str, status_at: float | None = None) -> None:
        """End an open turn that has no marker, at its last agent entry: the session is idle (and said so after the
        turn's last line) or has gone."""

        if not self.turn_open:
            return
        last = self.turn_last if self.turn_last is not None else self.turn_ts
        if status_at is not None and last is not None and status_at < last:
            return   # an idle status written before the turn's newest line is older news
        self._close_turn(outcome, last)


def _question(item: dict) -> tuple[str, str | None]:
    """(label, question text) of an AskUserQuestion tool_use: the chip header (at most 40 characters) and the first
    question (at most 120, only ever sent with --ask-text)."""

    payload = item.get("input") if isinstance(item.get("input"), dict) else {}
    questions = payload.get("questions") if isinstance(payload.get("questions"), list) else []
    first = questions[0] if questions and isinstance(questions[0], dict) else {}
    header = first.get("header") if isinstance(first.get("header"), str) and first["header"].strip() else "question"
    text = first.get("question") if isinstance(first.get("question"), str) else None
    return header.strip()[:40], (text.strip()[:120] if text and text.strip() else None)


@dataclass
class Context:
    """What a fold needs from the poll around it."""

    now: float
    ask_text: bool
    start: Callable[[Fold], None]
    repo: Callable[[str | None], dict | None]
    bad_lines: int = 0
