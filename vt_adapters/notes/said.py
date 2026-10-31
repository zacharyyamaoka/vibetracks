"""What a person typed into a vault of notes, for ``vt feedback mine`` (PEP 0020): each new paragraph a message.

    [feedback.notes]                                   in config.toml
    vault = "/home/me/brain"                           required: without it the adapter reads nothing
    start = "2026-10-31"                               nothing from a note dated before this (no backfill, Zach 2026-10-31)
    folders = ["Sources/Daily Notes"]                  what he typed, from the top of the vault
    voice_folders = ["Sources/Voice Notes/Plaud"]      transcripts: his own turns only
    speakers = ["Zach"]                                the names a transcript gives his turns

**Whose words.** Only what he typed: no frontmatter, no callout or blockquote (a ``[!ai]`` reply, a pasted answer: a quote
of his own is lost with them, and a missed row costs less than a wrong one), no code fence, table, comment, image, or a line
that is only a link, and nothing from a note whose ``familiarity`` says an AI made it. A voice transcript counts only when
it names him: most of Plaud's say ``Speaker 1``, which is a different person from one file to the next, so a file without
his name is skipped and counted (``doctor``), never guessed.

**A note is a stream, so it needs two things a transcript has for free.** A paragraph has no id and no time of its own:

- its ``message`` is a hash of the note and the paragraph, so the same words in the same note are the same moment;
- its ``at`` is the moment this adapter first saw it, kept per note in ``<vt home>/cursors/notes/seen.json``.

WHY first seen and not the file's mtime: the mtime moves with every edit, so every paragraph of a note edited at 16:00
would be new at 16:00. And ``vt feedback mine``'s watermark is one time across all notes: a paragraph with an ``at`` before
it is gone, so an ``at`` must only ever be later than what was handed over, which a time of noticing is and a time of
writing in another file is not. ``at`` advances a millisecond per paragraph, so a watermark falls between two of them.

**Why ``poll`` writes the state and ``said`` never does.** ``said`` can't tell a ``--dry-run`` from a real run, and a dry run
writes nothing at all (mine.py). So the state only ever says when a paragraph was seen, never that it was handled: the
watermark says that, and it moves only when a run finished, so a failed classifier call loses nothing. ``poll`` runs on
every ``vt serve`` tick. A paragraph no poll has seen yet goes out with its file's mtime; when no tick is running, an edit to
a note therefore sends its unseen paragraphs again, which costs a classifier call and no row (mine.py never files the same
message or the same words twice).

**The limit takes the oldest, unlike Claude's.** A daily note's first sight is hundreds of paragraphs at once, and the
newest ``limit`` would carry the watermark past the rest; the oldest leave them for the next run.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tomllib
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable, Iterator

from ..claude_code.said import MIN_CHARS, classify
from ..codex.common import parse_ts, vt_home, write_atomic
from . import NAME

START = date(2026, 10, 31)
FOLDERS = ("Sources/Daily Notes",)
VOICE_FOLDERS = ("Sources/Voice Notes/Plaud",)
SPEAKERS = ("Zach",)
#: A ``familiarity`` value that says an AI wrote the note, as the vault spells it.
AI_MADE = re.compile(r"\bAI\b|\bClaude\b", re.I)
MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}

_FRONTMATTER = re.compile(r"\A﻿?---\r?\n(.*?)\r?\n?---[ \t]*(?:\r?\n|\Z)", re.S)
_COMMENT = re.compile(r"%%.*?%%", re.S)
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
_HEADING = re.compile(r"^#{1,6}\s+(.*?)\s*#*\s*$")
_RULE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
_TOP_ITEM = re.compile(r"^(?:[-*+]|\d+[.)])\s")
_TAG = re.compile(r"^\s*</?[A-Za-z!]")
_EMBED = re.compile(r"!\[\[[^\]]*\]\]|!\[[^\]]*\]\([^)]*\)")
_ONLY_A_LINK = re.compile(r"^\s*(?:[-*+]\s+)?(?:\[\[[^\]]*\]\]|https?://\S+)\s*$")
_ANCHOR = re.compile(r"\s+\^[A-Za-z0-9-]+\s*$")
_LINK_SYNTAX = re.compile(r"[#|^:%\[\]\\]+")
_TURN = re.compile(r"^(?P<who>[^:\n]{1,40}):\s*(?P<words>\S.*)$")
_SPOKEN = re.compile(r"^##\s+Transcript\s*$", re.M)
_NAMED_DATE = re.compile(r"\b([A-Za-z]{3})[a-z]* (\d{1,2}),? (\d{4})\b")
_ISO_DATE = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")


@dataclass
class Config:
    vault: Path | None = None
    start: date = START
    folders: tuple[str, ...] = FOLDERS
    voice_folders: tuple[str, ...] = VOICE_FOLDERS
    speakers: tuple[str, ...] = SPEAKERS


@dataclass
class Paragraph:
    text: str
    heading: str | None = None


@dataclass
class Note:
    path: Path
    rel: str                    # from the top of the vault, with its .md
    voice: bool
    mtime: float = 0.0
    mtime_ns: int = 0
    paragraphs: list[Paragraph] = field(default_factory=list)


def read_config(home: Path | None = None) -> Config:
    """``[feedback.notes]`` from ``config.toml``, the defaults for what it leaves out. A bad value stops the mode, loudly."""

    path = (home or vt_home()) / "config.toml"
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        data = {}
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise SystemExit(f"{path}: {exc}") from None
    section = data.get("feedback", {}).get("notes", {}) if isinstance(data.get("feedback"), dict) else {}
    vault = os.environ.get("VT_NOTES_VAULT") or section.get("vault")
    start = section.get("start", START)
    try:
        start = start if isinstance(start, date) else date.fromisoformat(str(start))
    except ValueError:
        raise SystemExit(f"{path}: [feedback.notes] start {start!r} is not a date") from None
    return Config(Path(vault).expanduser() if vault else None, start, tuple(section.get("folders", FOLDERS)),
                  tuple(section.get("voice_folders", VOICE_FOLDERS)), tuple(section.get("speakers", SPEAKERS)))


def frontmatter(text: str) -> tuple[str, str]:
    """(the frontmatter, the rest), the frontmatter '' when the note has none."""

    found = _FRONTMATTER.match(text)
    return (found.group(1), text[found.end():]) if found else ("", text)


def made_by_ai(text: str) -> bool:
    """Does the note's frontmatter say an AI wrote it? ``familiarity: X`` or the same as a one-item list."""

    head = frontmatter(text)[0]
    found = re.search(r"^familiarity:[ \t]*(.*(?:\n[ \t]+-.*)*)", head, re.M)
    return bool(found and AI_MADE.search(found.group(1)))


def paragraphs(text: str) -> list[Paragraph]:
    """The paragraphs he typed, each with the heading above it. A top-level list item is one paragraph with the lines under
    it, so a bullet added to a list is new and its neighbours are not."""

    out: list[Paragraph] = []
    lines: list[str] = []
    heading: str | None = None
    fence: str | None = None

    def flush() -> None:
        body = _ANCHOR.sub("", "\n".join(lines)).strip()
        lines.clear()
        if len(body) >= MIN_CHARS and all(p.text != body for p in out):
            out.append(Paragraph(body, heading))

    for line in _COMMENT.sub("", frontmatter(text)[1]).splitlines():
        marker = _FENCE.match(line)
        if fence is not None:
            if marker and marker.group(1)[0] == fence:
                fence = None
            continue
        if marker:
            flush()
            fence = marker.group(1)[0]
            continue
        title = _HEADING.match(line)
        if title:
            flush()
            heading = title.group(1)
            continue
        words = _EMBED.sub("", line)
        stripped = words.strip()
        if (not stripped or stripped.startswith((">", "|")) or _RULE.match(words) or _TAG.match(words) or _ONLY_A_LINK.match(words)):
            flush()
            continue
        if _TOP_ITEM.match(words):
            flush()
        lines.append(words.rstrip())
    flush()
    return out


def voice_paragraphs(text: str, speakers: Iterable[str]) -> list[Paragraph] | None:
    """His turns in a transcript's ``## Transcript``, or None when no turn there carries his name."""

    found = _SPOKEN.search(text)
    if not found:
        return None
    names = {name.casefold() for name in speakers}
    turns = [_TURN.match(line) for line in text[found.end():].splitlines()]
    his = [t.group("words").strip() for t in turns if t and t.group("who").strip().casefold() in names]
    if not his:
        return None
    return [Paragraph(words, "Transcript") for words in dict.fromkeys(his) if len(words) >= MIN_CHARS]


def note_date(name: str, text: str, mtime: float) -> date:
    """The day a note is about: its name, else its frontmatter, else the file's mtime."""

    named = _NAMED_DATE.search(name)
    if named and named.group(1).lower() in MONTHS:
        try:
            return date(int(named.group(3)), MONTHS[named.group(1).lower()], int(named.group(2)))
        except ValueError:
            pass
    head = re.search(r"^(?:date created|date):[ \t]*[\"']?(\d{4}-\d{2}-\d{2})", frontmatter(text)[0], re.M)
    for found in (_ISO_DATE.search(name), _ISO_DATE.search(head.group(1)) if head else None):
        if found:
            try:
                return date(*(int(part) for part in found.groups()))
            except ValueError:
                pass
    return datetime.fromtimestamp(mtime).date()


def _in_folder(vault: Path, folder: str, voice: bool) -> Iterator[Note]:
    for path in sorted((vault / folder).rglob("*.md")):
        try:
            info = path.stat()
        except OSError:
            continue
        yield Note(path, path.relative_to(vault).as_posix(), voice, info.st_mtime, info.st_mtime_ns)


def notes_in_scope(config: Config) -> tuple[list[Note], list[Note]]:
    """(every note in scope with its paragraphs, the voice files among those with no turn of his): an AI's note gives none."""

    if config.vault is None:
        return [], []
    found: list[Note] = []
    skipped: list[Note] = []
    named = [(folder, False) for folder in config.folders] + [(folder, True) for folder in config.voice_folders]
    for folder, voice in named:
        for note in _in_folder(config.vault, folder, voice):
            # WHY the name first: it dates nearly every note without opening it, and the old ones are the many
            if _NAMED_DATE.search(note.path.name) or _ISO_DATE.search(note.path.name):
                if note_date(note.path.name, "", note.mtime) < config.start:
                    continue
            try:
                text = note.path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if note_date(note.path.name, text, note.mtime) < config.start or made_by_ai(text):
                continue
            if voice:
                his = voice_paragraphs(text, config.speakers)
                if his is None:
                    skipped.append(note)
                    continue
                note.paragraphs = his
            else:
                note.paragraphs = paragraphs(text)
            found.append(note)
    return found, skipped


def message_id(rel: str, text: str) -> str:
    return hashlib.sha256(f"{rel}\x1f{text}".encode("utf-8")).hexdigest()[:16]


def stamp(when: datetime, offset: int = 0) -> str:
    """UTC to the millisecond: a watermark must fall between two paragraphs seen in one pass."""

    moment = when.astimezone(timezone.utc) + timedelta(milliseconds=offset)
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def state_file(home: Path | None = None) -> Path:
    return (home or vt_home()) / "cursors" / NAME / "seen.json"


def read_seen(path: Path) -> dict:
    """``{note: {mtime_ns, seen: {message: at}}}``; a missing or broken file is an empty one (paragraphs are noticed again,
    and mine.py files nothing twice)."""

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def poll(config: Config, now: datetime, path: Path | None = None) -> int:
    """Notice what is new in the notes that changed. Returns the paragraphs noticed. See the module's docstring: this is the
    only writer of the state, and it writes only there."""

    path = path or state_file()
    seen = read_seen(path)
    noticed = 0
    changed = False
    for note in notes_in_scope(config)[0]:
        entry = seen.setdefault(note.rel, {"mtime_ns": None, "seen": {}})
        if entry.get("mtime_ns") == note.mtime_ns:
            continue
        for paragraph in note.paragraphs:
            message = message_id(note.rel, paragraph.text)
            if message not in entry["seen"]:
                entry["seen"][message] = stamp(now, noticed)
                noticed += 1
        entry["mtime_ns"] = note.mtime_ns
        changed = True
    if changed:
        write_atomic(path, json.dumps(seen, indent=1, sort_keys=True) + "\n")
    return noticed


def link_to(rel: str, heading: str | None) -> str:
    """``[[note#heading]]``, the heading as Obsidian writes one in a link (the characters a link can't hold become a space)."""

    target = rel[:-3] if rel.endswith(".md") else rel
    clean = " ".join(_LINK_SYNTAX.sub(" ", heading or "").split())
    return f"[[{target}#{clean}]]" if clean else f"[[{target}]]"


def said(config: Config, since: datetime, until: datetime, limit: int | None = None, path: Path | None = None) -> list[dict]:
    """Every paragraph first seen in the window, oldest ``limit`` when given (see the module's docstring), oldest first."""

    seen = read_seen(path or state_file())
    out: list[dict] = []
    for note in notes_in_scope(config)[0]:
        known = (seen.get(note.rel) or {}).get("seen") or {}
        mtime = datetime.fromtimestamp(note.mtime, timezone.utc)
        for index, paragraph in enumerate(note.paragraphs):
            message = message_id(note.rel, paragraph.text)
            at = known.get(message) or stamp(mtime, index)
            if since < parse_ts(at) <= until:
                out.append({"session": f"{NAME}:{note.rel[:-3]}"[:200], "message": message, "at": at, "cwd": None, "branch": None,
                            "title": note.path.stem, "ref": link_to(note.rel, paragraph.heading), "text": paragraph.text, "images": []})
    out.sort(key=lambda m: (parse_ts(m["at"]), m["message"]))
    return out[:limit] if limit else out


__all__ = ["Config", "Note", "Paragraph", "classify", "frontmatter", "link_to", "made_by_ai", "message_id", "note_date", "notes_in_scope",
           "paragraphs", "poll", "read_config", "read_seen", "said", "state_file", "stamp", "voice_paragraphs"]
