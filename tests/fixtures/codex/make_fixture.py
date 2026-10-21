#!/usr/bin/env python3
"""Write the synthetic Codex home the vt-adapter-codex tests read (``tests/fixtures/codex/home/``), byte-identical on
every run, and the golden event lines a backfill of it must print (``expected-events.jsonl``).

    python3 tests/fixtures/codex/make_fixture.py           (from the repo root)

Every line has the shape of a real Codex 0.160 rollout line (``{timestamp, ordinal, type, payload}``, compact JSON,
the same payload keys), with synthetic values: this repo is public. Every content field (prompts, developer text,
reasoning, tool input and output, assistant and agent messages, the last agent message, base instructions, error
text, world state, compaction, account and user ids, commit hashes, nicknames) holds a string starting
``zz-canary``: the adapter must emit none of them.

The clock is 2026-10-09 19:00 UTC, as in ``fixtures/make_spaces.py``. The sessions:

- **T1**, interactive (``codex-tui``), in /home/fix/robot on ``vt/t-busy-codex``: turn A (a person's, done), turn B
  (started by another agent's message, ends in a usage-limit error), turn C (interrupted), turn D (still open). It
  spawns **S1**, which spawns **S2** (a subagent of a subagent).
- **E1**, ``codex exec`` launched from Claude Code (originator ``Claude Code``), no git; ends overloaded.
- **F1**, a fork of T1 (two ``session_meta`` lines: its own, then T1's copy, which must be ignored).
- **A1**, the day before, archived (``archived_sessions/``).
- One ``.jsonl.zst`` rollout (skipped and reported) and ``session_index.jsonl`` with titles, a rename, a repeat and a
  thread nobody knows.
"""

from __future__ import annotations

import json
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = HERE / "home"
REPO = HERE.parents[2]
UTC = timezone.utc
NOW = datetime(2026, 10, 9, 19, 0, 0, tzinfo=UTC)
HOST = "b55e9683-7854-4121-a56a-9bae7c3ab1da"

T1 = "01a0f1a0-0000-7000-8000-0000000000a1"
S1 = "01a0f1a0-0001-7000-8000-0000000000b1"
S2 = "01a0f1a0-0002-7000-8000-0000000000b2"
E1 = "01a0f1a0-0003-7000-8000-0000000000e1"
F1 = "01a0f1a0-0004-7000-8000-0000000000f1"
A1 = "01a0f1a0-0005-7000-8000-0000000000c1"
ZST = "01a0f1a0-0006-7000-8000-0000000000d1"
UNKNOWN = "01a0f1a0-0007-7000-8000-0000000000ff"

CANARY = "zz-canary"


def at(hms: str, day: int = 9) -> datetime:
    hour, minute, second = hms.split(":")
    whole, _, frac = second.partition(".")
    return datetime(2026, 10, day, int(hour), int(minute), int(whole), int((frac or "0").ljust(6, "0")[:6]), tzinfo=UTC)


def stamp(when: datetime) -> str:
    return when.strftime("%Y-%m-%dT%H:%M:%S.") + f"{when.microsecond // 1000:03d}Z"


class File:
    def __init__(self, thread: str, started: datetime, archived: bool = False):
        self.thread = thread
        self.started = started
        self.archived = archived
        self.rows: list[tuple[datetime, str]] = []

    @property
    def relpath(self) -> str:
        local = self.started.strftime("%Y-%m-%dT%H-%M-%S")
        name = f"rollout-{local}-{self.thread}.jsonl"
        return f"archived_sessions/{name}" if self.archived else self.started.strftime("sessions/%Y/%m/%d/") + name

    def add(self, when: datetime, kind: str, payload: dict) -> None:
        row = {"timestamp": stamp(when), "ordinal": len(self.rows), "type": kind, "payload": payload}
        self.rows.append((when, json.dumps(row, separators=(",", ":"), ensure_ascii=False)))

    # -- the line kinds a rollout holds
    def meta(self, when: datetime, *, thread: str | None = None, root: str | None = None, cwd: str, originator: str,
             source, thread_source: str | None, parent: str | None = None, git: dict | None = None,
             forked_from: str | None = None, nickname: str | None = None) -> None:
        thread = thread or self.thread
        payload = {"creator_user_id": f"user-{CANARY}userid", "creator_account_id": f"{CANARY}-account-6b11",
                   "session_id": root or thread, "id": thread, "forked_from_id": forked_from,
                   "timestamp": stamp(when), "cwd": cwd, "runtime_workspace_roots": [cwd], "originator": originator,
                   "cli_version": "0.160.0", "source": source, "thread_source": thread_source,
                   "parent_thread_id": parent, "agent_nickname": nickname, "agent_path": f"/root/{CANARY}-agent-path"
                   if parent else None, "agent_role": "worker" if parent else None, "model_provider": "openai",
                   "base_instructions": {"text": f"{CANARY}-base-instructions-1d9d"},
                   "history_mode": "paginated", "context_window": {"window_id": "01a0f1a0-ffff-7000-8000-000000000000"}}
        if git is not None:
            payload["git"] = git
        self.add(when, "session_meta", payload)

    def task_started(self, when: datetime, turn: str) -> None:
        self.add(when, "event_msg", {"type": "task_started", "turn_id": turn, "root_turn_id": turn,
                                     "started_at": int(when.timestamp()), "model_context_window": 475000,
                                     "collaboration_mode_kind": "default"})

    def turn_context(self, when: datetime, turn: str, model: str, cwd: str) -> None:
        self.add(when, "turn_context", {"turn_id": turn, "root_turn_id": turn, "cwd": cwd, "workspace_roots": [cwd],
                                        "current_date": "2026-10-09", "timezone": "UTC", "approval_policy": "never",
                                        "sandbox_policy": {"type": "workspace-write"}, "model": model,
                                        "personality": "pragmatic", "effort": "high", "summary": "auto"})

    def message(self, when: datetime, role: str, text: str) -> None:
        self.add(when, "response_item", {"type": "message", "id": f"m-{len(self.rows)}", "role": role,
                                         "content": [{"type": "input_text" if role != "assistant" else "output_text",
                                                      "text": text}], "phase": "final"})

    def reasoning(self, when: datetime) -> None:
        self.add(when, "response_item", {"type": "reasoning", "id": f"r-{len(self.rows)}",
                                         "summary": [{"type": "summary_text", "text": f"{CANARY}-reasoning-44d1"}],
                                         "encrypted_content": f"{CANARY}-encrypted-0b7e"})

    def tool(self, when: datetime, custom: bool = True) -> None:
        call = f"call-{len(self.rows)}"
        if custom:
            self.add(when, "response_item", {"type": "custom_tool_call", "id": f"t-{len(self.rows)}", "call_id": call,
                                             "name": "exec", "input": f"{CANARY}-command-rm-rf-5e21",
                                             "status": "completed"})
            kind = "custom_tool_call_output"
        else:
            self.add(when, "response_item", {"type": "function_call", "id": f"t-{len(self.rows)}", "call_id": call,
                                             "name": "exec_command", "namespace": None,
                                             "arguments": json.dumps({"cmd": f"{CANARY}-arguments-77b3"})})
            kind = "function_call_output"
        self.add(when + timedelta(seconds=1), "response_item", {"type": kind, "id": f"o-{len(self.rows)}",
                                                                "call_id": call, "output": f"{CANARY}-tool-output-a9f0"})

    def agent_message(self, when: datetime) -> None:
        self.add(when, "inter_agent_communication_metadata", {"trigger_turn": True})
        self.add(when, "response_item", {"type": "agent_message", "id": f"a-{len(self.rows)}", "author": "/root/s1",
                                         "recipient": "/root", "content": [{"type": "text",
                                                                            "text": f"{CANARY}-agent-message-2468"}]})

    def noise(self, when: datetime, turn: str) -> None:
        """Lines the adapter must skip: token counts with rate limits, completed items, world state."""

        self.add(when, "event_msg", {"type": "token_count", "info": {"total_token_usage": {"input_tokens": 1}},
                                     "rate_limits": {"limit_id": f"{CANARY}-rate-limit", "primary": {
                                         "used_percent": 12.0, "window_minutes": 300, "resets_at": 1791950400}}})
        self.add(when, "event_msg", {"type": "item_completed", "thread_id": self.thread, "turn_id": turn,
                                     "item": {"type": "AgentMessage", "text": f"{CANARY}-item-completed"},
                                     "started_at_ms": 1, "completed_at_ms": 2})
        self.add(when, "world_state", {"full": True, "state": {"agents_md": f"{CANARY}-world-state"}})

    def complete(self, when: datetime, turn: str, error: dict | None = None) -> None:
        self.add(when, "event_msg", {"type": "task_complete", "turn_id": turn, "started_at": 0,
                                     "completed_at": int(when.timestamp()), "duration_ms": 1000,
                                     "time_to_first_token_ms": 100, "error": error,
                                     "last_agent_message": f"{CANARY}-last-agent-message-e512"})

    def aborted(self, when: datetime, turn: str) -> None:
        self.add(when, "event_msg", {"type": "turn_aborted", "turn_id": turn, "reason": "interrupted",
                                     "started_at": 0, "completed_at": int(when.timestamp()), "duration_ms": 1000})

    def compacted(self, when: datetime) -> None:
        self.add(when, "compacted", {"message": f"{CANARY}-compacted", "replacement_history": [
            {"type": "message", "role": "user", "content": [{"type": "input_text", "text": f"{CANARY}-compacted"}]}]})


GIT = {"commit_hash": f"{CANARY}commit0000", "branch": "vt/t-busy-codex",
       "repository_url": "https://github.com/example/robot.git"}


def sessions() -> list[File]:
    t1 = File(T1, at("15:00:00.100"))
    t1.meta(at("15:00:00.100"), cwd="/home/fix/robot", originator="codex-tui", source="cli", thread_source="user", git=GIT)
    t1.task_started(at("15:00:00.200"), "turn-a")
    t1.message(at("15:00:00.300"), "developer", f"{CANARY}-developer-91c2")
    t1.message(at("15:00:00.400"), "user", f"{CANARY}-prompt-7f3a")
    t1.turn_context(at("15:00:00.500"), "turn-a", "gpt-test-1", "/home/fix/robot")
    t1.reasoning(at("15:00:05.250"))
    t1.tool(at("15:00:20.000"))
    t1.noise(at("15:00:40.000"), "turn-a")
    t1.tool(at("15:01:10.900"), custom=False)
    t1.message(at("15:01:30.000"), "assistant", f"{CANARY}-assistant-text-3c88")
    t1.complete(at("15:01:31.500"), "turn-a")
    t1.task_started(at("15:20:00.000"), "turn-b")
    t1.turn_context(at("15:20:00.100"), "turn-b", "gpt-test-2", "/home/fix/robot-wt")
    t1.agent_message(at("15:20:00.300"))
    t1.reasoning(at("15:20:30.000"))
    t1.complete(at("15:21:05.000"), "turn-b", error={
        "message": f"You've hit your usage limit ({CANARY}-error-text-f00d). Upgrade to Plus to continue using Codex,"
                   " or try again at Oct 9th, 2026 6:21 PM.", "codex_error_info": "usage_limit_exceeded"})
    t1.task_started(at("15:40:00.000"), "turn-c")
    t1.turn_context(at("15:40:00.100"), "turn-c", "gpt-test-2", "/home/fix/robot-wt")
    t1.message(at("15:40:00.200"), "user", f"{CANARY}-prompt-7f3a")
    t1.reasoning(at("15:40:10.000"))
    t1.aborted(at("15:40:20.000"), "turn-c")
    t1.task_started(at("15:50:00.000"), "turn-d")
    t1.turn_context(at("15:50:00.100"), "turn-d", "gpt-test-2", "/home/fix/robot-wt")
    t1.message(at("15:50:00.200"), "user", f"{CANARY}-prompt-7f3a")
    t1.compacted(at("15:50:10.000"))
    t1.reasoning(at("15:50:30.000"))
    t1.tool(at("15:51:45.000"))

    s1 = File(S1, at("15:00:30.000"))
    s1.meta(at("15:00:30.000"), root=T1, parent=T1, cwd="/home/fix/robot", originator="codex-tui",
            source={"subagent": {"thread_spawn": {"parent_thread_id": T1, "depth": 1,
                                                  "agent_path": f"/root/{CANARY}-agent-path",
                                                  "agent_nickname": f"{CANARY}-nickname"}}},
            thread_source="subagent", git=GIT, nickname=f"{CANARY}-nickname")
    s1.task_started(at("15:00:30.100"), "turn-s1")
    s1.message(at("15:00:30.200"), "user", f"{CANARY}-prompt-7f3a")
    s1.turn_context(at("15:00:30.300"), "turn-s1", "gpt-test-1", "/home/fix/robot")
    s1.reasoning(at("15:00:40.000"))
    s1.tool(at("15:00:50.000"))
    s1.message(at("15:01:15.000"), "assistant", f"{CANARY}-assistant-text-3c88")
    s1.complete(at("15:01:20.000"), "turn-s1")

    s2 = File(S2, at("15:00:45.000"))
    s2.meta(at("15:00:45.000"), root=T1, parent=S1, cwd="/home/fix/robot", originator="codex-tui",
            source={"subagent": {"thread_spawn": {"parent_thread_id": S1, "depth": 2}}}, thread_source="subagent",
            git=GIT)
    s2.task_started(at("15:00:45.100"), "turn-s2")
    s2.turn_context(at("15:00:45.200"), "turn-s2", "gpt-test-1", "/home/fix/robot")
    s2.reasoning(at("15:00:55.000"))
    s2.complete(at("15:00:58.000"), "turn-s2")

    e1 = File(E1, at("16:00:00.000"))
    e1.meta(at("16:00:00.000"), cwd="/home/fix/other", originator="Claude Code", source="exec", thread_source="user")
    e1.task_started(at("16:00:00.100"), "turn-e1")
    e1.message(at("16:00:00.200"), "user", f"{CANARY}-prompt-7f3a")
    e1.turn_context(at("16:00:00.300"), "turn-e1", "gpt-test-1", "/home/fix/other")
    e1.reasoning(at("16:00:30.000"))
    e1.tool(at("16:01:30.000"), custom=False)
    e1.complete(at("16:03:10.000"), "turn-e1", error={
        "message": f"Selected model is at capacity ({CANARY}-error-text-f00d).", "codex_error_info": "server_overloaded"})

    f1 = File(F1, at("17:00:00.000"))
    f1.meta(at("17:00:00.000"), cwd="/home/fix/robot", originator="Codex Desktop", source="vscode",
            thread_source="user", git=GIT, forked_from=T1)
    f1.meta(at("17:00:00.000"), thread=T1, cwd="/home/fix/robot", originator="codex-tui", source="cli",
            thread_source="user", git=GIT)          # the source thread's meta, copied: not F1's own
    f1.compacted(at("17:00:00.000"))
    f1.task_started(at("17:00:00.100"), "turn-f1")
    f1.message(at("17:00:00.200"), "user", f"{CANARY}-prompt-7f3a")
    f1.turn_context(at("17:00:00.300"), "turn-f1", "gpt-test-2", "/home/fix/robot")
    f1.reasoning(at("17:00:10.000"))
    f1.complete(at("17:00:20.000"), "turn-f1")

    a1 = File(A1, at("17:00:00.000", day=8), archived=True)
    a1.meta(at("17:00:00.000", day=8), cwd="/home/fix/robot", originator="Codex Desktop", source="vscode",
            thread_source="user", git=GIT)
    a1.task_started(at("17:00:01.000", day=8), "turn-a1")
    a1.message(at("17:00:01.100", day=8), "user", f"{CANARY}-prompt-7f3a")
    a1.turn_context(at("17:00:01.200", day=8), "turn-a1", "gpt-test-1", "/home/fix/robot")
    a1.message(at("17:00:30.000", day=8), "assistant", f"{CANARY}-assistant-text-3c88")
    a1.complete(at("17:00:31.000", day=8), "turn-a1")
    return [t1, s1, s2, e1, f1, a1]


def index_lines() -> list[tuple[datetime, str]]:
    def line(thread: str, name: str, when: datetime) -> tuple[datetime, str]:
        updated = when.strftime("%Y-%m-%dT%H:%M:%S.") + f"{when.microsecond:06d}123Z"   # Codex writes nanoseconds
        return when, json.dumps({"id": thread, "thread_name": name, "updated_at": updated}, separators=(",", ":"))

    return [line(A1, "Archived fixture", at("17:05:00.000", day=8)),
            line(T1, "Arm tracking fixture", at("15:00:30.500")),
            line(UNKNOWN, "A thread this home has no rollout for", at("15:10:00.000")),
            line(T1, "Arm tracking fixture, round 2", at("15:30:00.000")),
            line(T1, "Arm tracking fixture, round 2", at("15:45:00.000"))]


def write_home(target: Path, until: datetime | None = None) -> None:
    """The home as it stood at ``until`` (every line stamped at or before it), or whole. Appends only, so a test can
    call it again with a later time and the files grow the way Codex grows them."""

    for session in sessions():
        rows = [text for when, text in session.rows if until is None or when <= until]
        if not rows:
            continue
        path = target / session.relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        wanted = "".join(text + "\n" for text in rows).encode()
        have = path.read_bytes() if path.exists() else b""
        if have != wanted:
            assert wanted.startswith(have), path
            with open(path, "ab") as handle:
                handle.write(wanted[len(have):])
    index = [text for when, text in index_lines() if until is None or when <= until]
    path = target / "session_index.jsonl"
    wanted = "".join(text + "\n" for text in index).encode()
    have = path.read_bytes() if path.exists() else b""
    if wanted != have:
        assert wanted.startswith(have)
        with open(path, "ab") as handle:
            handle.write(wanted[len(have):])
    zst = target / "sessions" / "2026" / "10" / "01" / f"rollout-2026-10-01T09-00-00-{ZST}.jsonl.zst"
    if not zst.exists():
        zst.parent.mkdir(parents=True, exist_ok=True)
        zst.write_bytes(b"\x28\xb5\x2f\xfd synthetic, not a real zstd frame\n")


def main() -> int:
    if HOME.exists():
        shutil.rmtree(HOME)
    write_home(HOME)
    sys.path.insert(0, str(REPO))
    from vt_adapters.codex.poll import Poller
    import tempfile

    with tempfile.TemporaryDirectory() as state:
        result = Poller([HOME], Path(state), HOST, NOW, tz=UTC, since=NOW - timedelta(days=7)).run()
    text = "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in result.events)
    (HERE / "expected-events.jsonl").write_text(text, encoding="utf-8")
    print(f"wrote {HOME.relative_to(REPO)} and expected-events.jsonl ({len(result.events)} events)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
