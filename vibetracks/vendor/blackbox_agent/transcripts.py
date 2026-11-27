"""Resolve attributed chat exports for a machine-local dashboard."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from blackbox_agent.sources import Machine
from blackbox_agent.workspace_files import PREVIEW_LIMIT

MANIFEST = "sources/transcripts.json"
SITE_PATH = Path("data/local/transcripts")
SCHEMA = "bb-transcripts/1"
SESSION = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
HEADER = re.compile(r"\A\ufeff?---\r?\n(.*?)^---\r?$", re.M | re.S)
DAY = re.compile(r"\d{4}-\d{2}-\d{2}\Z")
TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})\Z")


def catalog(text: str) -> list[dict]:
    data = json.loads(text)
    rows = data.get("transcripts") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        raise ValueError("expected an object with a transcripts array")
    found = {}
    for index, row in enumerate(rows, 1):
        prefix = f"entry {index}"
        fields = ("session", "agent", "title", "started")
        if not isinstance(row, dict) or set(row) != set(fields) or not all(
                isinstance(row[key], str) and row[key].strip() for key in fields):
            raise ValueError(f"{prefix}: expected session, agent, title and started")
        session = row["session"]
        if not re.fullmatch(SESSION, session) or session in found:
            raise ValueError(f"{prefix}: session must be a unique full lowercase UUID")
        if not TIME.fullmatch(row["started"]):
            raise ValueError(f"{prefix}: started must be an ISO timestamp with a UTC offset")
        try:
            started = datetime.fromisoformat(row["started"].replace("Z", "+00:00"))
        except ValueError:
            raise ValueError(f"{prefix}: started must be an ISO timestamp with a UTC offset") from None
        found[session] = (started, row)
    return [row for _, row in sorted(found.values(), key=lambda item: (item[0], item[1]["session"]))]


def _archive_part(file: Path, root: Path, session: str) -> tuple[str | None, str] | None:
    try:
        resolved = file.resolve(strict=True)
        if not resolved.is_relative_to(root) or not resolved.is_file() or resolved.stat().st_size > PREVIEW_LIMIT:
            return None
        text = resolved.read_bytes().decode("utf-8")
    except (OSError, RuntimeError, UnicodeError):
        return None
    header = HEADER.match(text)
    if not header or not re.search(rf"^session:[ \t]*[\"']?{session}[\"']?[ \t]*\r?$", header[1], re.M):
        return None
    day = re.search(r"^day:[ \t]*(\S+)[ \t]*\r?$", header[1], re.M)
    return (day[1] if day and DAY.fullmatch(day[1]) else None), text


def _archive(box: Path, here: Machine | None, session: str) -> list[tuple[str | None, str]]:
    local = (box / "sources" / "local").resolve()
    # WHY local override: a machine without the archive can carry one deliberate copy.
    override = _archive_part(local / f"{session}.md", local, session) if local.is_relative_to(box) else None
    if override:
        return [override]
    if here is None:
        return []
    root = (here.notes / "Sources" / "Chats").resolve()
    short = session[:8]
    # Exporters name single-file sessions and split-session indexes with this same short ID.
    # The exact UUID in each candidate's front matter is authoritative.
    parts = []
    for hub in sorted(root.glob(f"*/*{short} (CHAT).md")):
        found = _archive_part(hub, root, session)
        if found is None:
            continue
        sibling = hub.with_suffix("")
        split = [_archive_part(part, root, session) for part in sorted(sibling.glob(f"{short} *.md"))]
        parts.append([part for part in split if part and part[0]] or [found])
    return parts[0] if len(parts) == 1 else []


def stage(site: Path, box: Path, ref: str, rows: list[dict], here: Machine | None) -> None:
    if not rows:
        return
    target = site / SITE_PATH
    target.mkdir(parents=True)
    index = []
    for row in rows:
        session = row["session"]
        parts = _archive(box, here, session)
        names = []
        for number, (day, text) in enumerate(parts):
            name = f"{session}-{number}.json"
            (target / name).write_text(json.dumps({"ref": ref, "session": session, "text": text}, ensure_ascii=False),
                                       encoding="utf-8")
            names.append({"day": day, "part": number})
        index.append({**row, "parts": names})
    (target / "index.json").write_text(json.dumps({"schema": SCHEMA, "ref": ref, "transcripts": index},
                                                  ensure_ascii=False), encoding="utf-8")
