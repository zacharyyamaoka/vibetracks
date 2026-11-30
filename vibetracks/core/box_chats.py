"""A track's earlier chats as the box viewer's transcript archive (``bb-transcripts/1``), answered by vt serve.

    GET /box/<track>/data/local/transcripts/index.json?ref=<sha>          -> index(...)
    GET /box/<track>/data/local/transcripts/<session>-<part>.json?ref=... -> part(...)

The rows are every chat Vibe Tracks attributes to the track (``box_peers.chats``: joined to it, or it or a subagent ran
in the box's folder, at any time) plus the box's own committed ``sources/transcripts.json``. Each chat's text is the
vault's exported chat (``Sources/Chats``), found by blackbox_agent's own resolver (``transcripts._archive``), so the
viewer's stock reader (``<bb-transcripts>``, data-ui views) opens it. Nothing is copied into the box or its build.

WHY here and not in the box's commit (Zach, 2026-11-29, fb-071ab47f / fb-abcf1a5d / fb-821f62f9: "I go onto the track
but its not clear to me the prior context", "I was hoping to see my old transcripts in the track"): only 3 boxes ever
wrote the manifest by hand, so nearly every track opened with no transcripts at all, although Vibe Tracks knows which
chats worked on it and the vault has their exports.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from ..vendor import blackbox_agent as _vendored
from ..vendor.blackbox_agent import sources as bb_sources
from ..vendor.blackbox_agent import workspace_files as _workspace_files

# WHY these names: the vendored package is a release copied unedited (tools/vendor_blackbox.py), so transcripts.py keeps
# its absolute `from blackbox_agent.<module> import ...`. vt otherwise runs that package in a child process with it on
# sys.path; here only its two leaf modules are needed, so they are named once (an already imported blackbox_agent wins).
for _name, _module in (("blackbox_agent", _vendored), ("blackbox_agent.sources", bb_sources),
                       ("blackbox_agent.workspace_files", _workspace_files)):
    sys.modules.setdefault(_name, _module)
from ..vendor.blackbox_agent import transcripts as bb_transcripts  # noqa: E402

SCHEMA = bb_transcripts.SCHEMA
AGENTS = {"claude-code": "Claude Code", "codex": "Codex"}
REF = re.compile(r"[0-9a-f]{40}")
PART = re.compile(rf"({bb_transcripts.SESSION})-(\d+)")
SUMMARY_CHARS = 160
#: a "Zach:" turn that is not his own words: a relayed peer message, a loaded skill, a resumed-context summary
NOT_HIS = ("Another Claude session sent a message", "Base directory for this skill", "This session is being continued",
           "<", "Stop hook feedback", "[Request interrupted")


def _uuid(sid: str) -> str | None:
    rest = sid.partition(":")[2]
    return rest if re.fullmatch(bb_transcripts.SESSION, rest) else None


def _manifest(folder: Path, ref: str) -> list[dict]:
    try:
        text = subprocess.run(["git", "-C", str(folder), "show", f"{ref}:{bb_transcripts.MANIFEST}"], check=True,
                              capture_output=True, text=True, timeout=10).stdout
        return bb_transcripts.catalog(text)
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


def _asks(texts: list[str]) -> list[str]:
    asks = []
    for text in texts:
        for block in re.split(r"^---\s*$", text, flags=re.M):
            block = block.strip()
            if not block.startswith("**Zach:**"):
                continue
            # WHY unwrap a paste first: <pasted_content id=…> is the client's wrapper around his own words
            said = re.sub(r"</?pasted_content[^>]*>", " ", block[len("**Zach:**"):]).strip()
            if said and not said.startswith(NOT_HIS):
                asks.append(said)
    return asks


def _summary(texts: list[str]) -> tuple[str, int]:
    """His first own words in the chat, one line, and how many turns he took. Read from the export, never written."""

    asks = _asks(texts)
    turns = sum(text.count("\n**Zach:**") + text.startswith("**Zach:**") for text in texts)
    if not asks:
        return "", turns
    line = re.sub(r"\s+", " ", re.sub(r"[#>*`_\[\]]", "", asks[0])).strip()
    return (line if len(line) <= SUMMARY_CHARS else line[:SUMMARY_CHARS - 1].rstrip() + "…"), turns


def _rows(folder: Path, ref: str, observation: dict) -> list[dict]:
    rows = {row["session"]: dict(row) for row in _manifest(folder, ref)}
    for chat in observation.get("chats") or []:
        session = _uuid(chat.get("sid") or "")
        if session is None:
            continue
        row = rows.setdefault(session, {"session": session, "title": chat.get("title") or "",
                                        "agent": AGENTS.get(chat.get("agent"), chat.get("agent") or "")})
        row.setdefault("started", chat.get("started"))
        if chat.get("last"):
            row["last"] = chat["last"]
    return sorted(rows.values(), key=lambda row: (row.get("started") or "", row["session"]))


def index(folder: Path, ref: str, observation: dict) -> dict:
    """The ``bb-transcripts/1`` index the viewer reads: one row per chat, its archive parts and a one-line summary."""

    here = bb_sources.machine()
    out = []
    for row in _rows(folder, ref, observation):
        parts = bb_transcripts._archive(folder, here, row["session"])
        summary, turns = _summary([text for _, text in parts])
        title = row.get("title") or (summary[:80] if summary else f"Chat {row['session'][:8]}")
        out.append({**row, "title": title, "summary": summary, "turns": turns,
                    "parts": [{"day": day, "part": number} for number, (day, _) in enumerate(parts)]})
    return {"schema": SCHEMA, "ref": ref, "transcripts": out}


def part(folder: Path, ref: str, observation: dict, name: str) -> dict | None:
    """One archive part, ``<session>-<n>``, of a chat the index lists; None for anything else."""

    match = PART.fullmatch(name)
    if not match:
        return None
    session, number = match[1], int(match[2])
    if not any(row["session"] == session for row in _rows(folder, ref, observation)):
        return None
    parts = bb_transcripts._archive(folder, bb_sources.machine(), session)
    if number >= len(parts):
        return None
    return {"ref": ref, "session": session, "text": parts[number][1]}
