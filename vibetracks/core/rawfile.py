"""The raw file (PEP 0020): one plain table per track that a person edits with no tool, and that everything else reads.

WHY (Zach, 2026-10-30): "Principle #1 please ensure that as a human I can do everything that AI can do, and that the AI
can do everything the human can do. that means like I do get full control of the file... In that sense like I like excel
how raw bones it is but then also I can be as hands off as I want."

    <space>/feedback/<track>.csv      every row of the track's Feedback tab
    <space>/spec/<track>.csv          every spec item of the track

**The file is the face, the records are the journal.** Each machine keeps its own copy of the file at its own root and
writes it; ``vt-record/1`` lines stay what syncs (PEP 0011's one writer per file, PEP 0011b). So a hand edit on any
machine becomes records, latest wins field by field as every other edit does, and every machine's file shows the
result. WHY not the file as the source of truth: two machines editing one synced file is the conflict records exist to
avoid, and folder-sync gives each machine its own folder precisely so that never happens. PEP 0020 scores the options.

**A tick** does two things around ``vt state``:

- :func:`absorb`, before ingest: it reads each file, and each cell that changed becomes a record (``by.via: file``); a
  row with no id is a new row; a row gone from the file is withdrawn.
- :func:`project`, after state: it writes the file from the bundle, only when the file has nothing unread and nothing
  wrong, keeping the person's row order and their own columns.

**How a hand edit is told from a stale copy, with no hidden state.** The last column, ``rev``, is a fingerprint of the
row's cells as last written. A row whose cells still match its ``rev`` was not touched here, however old it is, so a
stale copy never reverts anything; a row that differs was edited. An edited row whose ``rev`` is not the row as it is
now changed somewhere else meanwhile: it is reported and held, never merged by guess (clear its ``rev`` cell to apply
it anyway). This is ``vt set``'s ``base`` fence, per row. The header cell ``rev <stamp>`` fingerprints the ids the file
was written with: a row missing from a file whose stamp is current was deleted on purpose; from a stale copy it was
never seen, and it simply comes back.

**Nothing is lost.** A bad edit is a problem naming the line (:func:`report`, shown on the page and in ``state.json``),
the file stays exactly as the person left it, and the last good rows stay in the records. A deleted row is withdrawn,
never erased; a producer's row comes back (the producer owns it); many rows gone at once is held as a mistake.

Time: a record's ``ts`` is when vt saw the edit. File times are only the trigger to look again, as in PEP 0017.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from . import viewfiles

BOM = "﻿"
REV = "rev"
#: Several rows gone at once from a current file is held as a mistake past this many, or past half of the rows.
GONE_HELD = 3
#: What a spreadsheet leaves beside a file it holds open (LibreOffice, Excel). WHY it matters: an open spreadsheet never
#: sees vt's ids, so a new row is left until it closes, and the file is not rewritten under it.
LOCKS = (".~lock.{name}#", "~${name}")
POLARITY_WORDS = {"positive": "positive", "pos": "positive", "+": "positive", "good": "positive",
                  "negative": "negative", "neg": "negative", "-": "negative", "−": "negative", "bad": "negative", "": ""}


@dataclass(frozen=True)
class Table:
    name: str
    columns: tuple[str, ...]
    computed: frozenset[str]
    #: A blank cell here means the default, never "empty it": a row typed by hand leaves these out
    defaulted: frozenset[str] = frozenset()

    @property
    def editable(self) -> tuple[str, ...]:
        return tuple(c for c in self.columns if c not in self.computed and c != "id")

    def header(self, ids: Iterable[str]) -> list[str]:
        return [*self.columns, f"{REV} {stamp_of(ids)}"]


FEEDBACK = Table("feedback", ("id", "polarity", "observed", "observed_media", "desired", "desired_media", "repeat_of",
                              "conflicts", "became", "link", "filed", "status"), frozenset(("filed", "status")), frozenset(("polarity",)))
SPEC = Table("spec", ("id", "verb", "statement", "verify", "status", "feature", "description", "tests", "kpi", "sources",
                      "repeat_of", "conflicts", "result", "why"), frozenset(("result", "why")), frozenset(("status", "verb", "verify")))
TABLES = (FEEDBACK, SPEC)


def path_of(space_root: Path, table: Table, track: str) -> Path:
    return Path(space_root) / table.name / f"{track}.csv"


def rev_of(table: Table, cells: Mapping[str, str]) -> str:
    """The row's fingerprint: its editable cells, in column order."""

    body = "\x1f".join(cells.get(c, "") for c in table.editable)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:8]


def stamp_of(ids: Iterable[str]) -> str:
    """The fingerprint of which rows a file holds."""

    return hashlib.sha256("\x1f".join(sorted(ids)).encode("utf-8")).hexdigest()[:8]


# ---------------------------------------------------------------- reading a file


@dataclass
class Row:
    line: int
    cells: dict[str, str]
    rev: str
    extra: dict[str, str]
    width: int
    first_column_is_id: bool = True


@dataclass
class Parsed:
    rows: list[Row] = field(default_factory=list)
    stamp: str | None = None
    extra_columns: list[str] = field(default_factory=list)
    #: (line, what): the file as a whole can't be read, so nothing in it is taken
    broken: list[tuple[int, str]] = field(default_factory=list)
    has_rev_column: bool = False
    width: int = 0


def _bad_quote_line(text: str, delimiter: str) -> int | None:
    """The line a person's quote went wrong on: where a quoted cell opened and either never closed, or closed with more
    text after it (it ran on to the next row's quote). None when the quotes are fine. A quote opens a cell only at the
    cell's start, as csv reads it, so a quote in the middle of a word is plain text."""

    line, opened, quoted, at_start = 1, 1, False, True
    index, size = 0, len(text)
    while index < size:
        char = text[index]
        if quoted:
            if char == '"':
                if index + 1 < size and text[index + 1] == '"':
                    index += 1
                else:
                    quoted = False
                    if index + 1 < size and text[index + 1] not in (delimiter, "\n", "\r"):
                        return opened
            elif char == "\n":
                line += 1
        elif char == '"' and at_start:
            quoted, opened = True, line
        elif char == "\n":
            line += 1
        at_start = not quoted and char in (delimiter, "\n", "\r")
        index += 1
    return opened if quoted else None


def parse(raw: bytes, table: Table) -> Parsed:
    """The file's rows, or what stops it being read, naming the line. Accepts what a spreadsheet saves: a BOM or none,
    LF or CRLF, comma, semicolon or tab, cells in any column order."""

    out = Parsed()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        out.broken.append((raw[:exc.start].count(b"\n") + 1, "this line is not UTF-8: save the file as CSV UTF-8"))
        return out
    first = text.split("\n", 1)[0]
    delimiter = next((d for d in (",", ";", "\t") if "id" in [c.strip().strip('"').lower() for c in first.split(d)]), ",")
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    try:
        header = next(reader, None)
    except csv.Error as exc:
        out.broken.append((1, f"the header can't be read: {exc}"))
        return out
    names = [cell.strip().lower() for cell in header or []]
    if "id" not in names:
        out.broken.append((1, f"the first line must be the header, with an id column ({', '.join(table.columns)})"))
        return out
    known = set(table.columns)
    rev_at = next((i for i, n in enumerate(names) if n == REV or n.startswith(f"{REV} ")), None)
    if rev_at is not None:
        out.has_rev_column = True
        parts = names[rev_at].split()
        out.stamp = parts[1] if len(parts) == 2 else None
    out.extra_columns = [header[i].strip() for i, n in enumerate(names) if n not in known and i != rev_at and n]
    out.width = len(names)
    seen_line = reader.line_num
    try:
        for cells in reader:
            line = seen_line + 1
            seen_line = reader.line_num
            if not any(c.strip() for c in cells):
                continue
            row: dict[str, str] = {}
            extra: dict[str, str] = {}
            for index, value in enumerate(cells[:len(names)]):
                value = value.replace("\r\n", "\n")
                name = names[index]
                if index == rev_at:
                    continue
                if name in known:
                    row[name] = value
                elif name:
                    extra[header[index].strip()] = value
            rev = cells[rev_at].strip() if rev_at is not None and rev_at < len(cells) else ""
            out.rows.append(Row(line, row, rev, extra, len(cells), names[0] == "id"))
    except csv.Error as exc:
        out.rows = []
        where = _bad_quote_line(text, delimiter)
        if where is not None:
            out.broken.append((where, 'a cell opens a double quote here and never closes it: add the closing ", and '
                                      'double any " inside a quoted cell'))
        else:
            out.broken.append((reader.line_num, f"this line can't be read: {exc}"))
    return out


# ---------------------------------------------------------------- comparing a file with the rows


@dataclass
class Edit:
    line: int
    id: str
    changed: dict[str, str]


@dataclass
class Diff:
    edits: list[Edit] = field(default_factory=list)
    new: list[Row] = field(default_factory=list)
    gone: list[str] = field(default_factory=list)
    problems: list[tuple[int, str]] = field(default_factory=list)

    @property
    def quiet(self) -> bool:
        return not (self.edits or self.new or self.gone or self.problems)


def compare(table: Table, parsed: Parsed, current: Mapping[str, Mapping[str, str]], deletable: Iterable[str] = (),
            own_last: Callable[[str], bool] = lambda rid: False, check: Callable[[Row, str | None], str | None] | None = None,
            withdrawn: Iterable[str] = ()) -> Diff:
    """What the file says that the rows do not: edits, new rows, rows gone, and what is wrong with it.

    ``current`` is ``{id: cells}``, ``deletable`` the ids a line's removal may withdraw, ``own_last(id)`` whether this
    host's own file edit was the row's latest change (so an old ``rev`` in a copy held open is not a conflict), ``check``
    validates a row's values and ``withdrawn`` the ids taken off the list since the file was written."""

    out = Diff()
    if parsed.broken:
        out.problems = list(parsed.broken)
        return out
    gone_ok = set(deletable)
    seen: dict[str, int] = {}
    for row in parsed.rows:
        rid = row.cells.get("id", "").strip()
        if rid in seen:
            out.problems.append((row.line, f"id {rid} is already on line {seen[rid]}: clear this one to file it as a new row"))
            continue
        if not rid:
            why = check(row, None) if check else None
            if why:
                out.problems.append((row.line, why))
            else:
                out.new.append(row)
            continue
        seen[rid] = row.line
        have = current.get(rid)
        if have is None:
            if rid in set(withdrawn) and row.rev == rev_of(table, row.cells):
                continue                            # withdrawn elsewhere since this copy: it leaves the file on the next write
            out.problems.append((row.line, f"no row {rid} on this track: clear its id to file it as a new row"))
            continue
        # WHY no problem for a short row: a cell it does not hold is simply not an edit (a person types only what they mean)
        if row.width > parsed.width:
            out.problems.append((row.line, f"this row has {row.width} cells and the header has {parsed.width}: a comma "
                                           "inside a cell needs the cell in double quotes"))
            continue
        mine = rev_of(table, {**have, **row.cells})
        now = rev_of(table, have)
        if mine == row.rev or mine == now:
            continue                                # untouched here, or already what the rows say
        if row.rev and row.rev != now and not own_last(rid):
            out.problems.append((row.line, f"{rid} changed somewhere else after this copy was made. Yours is kept here "
                                           "and not applied: clear its rev cell to apply it, or copy your words over"))
            continue
        why = check(row, rid) if check else None
        if why:
            out.problems.append((row.line, why))
            continue
        changed = {c: row.cells[c] for c in table.editable if c in row.cells and row.cells[c] != have.get(c, "")
                   and (row.cells[c].strip() or c not in table.defaulted)}
        if changed:
            out.edits.append(Edit(row.line, rid, changed))
    if parsed.has_rev_column and parsed.stamp == stamp_of(current):
        missing = sorted(gone_ok & (set(current) - set(seen)))
        if len(missing) >= GONE_HELD and len(missing) * 2 > len(current):
            out.problems.append((1, f"{len(missing)} of {len(current)} rows are gone from the file: nothing was withdrawn. "
                                    "Undo it, or withdraw them a few at a time"))
        else:
            out.gone = missing
    return out


def render(table: Table, current: Mapping[str, Mapping[str, str]], parsed: Parsed | None = None) -> bytes:
    """The file for ``current``: a person's order and their own columns kept, a new row last."""

    extra_columns = parsed.extra_columns if parsed else []
    extras = {r.cells.get("id", ""): r.extra for r in parsed.rows} if parsed else {}
    order = [r.cells.get("id", "") for r in parsed.rows if r.cells.get("id", "") in current] if parsed else []
    order += [rid for rid in current if rid not in set(order)]
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow([*table.columns, *extra_columns, f"{REV} {stamp_of(current)}"])
    for rid in order:
        cells = current[rid]
        writer.writerow([*(cells.get(c, "") for c in table.columns), *(extras.get(rid, {}).get(c, "") for c in extra_columns),
                         rev_of(table, cells)])
    return (BOM + buffer.getvalue()).encode("utf-8")


# ---------------------------------------------------------------- cells from the bundle


def names(media: Iterable[Any]) -> str:
    return " ".join(m["name"] if isinstance(m, dict) else str(m) for m in media or [])


def link_cell(link: Any) -> str:
    return str(link.get("ref") or link.get("url") or "") if isinstance(link, dict) else ""


def feedback_cells(item: Mapping[str, Any]) -> dict[str, str]:
    """One row as the file shows it: what the page shows, cell for cell. A producer's row with no observed says what it
    saw in its title, as on the page."""

    observed = item.get("observed")
    if not isinstance(observed, str):
        observed = "" if item.get("filed_as") == "person" else str(item.get("title") or "")
    became = item.get("became") if isinstance(item.get("became"), dict) else {}
    proof, work = (item.get("proof") or {}).get("state", ""), (item.get("work") or {}).get("state", "")
    return {"id": item["id"], "polarity": item.get("polarity") or "negative", "observed": observed,
            "observed_media": names(item.get("observed_media")), "desired": str(item.get("desired") or ""),
            "desired_media": names(item.get("desired_media")), "repeat_of": str(item.get("repeat_of") or ""),
            "conflicts": " ".join(sorted(c["id"] for c in item.get("conflicts") or [])),
            "became": str(became.get("id") or ""), "link": link_cell(item.get("link")), "filed": str(item.get("reported") or ""),
            "status": f"{proof} · {work}"}


def source_cell(source: Mapping[str, Any]) -> str:
    """A spec source as ``vt spec --source`` takes it, so a cell reads and types the same way."""

    kind = source.get("kind")
    return f"quote:{source.get('text')}" if kind == "quote" else f"{kind}:{source.get('ref')}"


def kpi_cell(kpi: Any) -> str:
    """A spec item's KPI as ``vt spec --kpi`` takes it."""

    if not isinstance(kpi, dict) or not kpi.get("id"):
        return ""
    op = kpi.get("op")
    if op == "between":
        return f"{kpi['id']} between {kpi.get('low')} {kpi.get('high')}"
    if op in ("minimize", "maximize"):
        return f"{kpi['id']} {op}"
    return f"{kpi['id']} {op} {kpi.get('value')}"


def spec_cells(item: Mapping[str, Any]) -> dict[str, str]:
    tests = [t.get("id") if isinstance(t, dict) else t for t in item.get("tests") or [] if not isinstance(t, dict) or t.get("from") != "marker"]
    sources = [s for s in item.get("sources") or [] if not s.get("auto")]
    return {"id": item["id"], "verb": item.get("verb", ""), "statement": item.get("statement", ""),
            "verify": item.get("verify", ""), "status": item.get("status", ""), "feature": str(item.get("feature") or ""),
            "description": str(item.get("description") or ""), "tests": " ".join(str(t) for t in tests),
            "kpi": kpi_cell(item.get("kpi")), "sources": "\n".join(source_cell(s) for s in sources),
            "repeat_of": str(item.get("repeat_of") or ""), "conflicts": " ".join(sorted(c["id"] for c in item.get("conflicts") or [])),
            "result": str(item.get("result") or ""), "why": str(item.get("why") or "")}


def current_of(table: Table, track: str, state: Mapping[str, Any], doc: Mapping[str, Any]) -> dict[str, dict[str, str]]:
    """``{id: cells}`` for one track from the bundle, filed order first (a new row lands last)."""

    if table is FEEDBACK:
        rows = [x for x in (state.get("issues") or {}).get("items") or [] if x.get("track") == track]
        rows.sort(key=lambda x: (str(x.get("reported")), x["id"]))
        return {x["id"]: feedback_cells(x) for x in rows}
    return {x["id"]: spec_cells(x) for x in doc.get("spec_items") or []}


# ---------------------------------------------------------------- values


def media_tokens(cell: str) -> list[str]:
    """The names or paths in a media cell: one per line, or several names on a line."""

    from . import attachments  # noqa: PLC0415

    out: list[str] = []
    for line in cell.splitlines():
        words = line.split()
        if words and all(attachments.NAME.match(w) for w in words):
            out += words
        elif line.strip():
            out.append(line.strip())
    return out


def _check_marks(cells: Mapping[str, str], current: Mapping[str, Any], others: Iterable[str]) -> str | None:
    """A repeat or a conflict names what is on this track: a typo here would otherwise vanish on the next write."""

    known = set(current) | set(others)
    for word in [(cells.get("repeat_of") or "").strip(), *(cells.get("conflicts") or "").split()]:
        if word and word not in known:
            return f"no row or spec item {word} on this track"
    return None


def _check_feedback(row: Row, rid: str | None, current: Mapping[str, Mapping[str, str]], folder: Path,
                    others: Iterable[str] = ()) -> str | None:
    """What is wrong with a feedback row's values, or None."""

    from . import attachments  # noqa: PLC0415
    from .spec_items import SPEC_ID  # noqa: PLC0415

    cells = {**(current.get(rid) or {} if rid else {}), **row.cells}
    bad = _check_marks(cells, current, others)
    if bad:
        return bad
    if cells.get("polarity", "").strip().lower() not in POLARITY_WORDS:
        return f"polarity {cells['polarity']!r} is not positive or negative"
    says = any((cells.get(c) or "").strip() for c in ("observed", "desired", "observed_media", "desired_media"))
    if not says:
        return ("this row says nothing: put something in observed or desired" if rid is None
                else "this row would say nothing: to take it off the list, delete its line")
    for name in ("observed", "desired"):
        if len(cells.get(name) or "") > 2000:
            return f"{name} holds {len(cells[name])} characters; a box holds at most 2000"
    for name in ("observed_media", "desired_media"):
        for token in media_tokens(cells.get(name) or ""):
            if attachments.NAME.match(token):
                continue
            path = Path(token).expanduser()
            path = path if path.is_absolute() else folder / path
            if not path.is_file():
                return f"{name}: no attachment or file {token!r}"
            with open(path, "rb") as stream:
                if attachments.sniff(stream.read(attachments.SNIFF_BYTES)) is None:
                    return f"{name}: {token!r} is not an image or a video"
    if (cells.get("became") or "") and not SPEC_ID.match(cells["became"].strip()):
        return f"became {cells['became']!r} is not a spec item's id"
    return None


def _check_spec(row: Row, rid: str | None, items: Mapping[str, Any], track: str, others: Iterable[str] = ()) -> str | None:
    from . import records  # noqa: PLC0415

    bad = _check_marks(row.cells, items, others)
    if bad:
        return bad
    try:
        records.spec_plan(track, "edit" if rid else "add", spec_inputs(row.cells, rid), items, by_id=rid)
    except records.VerbError as exc:
        return str(exc)
    return None


def spec_inputs(cells: Mapping[str, str], rid: str | None) -> dict[str, Any]:
    """A spec row's cells as ``records.spec_plan`` takes them: what ``vt spec`` would be told."""

    from . import records  # noqa: PLC0415

    out: dict[str, Any] = {}
    for name in ("statement", "description", "feature", "verify"):
        if name in cells and (cells[name] or rid is not None):
            out[name] = cells[name]
    if cells.get("verb"):
        out["verb"] = cells["verb"].strip().lower()
    if "tests" in cells:
        out["tests"] = cells["tests"].split()
    if "kpi" in cells and cells["kpi"].strip():
        out["kpi"] = records.parse_kpi(cells["kpi"])
    if "sources" in cells:
        out["sources"] = [records.parse_source(line.strip()) for line in cells["sources"].splitlines() if line.strip()]
    if cells.get("status", "").strip():
        out["status"] = cells["status"].strip().lower()
    return out


# ---------------------------------------------------------------- reporting (vt state, pure)


def report(space: str, space_root: Path, table: Table, track: str, current: Mapping[str, Mapping[str, str]],
           deletable: Iterable[str], own_last: Callable[[str], bool], items: Mapping[str, Any] | None = None,
           withdrawn: Iterable[str] = (), others: Iterable[str] = ()) -> dict[str, Any] | None:
    """What the bundle says of one raw file: where it is and what is wrong with it; None with no file yet. WHY in the
    pure pass: a problem is computed from files like everything else, so it shows wherever state does."""

    path = path_of(space_root, table, track)
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    out: dict[str, Any] = {"ref": f"f/{space}/self/{table.name}/{track}.csv", "path": str(path)}
    diff = compare(table, parse(raw, table), current, deletable, own_last,
                   _checker(table, track, current, path.parent, items, others), withdrawn)
    if diff.problems:
        out["problems"] = [{"line": line, "what": what} for line, what in diff.problems]
    return out


def _checker(table: Table, track: str, current: Mapping[str, Mapping[str, str]], folder: Path,
             items: Mapping[str, Any] | None, others: Iterable[str]) -> Callable[[Row, str | None], str | None]:
    if table is FEEDBACK:
        return lambda row, rid: _check_feedback(row, rid, current, folder, others)
    return lambda row, rid: _check_spec(row, rid, items or {}, track, others)


def last_by_file(records: Iterable[Mapping[str, Any]], host: str | None) -> set[tuple[str | None, str]]:
    """``(track, id)`` of each row or spec item whose latest record is this host's own file edit."""

    latest: dict[tuple[str | None, str], Mapping[str, Any]] = {}
    for record in records:
        if record.get("type") in ("feedback", "spec"):
            target = (record.get("target") or {}).get("id")
            if isinstance(target, str):
                latest[(record.get("track"), target)] = record
    return {key for key, r in latest.items() if r.get("host") == host and (r.get("by") or {}).get("via") == "file"}


# ---------------------------------------------------------------- the tick: absorb, project


#: This process's last look at each file; a file that has not changed since is not read again.
_seen: dict[str, tuple[int, int]] = {}
#: The look at each file whose every edit has been said. A cell can still differ from the rows after that: its ids in another
#: order, a repeat of the group's later row, a KPI spaced differently. Such a cell is only tidied by the next write.
_said: dict[str, tuple[int, int]] = {}
#: What this process itself wrote last, so the watcher (PEP 0017) is not woken by vt's own write.
_own: dict[str, tuple[int, int, int]] = {}


def is_own(path: str, seen: tuple[int, int, int] | None) -> bool:
    """Whether a change the watcher saw is the file this process just wrote."""

    return seen is not None and _own.get(path) == seen


def held_open(path: Path) -> bool:
    """A spreadsheet has the file open: it left its lock file beside it."""

    return any((path.parent / pattern.format(name=path.name)).exists() for pattern in LOCKS)


def _bundle(config: Any) -> tuple[dict | None, Path]:
    from . import config as cfg  # noqa: PLC0415

    root = cfg.local_dir() / "bundle"
    try:
        return json.loads((root / "state.json").read_text(encoding="utf-8")), root
    except (OSError, ValueError):
        return None, root


def _doc(root: Path, track: str) -> dict:
    try:
        return json.loads((root / "tracks" / f"{track}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write(path: Path, data: bytes) -> bool:
    """Atomically; False while something holds the file (Windows: Excel locks it). It is tried again next pass."""

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.")
    except OSError:
        return False
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
        if path.exists():
            os.chmod(temp, os.stat(path).st_mode & 0o777)
        else:
            os.chmod(temp, 0o644)
        os.replace(temp, path)
    except OSError:
        try:
            os.unlink(temp)
        except OSError:
            pass
        return False
    info = os.stat(path)
    _own[str(path)] = (info.st_size, info.st_mtime_ns, info.st_ino)
    _seen[str(path)] = (info.st_size, info.st_mtime_ns)
    return True


def _spaces(config: Any) -> dict[str, Path]:
    return {space.name: space.path for space in config.spaces.values()}


def absorb(config: Any, now: datetime | None = None) -> dict[str, Any]:
    """Each hand edit since the last look becomes records. Under the ingest lock, so two running vt serves (Stable and
    Preview) never both take one edit, and read with the spool, so the one that comes second sees what the first said."""

    from . import ingest  # noqa: PLC0415
    from . import config as cfg  # noqa: PLC0415

    now = now or datetime.now(timezone.utc)
    state, root = _bundle(config)
    if state is None:
        return {"said": 0}
    roots = _spaces(config)
    work = []
    for summary in state.get("tracks") or []:
        space_root = roots.get(summary.get("space"))
        if space_root is None:
            continue
        for table in TABLES:
            path = path_of(space_root, table, summary["id"])
            try:
                info = os.stat(path)
            except OSError:
                continue
            if _seen.get(str(path)) != (info.st_size, info.st_mtime_ns):
                work.append((summary["id"], table, path, (info.st_size, info.st_mtime_ns)))
    if not work:
        return {"said": 0}
    said = 0
    failed: list[str] = []
    try:
        with ingest.ingest_lock(cfg.local_dir()):
            for track, table, path, look in work:
                try:
                    count, settled, clean = _absorb_file(config, state, root, track, table, path, now)
                except Exception as exc:  # noqa: BLE001 - one file never holds back another, or the pass
                    failed.append(f"{path.name}: {type(exc).__name__}: {exc}")
                    continue
                said += count
                if settled:
                    _seen[str(path)] = look
                if clean:
                    _said[str(path)] = look
    except ingest.Busy:
        return {"said": said, "busy": True}
    return {"said": said, **({"failed": failed} if failed else {})}


def _absorb_file(config: Any, state: Mapping[str, Any], root: Path, track: str, table: Table, path: Path,
                 now: datetime) -> tuple[int, bool, bool]:
    """(records said, whether the file needs no further look until it changes, whether all it says has been said)."""

    from . import issues, spec_items  # noqa: PLC0415
    from . import config as cfg  # noqa: PLC0415
    from . import records as rec  # noqa: PLC0415

    try:
        raw = path.read_bytes()
    except OSError:
        return 0, False, False
    parsed = parse(raw, table)
    space_root = path.parents[1]
    _stored_media(table, parsed, space_root, path.parent)
    doc = _doc(root, track)
    current = current_of(table, track, state, doc)
    first = compare(table, parsed, current, current)
    if parsed.broken:
        return 0, True, False
    if first.quiet:
        return 0, True, True
    said = rec.read_records(config)
    lines = [s.line for s in said.records]
    mine, overrides = issues.fold_feedback(lines)
    items, _ = spec_items.fold(lines)
    current = _overlaid(table, track, current, mine, overrides, items)
    own = last_by_file(lines, cfg.this_host_or_none())
    person = {rid for (t, rid), row in mine.items() if t == track and row.fields.get("withdrawn") is not True}
    gone_ok = (person & set(current)) if table is FEEDBACK else set(current)
    withdrawn = {rid for (t, rid), row in mine.items() if t == track and row.fields.get("withdrawn") is True} \
        if table is FEEDBACK else {rid for (t, rid), item in items.items() if t == track and item.fields.get("withdrawn") is True}
    known = {rid: item for (t, rid), item in items.items() if t == track}
    others = current_of(SPEC if table is FEEDBACK else FEEDBACK, track, state, doc)
    diff = compare(table, parsed, current, gone_ok, lambda rid: (track, rid) in own,
                   _checker(table, track, current, path.parent, known, others), withdrawn)
    by = rec.stamp(config, None, "file")
    count = 0
    held = held_open(path)
    deferred = bool(held and diff.new)
    for edit in diff.edits:
        for line in _edit_lines(table, track, edit.id, edit.changed, current, by, person, space_root, path.parent,
                                lines, known):
            rec.say(line, now=now)
            count += 1
    if not held:
        filled: dict[int, str] = {}
        for row in diff.new:
            for line in _new_lines(table, track, row, by, space_root, path.parent, now, set(mine), known):
                rec.say(line, now=now)
                count += 1
                if line["type"] == table.name:
                    filled[row.line] = line["target"]["id"]
        if filled and next(iter(parsed.rows)).first_column_is_id:
            _fill_ids(path, raw, filled)
    for rid in diff.gone:
        rec.say(_gone_line(table, track, rid, by), now=now)
        count += 1
    return count, not deferred, not deferred and not diff.problems


def _overlaid(table: Table, track: str, current: dict[str, dict[str, str]], mine: Mapping, overrides: Mapping,
              items: Mapping) -> dict[str, dict[str, str]]:
    """``current`` with what the records say that the bundle does not yet: a second process, or a pass before state."""

    out = {rid: dict(cells) for rid, cells in current.items()}
    if table is FEEDBACK:
        for book in (mine, overrides):
            for (t, rid), row in book.items():
                if t != track:
                    continue
                if row.fields.get("withdrawn") is True:
                    out.pop(rid, None)
                    continue
                cells = out.setdefault(rid, {"id": rid, "polarity": "negative"})
                cells.update({k: row.fields[k] for k in ("polarity", "observed", "desired") if isinstance(row.fields.get(k), str)})
                for box in ("observed_media", "desired_media"):
                    if isinstance(row.fields.get(box), list):
                        cells[box] = names(row.fields[box])
                if "became" in row.fields:
                    cells["became"] = row.fields["became"] or ""
                if "link" in row.fields:
                    cells["link"] = link_cell(row.fields["link"])
        return out
    for (t, rid), item in items.items():
        if t != track or rid not in out:
            continue
        f = item.fields
        if f.get("withdrawn") is True:
            out.pop(rid, None)
            continue
        out[rid].update({k: f[k] for k in ("verb", "statement", "verify", "status", "description", "feature") if isinstance(f.get(k), str)})
    return out


def _media(cell: str, space_root: Path, folder: Path) -> list[str]:
    from . import attachments  # noqa: PLC0415

    out: list[str] = []
    for token in media_tokens(cell):
        if attachments.NAME.match(token):
            out.append(token)
            continue
        path = Path(token).expanduser()
        out.append(attachments.store_path(space_root, path if path.is_absolute() else folder / path))
    return list(dict.fromkeys(out))


def _stored_media(table: Table, parsed: Parsed, space_root: Path, folder: Path) -> None:
    """A file path typed into a media cell, stored once and replaced by the stored file's name: from here on the cell
    says what every other row says. WHY before comparing, on both sides of state: a path is never what the rows say."""

    if table is not FEEDBACK:
        return
    for row in parsed.rows:
        for name in ("observed_media", "desired_media"):
            cell = row.cells.get(name) or ""
            if cell.strip() and any(not _is_name(t) for t in media_tokens(cell)):
                try:
                    row.cells[name] = " ".join(_media(cell, space_root, folder))
                except (OSError, ValueError):
                    continue                        # the check names it


def _is_name(token: str) -> bool:
    from . import attachments  # noqa: PLC0415

    return bool(attachments.NAME.match(token))


def _fill_ids(path: Path, raw: bytes, filled: Mapping[int, str]) -> None:
    """A new row's id, written into its line at once: the first column of the line it was typed on. WHY at once, under the
    lock: until the file says it, the row reads as new; only the id is added, so the rest stays as the person left it."""

    bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    lines = text.split("\n")
    for line, rid in filled.items():
        lines[line - 1] = rid + lines[line - 1]
    _write(path, (("\ufeff" if bom else "") + "\n".join(lines)).encode("utf-8"))


def _relation_lines(track: str, rid: str, kind: str, have: set[str], want: set[str], by: dict) -> list[dict]:
    """The marks to say so that ``rid`` is joined to ``want``. A repeat already joined through its group says nothing new."""

    lines = []
    for other in sorted(want - have):
        lines.append({"type": "relation", "track": track, "by": by, "kind": kind, "a": rid, "b": other})
    for other in sorted(have - want):
        lines.append({"type": "relation", "track": track, "by": by, "kind": kind, "a": rid, "b": other, "cleared": True})
    return lines


def _marks_of(lines: Iterable[Mapping[str, Any]], track: str, rid: str, kind: str) -> set[str]:
    """What the records mark ``rid`` with: the other end of each live pair of ``kind``."""

    from . import relations  # noqa: PLC0415

    return {b if a == rid else a for a, b in relations.of_track(relations.fold(lines), track, kind) if rid in (a, b)}


def _edit_lines(table: Table, track: str, rid: str, changed: Mapping[str, str], current: Mapping, by: dict, person: set[str],
                space_root: Path, folder: Path, lines: list, known: Mapping) -> list[dict]:
    from . import records as rec  # noqa: PLC0415

    out: list[dict] = []
    fields: dict[str, Any] = {}
    for column, value in changed.items():
        if column == "repeat_of":
            have = _marks_of(lines, track, rid, "repeat")
            out += _relation_lines(track, rid, "repeat", have, {value.strip()} if value.strip() else set(), by)
        elif column == "conflicts":
            out += _relation_lines(track, rid, "conflict", _marks_of(lines, track, rid, "conflict"), set(value.split()), by)
        elif table is FEEDBACK:
            if column == "polarity":
                word = POLARITY_WORDS[value.strip().lower()]
                if word:
                    fields["polarity"] = word
            elif column in ("observed", "desired"):
                fields[column] = value
            elif column in ("observed_media", "desired_media"):
                fields[column] = _media(value, space_root, folder)
            elif column == "became":
                fields["became"] = value.strip() or None
            elif column == "link":
                fields["link"] = rec.parse_link(value)
    if table is FEEDBACK:
        if fields:
            out.insert(0, {"type": "feedback", "track": track, "by": by, "kind": "filed" if rid in person else "override",
                           "target": {"kind": "issue", "id": rid}, **fields})
        return out
    spec_changed = {k: v for k, v in changed.items() if k not in ("repeat_of", "conflicts")}
    if spec_inputs(spec_changed, rid):
        plan = rec.spec_plan(track, "edit", spec_inputs(spec_changed, rid), known, by_id=rid, replace_sources=True)
        out.insert(0, {"type": "spec", "track": track, "by": by, "kind": plan["kind"],
                       "target": {"kind": "spec", "id": plan["id"]}, **plan["fields"]})
    return out


def _new_lines(table: Table, track: str, row: Row, by: dict, space_root: Path, folder: Path, now: datetime,
               filed: set, known: Mapping) -> list[dict]:
    from . import records as rec  # noqa: PLC0415

    cells = row.cells
    if table is FEEDBACK:
        # WHY from the words and the day: a save that repeats, or a second vt serve, gives the same id, so one row is
        # filed once; the same words on another day are a repeat to see, not a save to swallow
        seed = "\x1f".join((track, now.strftime("%Y-%m-%d"), *(cells.get(c, "") for c in FEEDBACK.editable)))
        rid = "fb-" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:8]
        if (track, rid) in filed:
            return []
        word = POLARITY_WORDS[cells.get("polarity", "").strip().lower()]
        fields: dict[str, Any] = {"polarity": word} if word else {}
        for name in ("observed", "desired"):
            if cells.get(name, "").strip():
                fields[name] = cells[name]
        for name in ("observed_media", "desired_media"):
            media = _media(cells.get(name, ""), space_root, folder)
            if media:
                fields[name] = media
        link = rec.parse_link(cells.get("link", ""))
        if link:
            fields["link"] = link
        out = [{"type": "feedback", "track": track, "by": by, "kind": "filed", "target": {"kind": "issue", "id": rid}, **fields}]
        if cells.get("repeat_of", "").strip():
            out += _relation_lines(track, rid, "repeat", set(), {cells["repeat_of"].strip()}, by)
        if cells.get("conflicts", "").strip():
            out += _relation_lines(track, rid, "conflict", set(), set(cells["conflicts"].split()), by)
        return out
    # WHY: the id is the next number, so a second save (or a second vt serve) before the file is rewritten must find the
    # first one by its words, never mint another
    if any(item.fields.get("statement") == cells.get("statement") for item in known.values()):
        return []
    plan = rec.spec_plan(track, "add", spec_inputs(cells, None), known)
    return [{"type": "spec", "track": track, "by": by, "kind": plan["kind"], "target": {"kind": "spec", "id": plan["id"]},
             **plan["fields"]}]


def _gone_line(table: Table, track: str, rid: str, by: dict) -> dict:
    kind, target = ("filed", "issue") if table is FEEDBACK else ("edited", "spec")
    return {"type": table.name, "track": track, "by": by, "kind": kind, "target": {"kind": target, "id": rid}, "withdrawn": True}


def project(config: Any, now: datetime | None = None) -> dict[str, Any]:
    """Write each raw file from the bundle, unless it holds something unread or wrong, or a spreadsheet has it open."""

    state, root = _bundle(config)
    if state is None:
        return {"written": 0}
    roots = _spaces(config)
    # PEP 0021: a space's view files start here, beside its raw files; after that they are the person's
    written = sum(viewfiles.seed(space_root) for space_root in roots.values())
    for summary in state.get("tracks") or []:
        space_root = roots.get(summary.get("space"))
        if space_root is None:
            continue
        track = summary["id"]
        doc = _doc(root, track)
        for table in TABLES:
            path = path_of(space_root, table, track)
            current = current_of(table, track, state, doc)
            try:
                old = path.read_bytes()
            except FileNotFoundError:
                old = None
            except OSError:
                continue
            if old is None:
                written += _write(path, render(table, current))
                continue
            parsed = parse(old, table)
            _stored_media(table, parsed, space_root, path.parent)
            deletable = {x["id"] for x in (state.get("issues") or {}).get("items") or []
                         if x.get("track") == track and x.get("filed_as") == "person"} if table is FEEDBACK else set(current)
            diff = compare(table, parsed, current, deletable)
            try:
                info = os.stat(path)
            except OSError:
                continue
            read = _said.get(str(path)) == (info.st_size, info.st_mtime_ns)
            if diff.problems or (not diff.quiet and not read) or held_open(path):
                continue
            new = render(table, current, parsed)
            if new != old:
                written += _write(path, new)
    return {"written": written}


__all__ = ["FEEDBACK", "SPEC", "TABLES", "Diff", "Parsed", "Row", "Table", "absorb", "compare", "current_of",
           "feedback_cells", "held_open", "is_own", "last_by_file", "parse", "path_of", "project", "render", "report",
           "rev_of", "spec_cells", "stamp_of"]
