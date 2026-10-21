"""``vt-adapter-codex hook``: one Codex hook call (its JSON on stdin) -> at most one spool file. Prints nothing.

Opt-in (N6b: "Codex hooks, trusted once per machine in Codex, which give Codex liveness and asks"); ``doctor`` prints
the hooks.json lines, and nothing here edits Codex's config. Codex 0.160 sends every hook ``session_id`` (the root
session), ``cwd``, ``transcript_path`` and ``hook_event_name``; a hook fired inside a subagent adds ``agent_id``.

| Hook | What it does |
|---|---|
| SessionStart | records the Codex pid (the real parent chain); on ``resume``, spools a fresh ``session.start`` keyed by the process; on ``clear``, a ``session.update`` naming ``prev``; inside a Claude session, a ``parent_hint`` |
| SubagentStart / SubagentStop | records / removes the subagent's pid record |
| PermissionRequest | spools ``ask.open`` (kind ``permission``, label = the tool's name; never its input) |
| PostToolUse | closes the oldest open ask for that tool as ``answered`` |
| Stop, UserPromptSubmit / Interrupt | close the session's open asks (``unknown`` / ``cancelled``) |
| SessionEnd | spools ``session.end`` (``exit``) and closes its asks as ``gone`` |

WHY no ask text, even with ``--ask-text``: a Codex permission ask's only body is the command it wants to run, and PEP
0011 §2.3 never lets a command out. WHY it always exits 0 and swallows errors: a hook that fails or prints can block
or derail the agent; the last error is kept in ``<state>/hook-error.json`` for ``doctor``.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from . import NAME
from .common import SID, eid, fmt_ts, machine_id, spool_dir, state_dir, write_atomic
from .live import Record, boot_id, find_agent, pid_namespace, records
from .rollout import kind_of, open_links, sids_of

SRC = f"{NAME}/hook"
#: The env vars other agents set inside their sessions, so a Codex run launched from one names it as its parent
#: (PEP 0011 §2.4 rule 4, "a Codex run launched from Claude"). WHY here and not in the core: the core never names an
#: agent; an adapter may know the agents that launch it.
PARENT_ENVS = {"CLAUDE_CODE_SESSION_ID": "claude-code"}
CLOSERS = {"Stop": "unknown", "UserPromptSubmit": "unknown", "Interrupt": "cancelled", "SessionEnd": "gone"}


def _thread_ids(payload: dict) -> tuple[str, str] | None:
    """(the thread this hook is about, its root session)."""

    root = payload.get("session_id")
    if not isinstance(root, str) or not root:
        return None
    agent = payload.get("agent_id")
    return (agent, root) if isinstance(agent, str) and agent and agent != root else (root, root)


def _sid(thread: str, root: str) -> str:
    return f"{NAME}:{thread}" if thread == root else f"{NAME}:{root}/{thread}"


class Hook:
    def __init__(self, payload: dict, now: datetime, host: str | None, state: Path | None = None,
                 spool: Path | None = None, proc_root: str = "/proc", start_pid: int | None = None,
                 env: dict | None = None):
        self.payload = payload
        self.now = now
        self.host = host
        self.state = state or state_dir()
        self.spool = spool or spool_dir()
        self.proc_root = proc_root
        self.start_pid = start_pid if start_pid is not None else os.getppid()
        self.env = os.environ if env is None else env
        self.events: list[dict] = []

    # -------------------------------------------------------------- pieces

    def event(self, sid: str, etype: str, key: str, **fields: Any) -> None:
        if self.host is None:
            return
        self.events.append({"schema": "vt-event/1", "id": eid(sid, etype, key), "ts": fmt_ts(self.now),
                            "host": self.host, "src": SRC, "sid": sid, "type": etype, **fields})

    def record(self, thread: str, root: str, kind: str, source: str | None, sid: str | None = None) -> Record:
        found = find_agent(self.start_pid, self.proc_root)
        record = Record(sid=sid or _sid(thread, root), thread=thread, root=root, kind=kind,
                        pid=found[0] if found else None, start=found[1] if found else None,
                        boot=boot_id(self.proc_root), pidns=pid_namespace(self.proc_root), at=fmt_ts(self.now),
                        source=source)
        write_atomic(self.state / "pids" / f"{thread}.json", json.dumps(record.__dict__, indent=1) + "\n")
        return record

    def asks(self, thread: str) -> list[dict]:
        try:
            data = json.loads((self.state / "asks" / f"{thread}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return [a for a in data if isinstance(a, dict) and isinstance(a.get("ask"), str)] if isinstance(data, list) else []

    def save_asks(self, thread: str, asks: list[dict]) -> None:
        path = self.state / "asks" / f"{thread}.json"
        if asks:
            write_atomic(path, json.dumps(asks) + "\n")
        else:
            try:
                path.unlink()
            except OSError:
                pass

    def close_asks(self, thread: str, sid: str, how: str, tool: str | None = None) -> None:
        asks = self.asks(thread)
        if not asks:
            return
        if tool is not None:
            match = next((a for a in asks if a.get("tool") == tool), None)
            closing = [match] if match else []
        else:
            closing = list(asks)
        for ask in closing:
            self.event(sid, "ask.close", ask["ask"], ask=ask["ask"], how=how)
        self.save_asks(thread, [a for a in asks if a not in closing])

    def meta(self) -> dict | None:
        """The rollout's own session_meta (its first line), for a resumed session's fresh start line."""

        path = self.payload.get("transcript_path")
        if not isinstance(path, str) or not path:
            return None
        try:
            with open(path, "rb") as handle:
                row = json.loads(handle.readline())
        except (OSError, ValueError):
            return None
        payload = row.get("payload") if isinstance(row, dict) and row.get("type") == "session_meta" else None
        return payload if isinstance(payload, dict) else None

    # -------------------------------------------------------------- the hook

    def run(self) -> list[dict]:
        name = self.payload.get("hook_event_name")
        ids = _thread_ids(self.payload)
        if not isinstance(name, str) or ids is None:
            return []
        thread, root = ids
        sid = _sid(thread, root)
        meta = self.meta() if not self.payload.get("agent_id") else None
        found = sids_of(meta) if meta is not None else None
        if found is not None:
            # WHY the rollout's own meta first: it is what poll reads, so the hook and the log name the same sid
            # whatever Codex puts in session_id; session_id (and agent_id, inside a subagent) is the fallback
            sid, thread = found[0], meta["id"]
            root = meta["session_id"] if isinstance(meta.get("session_id"), str) and meta["session_id"] else thread
        if len(sid) > 200 or not SID.match(sid):
            return []
        if name == "SessionStart":
            self.session_start(thread, root, sid, meta)
        elif name == "SubagentStart":
            self.record(thread, root, "subagent", "subagent")
        elif name == "SubagentStop":
            self.close_asks(thread, sid, "gone")
            _unlink(self.state / "pids" / f"{thread}.json")
        elif name == "PermissionRequest":
            tool = self.payload.get("tool_name") if isinstance(self.payload.get("tool_name"), str) else "tool"
            turn = self.payload.get("turn_id") if isinstance(self.payload.get("turn_id"), str) else ""
            ask = "perm-" + eid(sid, turn, tool, fmt_ts(self.now), str(len(self.asks(thread))))
            self.event(sid, "ask.open", ask, ask=ask, kind="permission", label=tool[:40])
            self.save_asks(thread, self.asks(thread) + [{"ask": ask, "tool": tool, "at": fmt_ts(self.now)}])
        elif name == "PostToolUse":
            tool = self.payload.get("tool_name") if isinstance(self.payload.get("tool_name"), str) else "tool"
            self.close_asks(thread, sid, "answered", tool)
        elif name in CLOSERS:
            self.close_asks(thread, sid, CLOSERS[name])
            if name == "SessionEnd":
                self.session_end(thread, root, sid)
        self.spool_events()
        self.mark_seen(name)
        return self.events

    def session_start(self, thread: str, root: str, sid: str, meta: dict | None) -> None:
        source = self.payload.get("source") if isinstance(self.payload.get("source"), str) else None
        previous = [r for _p, r in records(self.state) if r.kind == "session" and r.thread != thread]
        record = self.record(thread, root, "session" if thread == root else "subagent", source, sid)
        if source == "resume":
            if meta is not None and sids_of(meta) is not None:
                kind = kind_of(meta)
                parent = sids_of(meta)[1]
                incarnation = (f"proc:{record.boot}:{record.pid}:{record.start}" if record.pid is not None
                               else f"hook:{fmt_ts(self.now)}")
                fields: dict[str, Any] = {"agent": NAME, "kind": kind, "parent": parent}
                cwd = self.payload.get("cwd") if isinstance(self.payload.get("cwd"), str) else meta.get("cwd")
                if isinstance(cwd, str) and cwd:
                    fields["cwd"] = cwd
                git = meta.get("git") if isinstance(meta.get("git"), dict) else {}
                fields["branch"] = git.get("branch") if isinstance(git.get("branch"), str) and git.get("branch") else None
                model = self.payload.get("model")
                if isinstance(model, str) and model:
                    fields["model"] = model
                fields["open"] = open_links(thread, kind, None)
                self.event(sid, "session.start", incarnation, **fields)
        if source == "clear" and record.pid is not None:
            # WHY the same pid and start time: /clear starts a new thread in the same Codex process; the one it
            # replaced is the newest other session record of that process (PEP 0011 §2.3, prev).
            same = [r for r in previous if (r.pid, r.start, r.boot) == (record.pid, record.start, record.boot)]
            if same:
                before = max(same, key=lambda r: r.at)
                self.event(sid, "session.update", f"prev:{before.sid}", prev=before.sid)
                _unlink(self.state / "pids" / f"{before.thread}.json")
        for env, agent in PARENT_ENVS.items():
            value = self.env.get(env)
            hint = f"{agent}:{value}" if isinstance(value, str) and value else None
            if hint and len(hint) <= 200 and SID.match(hint) and thread == root:
                self.event(sid, "session.update", f"parent_hint:{hint}", parent_hint=hint)

    def session_end(self, thread: str, root: str, sid: str) -> None:
        self.event(sid, "session.end", f"end:{fmt_ts(self.now)}", reason="exit", last_seen=fmt_ts(self.now))
        for path, record in records(self.state):
            if record.thread == thread or (thread == root and record.root == root):
                _unlink(path)

    def spool_events(self) -> None:
        """One file per hook call, holding finished vt-event/1 lines with their ids already minted (PEP 0011 §3:
        ingest's crash safety). A dot-named temp file renamed into place, so a drain never sees half of one."""

        if not self.events:
            return
        name = f"{self.now.strftime('%Y%m%dT%H%M%S%fZ')}-{NAME}-{self.events[0]['id']}.jsonl"
        write_atomic(self.spool / name, "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in self.events))

    def mark_seen(self, name: str) -> None:
        path = self.state / "hooks-seen.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        data = data if isinstance(data, dict) else {}
        data.setdefault("first", fmt_ts(self.now))
        data["last"] = fmt_ts(self.now)
        data.setdefault("events", {})[name] = fmt_ts(self.now)
        write_atomic(path, json.dumps(data, indent=1, sort_keys=True) + "\n")


def _unlink(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


def main(stdin: Any = None, now: datetime | None = None) -> int:
    """Read one hook call from stdin. Always exits 0 and prints nothing (PEP 0011 §2.7)."""

    state = state_dir()
    try:
        text = (stdin or sys.stdin).read()
        payload = json.loads(text) if text.strip() else {}
        host, _why = machine_id(os.environ.get("VT_HOST") or None)
        Hook(payload if isinstance(payload, dict) else {}, now or datetime.now().astimezone(), host).run()
    except Exception as exc:  # noqa: BLE001 - a hook must never fail the agent
        try:
            write_atomic(state / "hook-error.json", json.dumps({"at": fmt_ts(datetime.now().astimezone()),
                                                                "error": type(exc).__name__}) + "\n")
        except OSError:
            pass
    return 0

