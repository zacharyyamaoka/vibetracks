"""A folder of decision records (``NNNN-slug.md``: PEPs, ADRs) read as rows, for the History tab (docs/peps/0014).

This module reads only the records folder; the tab also holds a track's memory lines and reports (state.py, history.js).

    read_records(folder, track) -> [row, ...]      one row per ``NNNN*.md`` file, in file-name order

A row: ``id`` (``<track>:<ref>``), ``kind`` ("record"), ``ref`` (the file name before its first ``-``), ``title`` (the
H1 without its leading id and separator), ``date``, ``status`` (the Status line's first word), ``status_text`` (the
rest of that line as written), ``track``, ``builds_on``, ``amends``, ``supersedes``, ``depends_on`` (the three, deduped
in that order), ``superseded_by`` (the inverse of ``supersedes``), ``relations_text`` (the relation lines as written)
and ``source`` (the file's path).

Only the header is read: the text before the first ``## `` heading. A relation is a header line, a bullet or a ``>``
quote, whose bold label starts with ``Builds on``, ``Amends``, ``Supersedes`` or ``Superseded … by`` (the inverse: the
record it names supersedes this one); the indented sub-bullets under it belong to it.

WHY these rules (feedback_do_not_invent_undefined_relationships; tests/test_decisions_oracle.py, a hand-read oracle):
an edge exists only where a record's header states it. So an id is taken from the FIRST sentence of a relation line or
sub-bullet only (the sentences after it give context, and name other repos' records: 0013's "PEP 0004 there" is
data-ui's 0004, not this folder's), it must name a record in the same folder, it is never part of an ISO date, and a
record never depends on itself.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

#: A record's file: four digits first (``0011-file-contracts.md``, ``0011a-accounts.md``).
RECORD_FILE = re.compile(r"^\d{4}")
ISO_DAY = re.compile(r"(?<!\d)(\d{4}-\d{2}-\d{2})(?!\d)")
#: An id as a record names another: four digits and an optional letter (``0011``, ``0011b``), never inside a word.
REF = re.compile(r"(?<![A-Za-z0-9_])(\d{4}[a-z]?)(?![A-Za-z0-9_])")
#: The first sentence ends at a period followed by whitespace.
SENTENCE_END = re.compile(r"\.\s")
LABEL = re.compile(r"^\*\*(.+?)\*\*:?\s*(.*)$", re.S)
STATUS = re.compile(r"^\s*(?:[-*>]\s*)?\*\*Status:?\*\*:?\s*(.*)$")
DATE = re.compile(r"^\s*(?:[-*>]\s*)?\*\*Date:?\*\*")
BULLET = re.compile(r"^([-*])\s+(.*)$")
SUB_BULLET = re.compile(r"^\s+[-*]\s+(.*)$")
#: The H1's leading id and its separator: "0005 — ", "0001 · ", "0011a — ", "PEP 0014: ".
TITLE_ID = r"^(?:PEP\s+)?{ref}\s*(?:·|—|–|:|-)\s*"
KINDS = ("builds_on", "amends", "supersedes")


def _kind_of(label: str) -> tuple[str, bool] | None:
    """A bold label's relation: ``(kind, inverse)``, or None for any other label (Status, Source, Evidence, …)."""

    text = label.strip()
    if text.startswith("Builds on"):
        return "builds_on", False
    if text.startswith("Amends"):
        return "amends", False
    if text.startswith("Supersedes"):
        return "supersedes", False
    # "Superseded 2026-10-25 by …", the "by" inside the bold or after it: the record it names supersedes this one
    if text.startswith("Superseded"):
        return "supersedes", True
    return None


def _items(header: str) -> list[dict[str, Any]]:
    """The header's top-level items: a bullet with its continuation lines and sub-bullets, or one ``>`` quote block.
    Each is ``{"text", "subs": [text, ...], "raw": [lines]}``; continuation lines are joined with a space."""

    items: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for line in header.split("\n"):
        if not line.strip():
            current = None
            continue
        if line.startswith(">"):
            body = line[1:].strip()
            if current is None or current["quote"] is False:
                current = {"text": body, "subs": [], "raw": [line], "quote": True}
                items.append(current)
            else:
                current["text"] += " " + body
                current["raw"].append(line)
            continue
        bullet = BULLET.match(line)
        if bullet:
            current = {"text": bullet.group(2).strip(), "subs": [], "raw": [line], "quote": False}
            items.append(current)
            continue
        if current is None or current["quote"]:
            current = None
            continue
        sub = SUB_BULLET.match(line)
        current["raw"].append(line)
        if sub:
            current["subs"].append(sub.group(1).strip())
        elif current["subs"]:
            current["subs"][-1] += " " + line.strip()
        else:
            current["text"] += " " + line.strip()
    return items


def _first_sentence(text: str) -> str:
    end = SENTENCE_END.search(text)
    return text[:end.start() + 1] if end else text


def _ids(text: str, known: set[str], own: str) -> list[str]:
    """The refs the first sentence of ``text`` names, in order: records of this folder only, never a date's digits,
    never the record itself."""

    # WHY first sentence only: the sentences after it give context and may name another repo's records (0013)
    sentence = ISO_DAY.sub(" ", _first_sentence(text))
    out: list[str] = []
    for ref in REF.findall(sentence):
        if ref in known and ref != own and ref not in out:
            out.append(ref)
    return out


def _title(header: str, ref: str) -> str | None:
    for line in header.split("\n"):
        if line.startswith("# "):
            text = line[2:].strip()
            return re.sub(TITLE_ID.format(ref=re.escape(ref)), "", text, count=1) or text
    return None


def _first_day(line: str | None) -> str | None:
    hit = ISO_DAY.search(line or "")
    return hit.group(1) if hit else None


def read_records(folder: Path, track: str, *, source_prefix: str | None = None) -> list[dict[str, Any]]:
    """One row per ``NNNN*.md`` record in ``folder``, file-name order (the module's docstring has the rules).
    ``source_prefix``, when given, replaces the folder in each row's ``source`` (``<repo>/<path>``, so a bundle never
    holds this machine's absolute path)."""

    files = sorted(p for p in Path(folder).iterdir() if p.is_file() and p.suffix == ".md" and RECORD_FILE.match(p.name))
    parsed = []
    for path in files:
        ref = path.stem.split("-", 1)[0]
        header = path.read_text(encoding="utf-8").split("\n## ", 1)[0]
        parsed.append((path, ref, header))
    known = {ref for _p, ref, _h in parsed}

    rows: dict[str, dict[str, Any]] = {}
    inverse: list[tuple[str, str]] = []   # (the record that supersedes, the one it supersedes), as the later one says
    for path, ref, header in parsed:
        lines = header.split("\n")
        status_line = next((m.group(1).strip() for m in map(STATUS.match, lines) if m), None)
        date_line = next((line for line in lines if DATE.match(line)), None)
        status = None
        if status_line:
            status = re.sub(r"[^\w-]+$", "", status_line.split(None, 1)[0]).lower() or None
        rel: dict[str, list[str]] = {kind: [] for kind in KINDS}
        raw: list[str] = []
        for item in _items(header):
            label = LABEL.match(item["text"])
            found = _kind_of(label.group(1)) if label else None
            if found is None:
                continue
            kind, backwards = found
            raw.extend(item["raw"])
            named = []
            for text in [item["text"], *item["subs"]]:
                named += [r for r in _ids(text, known, ref) if r not in named]
            if backwards:
                inverse.extend((other, ref) for other in named)
            else:
                rel[kind] += [r for r in named if r not in rel[kind]]
        source = f"{source_prefix}/{path.name}" if source_prefix else str(path)
        rows[ref] = {"id": f"{track}:{ref}", "kind": "record", "ref": ref, "title": _title(header, ref),
                     "date": _first_day(date_line) or _first_day(status_line), "status": status,
                     "status_text": status_line, "track": track, **rel, "depends_on": [], "superseded_by": [],
                     "relations_text": "\n".join(raw) or None, "source": source}
    for newer, older in inverse:
        if older not in rows[newer]["supersedes"]:
            rows[newer]["supersedes"].append(older)
    for ref, row in rows.items():
        for older in row["supersedes"]:
            rows[older]["superseded_by"].append(ref)
    out = []
    for row in rows.values():
        for kind in (*KINDS, "superseded_by"):
            row[kind] = [f"{track}:{r}" for r in row[kind]]
        row["depends_on"] = list(dict.fromkeys(row["builds_on"] + row["amends"] + row["supersedes"]))
        out.append(row)
    return out
