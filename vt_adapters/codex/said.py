"""What the person said in Codex, for ``vt feedback mine`` (PEP 0020): the same two modes as Claude's, one JSON line per message.

    vt-adapter-codex said --since <RFC 3339> [--until <RFC 3339>] [--limit N]
    vt-adapter-codex classify [--model sonnet]            stdin: {messages: [{n, text}], tracks: [{id, title, purpose}]}

Zach, 2026-10-31: "All feedback I type in the chat should appear in the feedback registery".

**The adapter's rule stands for everything it sends to ``vt ingest``** (PEP 0011 §2.3): ``poll`` and ``hook`` carry metadata
only. This mode writes nothing and sends nothing anywhere: it prints to the process that asked, as Claude's does.

**Whose words.** A rollout's ``response_item`` ``message`` lines with role ``user``, in a session a person started: never
a ``codex exec`` (Claude's audits, 95% of the rollouts here), a subagent, a thread Codex made for itself, or a session
another program opened (:data:`PROGRAMS`), and never a turn another agent started (``trigger_turn``). Codex sends what it
injects as separate blocks of the same message, so each block is judged alone (:data:`HARNESS`, and Claude's
:func:`~vt_adapters.claude_code.said.person_words`) and his stay. A message's id comes from its time and its words: a
fork copies its source's lines, and a message is printed once.

**Why the classifier is Claude's:** it reads words and is told nothing about the agent they were said to, and one prompt
is one ruler for every source. Codex has no equivalent of ``claude -p --json-schema``'s no-tools, no-session run.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Iterator

from ..claude_code.said import MIN_CHARS, classify, person_words
from .common import account_of, eid, parse_ts
from .poll import rollout_files
from .rollout import kind_of, sids_of

#: A block opening with one of these is Codex or a tool talking, measured on every interactive rollout here.
HARNESS = ("<environment_context", "# AGENTS.md instructions", "<recommended_plugins", "<skill>", "<heartbeat>",
           "<in-app-browser-context", "# Files mentioned by the user", "# Files pasted by the user", "<image", "</image",
           "<subagent_notification", "<codex_internal_context", "[external unsupported block")
#: Originators that start interactive-looking sessions by themselves (their ``source`` is ``vscode``, as the Desktop's).
PROGRAMS = ("Claude Code", "obsidian-vibe-kanban")
_DATA_URL = re.compile(r"^data:(image/[a-z0-9.+-]+);base64,(.*)$", re.S)
#: How far into a line its kind shows (the same cut as :meth:`rollout.Rollout.fold_line`): most bytes are never parsed.
_HEAD = 400


def _text_of(content: Any) -> tuple[str, list[dict]]:
    """(his words in a message, its images): each block alone, because the injected ones sit beside his."""

    texts: list[str] = []
    images: list[dict] = []
    for block in content if isinstance(content, list) else []:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "input_text" and isinstance(block.get("text"), str):
            words = person_words(block["text"])
            if words and not words.startswith(HARNESS):
                texts.append(words)
        elif block.get("type") == "input_image" and isinstance(block.get("image_url"), str):
            data = _DATA_URL.match(block["image_url"])
            if data:
                images.append({"media_type": data.group(1), "data": data.group(2)})
    return "\n\n".join(texts), images


def _a_person_started(meta: dict) -> bool:
    return kind_of(meta) == "interactive" and meta.get("originator") not in PROGRAMS


def _parse(raw: bytes) -> dict:
    try:
        row = json.loads(raw)
    except ValueError:
        return {}
    return row if isinstance(row, dict) else {}


def messages(path: str, since: datetime, until: datetime) -> Iterator[dict]:
    """One rollout's messages by the person in the window, in the order said. ``thread`` and ``kind`` come from its first
    line; a later ``session_meta`` is a fork repeating its source's."""

    try:
        handle = open(path, "rb")
    except OSError:
        return
    with handle:
        head = _parse(handle.readline())
        meta = head.get("payload") if head.get("type") == "session_meta" else None
        ids = sids_of(meta) if isinstance(meta, dict) else None
        if ids is None or not _a_person_started(meta):
            return
        cwd = meta.get("cwd") if isinstance(meta.get("cwd"), str) else None
        git = meta.get("git") if isinstance(meta.get("git"), dict) else {}
        another_agent = False
        for raw in handle:
            start = raw[:_HEAD]
            if b'"task_started"' in start:
                another_agent = False
            elif b'"inter_agent_communication_metadata"' in start:
                another_agent = (_parse(raw).get("payload") or {}).get("trigger_turn") is True or another_agent
            elif b'"turn_context"' in start:
                now = (_parse(raw).get("payload") or {}).get("cwd")
                cwd = now if isinstance(now, str) and now else cwd
            elif b'"user"' in start and not another_agent:
                row = _parse(raw)
                payload = row.get("payload") if row.get("type") == "response_item" else None
                if not isinstance(payload, dict) or payload.get("type") != "message" or payload.get("role") != "user":
                    continue
                when = parse_ts(row.get("timestamp"))
                if when is None or not since <= when <= until:
                    continue
                words, images = _text_of(payload.get("content"))
                if len(words) >= MIN_CHARS:
                    yield {"sid": ids[0], "thread": meta["id"], "at": row["timestamp"], "cwd": cwd,
                           "branch": git.get("branch") if isinstance(git.get("branch"), str) else None,
                           "text": words, "images": images}


def _titles(home: Path) -> dict[str, str]:
    """``{thread: name}`` from ``session_index.jsonl``, the last name of each."""

    try:
        lines = (home / "session_index.jsonl").read_bytes().split(b"\n")
    except OSError:
        return {}
    named = [_parse(raw) for raw in lines if raw.strip()]
    return {row["id"]: row["thread_name"] for row in named if isinstance(row.get("id"), str) and isinstance(row.get("thread_name"), str)}


def said(homes: Iterable[Path], since: datetime, until: datetime, limit: int | None = None) -> list[dict]:
    """Every person's message in the window across these homes, newest ``limit`` when given, oldest first, each once."""

    out: list[dict] = []
    seen: set[str] = set()
    for home in homes:
        listing, _compressed = rollout_files(home)
        titles = _titles(home)
        for path, info in listing:
            if info.st_mtime < since.timestamp():
                continue
            for item in messages(path, since, until):
                message = eid(item["at"], item["text"])
                if message in seen:
                    continue
                seen.add(message)
                sid, thread = item.pop("sid"), item.pop("thread")
                out.append({"session": sid, "message": message, "account": account_of(home), **item, "title": titles.get(thread)})
    out.sort(key=lambda m: (parse_ts(m["at"]), m["message"]))
    return out[-limit:] if limit else out


__all__ = ["HARNESS", "PROGRAMS", "classify", "messages", "parse_ts", "person_words", "said"]
