"""The feedback registry (PEP 0023): one flat folder of normal Markdown notes, one file per piece of feedback.

Zach, 2026-10-31: "In the spirirt of kiss... Lets basically use normal markdown files.. Obsidan already supports reordering
properties, changign their visibility, etc." and "just put the Vibe tracks data folder within Obsidan". So the notes ARE the
rows: ``vt state`` reads them, every write lands in them, a hand or Obsidian edit is simply a new file state. WHY not records
behind a file, as the CSV face was (PEP 0020): the vault already syncs, versions and edits text; a journal under it was a second
truth to keep in step. Producer rows (``/rate``, failures, stale issues) stay producer rows; overrides of them stay records.

    ---
    id: fb-05ff0963                 stable, so a rename in Obsidian loses nothing
    polarity: negative              positive | negative; absent says nothing
    added: 2026-10-29T20:03:15      local time, the form Obsidian's own date property writes
    from: Zach                      Zach | Customer | AI: whose feedback it is
    filed_by: claude-code           Zach, or the agent's name
    words: exact                    exact: their words | ai: an agent's words
    tracks: [vibetracks]            none required: an untagged row is just a row
    tags: []                        optional
    source: "[[note#^block]]"       where it came from: a link
    reacting_to: <session>#<msg>    automatic: the moment, so one moment is never filed twice
    model: claude-opus-5-5          automatic: the model of the session it came out of
    became: vibetracks.2            the spec item it became
    withdrawn: true                 off the list, never deleted
    ---

    # Observed
    # Desired                       "Not sure" is literal text, and has a view
    # Why                           an empty place on every new row

**Computed values never land here.** Status, repeat counts and conflicts are ``vt state``'s, in the bundle.

**His words stay his.** An agent writes beside them in an ``[!ai]`` callout (:func:`with_comment`), and :func:`edit` refuses an
agent's change of a row whose ``words`` are ``exact``.

**Which folder.** ``[feedback] folder`` in ``config.toml`` names it (it may sit outside every space, in a vault), and new rows land
there. With none, each space's own ``feedback/`` folder holds its rows, so a space shared with someone else keeps working as a
folder of notes. Both are read. Tests name a temp folder: nothing here knows a vault.

**What was said first, and what changed it.** Zach, 2026-10-31: "If I ever make any edits, we should make it clear. what was essentially
like the version control (what did AI do intially and then what did I add or edit, etc.)". The first time vt sees a row it writes an
immutable copy, ``<folder>/.captured/<id>.md``, and each write vt makes appends who, when and what to ``<folder>/.captured/<id>.jsonl``.
WHY there: a dot folder is neither indexed by Obsidian nor a row, and beside the notes it travels with them, through the vault's git or a
space's sync, as a copy in ``<vt home>`` would not. An edit in Obsidian has no author: a note that differs from its last entry reads as
"edited outside vt", normally by Zach (:func:`trail_of`); that is an assumption, and the page says so. All of it is computed when a row
is looked at, and none of it is written into the note. Git's history stays what it was: this says who, in vt's words; git says all.

**Time.** ``vt state`` reads no file time (PEP 0011 §1). A note with no ``added`` or no ``id`` gets them from :func:`adopt`, the
tick's step before state: one small write, once.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import secrets
import tempfile
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping
from urllib.parse import quote

import yaml

from .. import edits
from . import filecache

FOLDER = "feedback"
SECTIONS = ("Observed", "Desired", "Why")
PROPERTIES = ("id", "polarity", "added", "from", "filed_by", "words", "tracks", "tags", "source", "reacting_to", "model",
              "became", "withdrawn")
FROM = ("Zach", "Customer", "AI")
WORDS = ("exact", "ai")
NOT_SURE = "Not sure"
ID = re.compile(r"^fb-[0-9a-f]{8}$")
TITLE_MAX = 60
#: Where a note's pictures live, beside its folder: `![[../attachments/<name>]]`, a path Obsidian resolves from the note.
ATTACHMENTS = "attachments"
#: The first copy of each row and the log of vt's writes to it, beside the notes.
TRAIL = ".captured"
EMBED = re.compile(r"!\[\[([^\]|#]+)(?:[#|][^\]]*)?\]\]|!\[[^\]]*\]\(([^)\s]+)\)")
_H1 = re.compile(r"^#[ \t]+(.*?)[ \t]*(?:[ \t]#+[ \t]*)?$")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_FRONT = re.compile(r"\A﻿?---[ \t]*\r?\n(?P<yaml>.*?)(?:\r?\n)?^---[ \t]*(?:\r?\n|\Z)", re.S | re.M)


class Refused(ValueError):
    """A write vt will not make, in words a page or a terminal can show."""


# ---------------------------------------------------------------- reading


@dataclass
class Note:
    path: Path
    text: str
    data: dict[str, Any]
    sections: dict[str, str]
    id: str
    problems: list[str] = field(default_factory=list)

    @property
    def title(self) -> str:
        return self.path.stem

    @property
    def tracks(self) -> list[str]:
        return listed(self.data.get("tracks"))

    @property
    def tags(self) -> list[str]:
        return listed(self.data.get("tags"))

    @property
    def withdrawn(self) -> bool:
        return self.data.get("withdrawn") is True


def listed(value: Any) -> list[str]:
    """A property Obsidian shows as a list; a hand-typed single value counts as one, and a leading # on a tag goes."""

    items = value if isinstance(value, list) else [value] if isinstance(value, str) and value.strip() else []
    return [str(item).strip() for item in items if str(item).strip()]


def split(text: str) -> tuple[dict[str, Any], dict[str, str], str | None]:
    """(frontmatter, {H1: its body}, what is wrong). A heading twice keeps the first, and the rest stay in the file."""

    front: dict[str, Any] = {}
    problem = None
    start = 0
    match = _FRONT.match(text)
    if match:
        start = match.end()
        try:
            loaded = yaml.safe_load(match.group("yaml")) or {}
            if isinstance(loaded, dict):
                front = {str(k): v for k, v in loaded.items()}
            else:
                problem = "its properties are not a list of keys and values"
        except yaml.YAMLError as error:
            problem = f"its properties can't be read: {str(error).splitlines()[0]}"
    bodies: dict[str, list[str]] = {}
    current: list[str] | None = None
    fence: str | None = None
    for line in text[start:].splitlines():
        marker = _FENCE.match(line)
        if fence:
            if marker and marker.group(1)[0] == fence[0] and len(marker.group(1)) >= len(fence) and not line[marker.end():].strip():
                fence = None
        elif marker:
            fence = marker.group(1)
        else:
            head = _H1.match(line)
            if head and head.group(1):
                # a heading twice: the first is the section, and what the second holds stays in the file, read by no column
                current = None if head.group(1) in bodies else bodies.setdefault(head.group(1), [])
                continue
        if current is not None:
            current.append(line)
    return front, {name: "\n".join(lines).strip("\n").rstrip() for name, lines in bodies.items()}, problem


def derived_id(path: Path) -> str:
    """An id for a note that does not say one yet: from its name, until the tick writes a real one (:func:`adopt`)."""

    return "fb-" + hashlib.sha256(path.name.encode("utf-8")).hexdigest()[:8]


def read_note(path: Path) -> Note | None:
    """The note at ``path``, or None when it can't be read. WHY through filecache (2026-11-13): the tick's adopt step
    read and YAML-parsed every note on every 10 s pass, and each state pass did it again (~2k notes on the real
    machine, ~10 % of the tick); a note is now parsed once per change. Each Note is the caller's own to change."""

    try:
        text, data, sections, problem = filecache.parsed(path, _note_parts)
    except (OSError, UnicodeDecodeError):
        return None
    data = _copied(data)
    named = data.get("id")
    rid = named if isinstance(named, str) and ID.match(named) else derived_id(path)
    return Note(path, text, data, dict(sections), rid, [problem] if problem else [])


def _note_parts(raw: bytes) -> tuple[str, dict[str, Any], dict[str, str], str | None]:
    text = raw.decode("utf-8")
    return (text, *split(text))


def _copied(value: Any) -> Any:
    """A copy of parsed front matter, so a caller's change never reaches the parse filecache keeps."""

    if isinstance(value, dict):
        return {key: _copied(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_copied(item) for item in value]
    if isinstance(value, set):
        return {_copied(item) for item in value}
    return value


def notes_in(folder: Path) -> list[Note]:
    """Every note of one flat folder, by name. WHY flat (Zach): "one folder, one file per feedback"; the attachments sit beside
    it, and a dot file or a README is no row. A copied file keeps its id; the later name is told apart until the tick mints one."""

    out: list[Note] = []
    seen: set[str] = set()
    try:
        names = sorted(p for p in Path(folder).iterdir() if p.suffix == ".md" and not p.name.startswith(".") and p.name != "README.md")
    except OSError:
        return out
    for path in names:
        note = read_note(path)
        if note is None:
            continue
        if note.id in seen:
            note.id = derived_id(path)
            note.problems.append(f"it has the same id as another note ({note.data.get('id')})")
        seen.add(note.id)
        out.append(note)
    return out


def folders(configured: Path | None, spaces: Mapping[str, Path]) -> dict[Path, str | None]:
    """{folder: the space it lies in, or None}: the configured one first, then each space's own."""

    out: dict[Path, str | None] = {}
    if configured is not None:
        out[Path(configured)] = next((name for name, root in spaces.items() if Path(root) in Path(configured).parents), None)
    for name, root in spaces.items():
        out.setdefault(Path(root) / FOLDER, name)
    # a shared space: each peer's synced copy of its own notes (PEP 0011 §1), after this machine's, so an id here wins
    for name, root in spaces.items():
        try:
            peers = sorted(p for p in (Path(root) / "hosts").iterdir() if p.is_dir())
        except OSError:
            continue
        for peer in peers:
            out.setdefault(peer / FOLDER, name)
    return out


def configured_folder(config: Any) -> Path | None:
    named = config.section("feedback").get("folder") if hasattr(config, "section") else None
    return Path(str(named)).expanduser() if named else None


def home_folder(config: Any) -> Path:
    """Where a new row lands."""

    return configured_folder(config) or Path(config.home_space().path) / FOLDER


def folder_for(config: Any, space_root: Path | None) -> Path:
    """Where a new row lands: the configured folder, else the space of the track it is on, else the home space's."""

    return configured_folder(config) or (Path(space_root) / FOLDER if space_root else home_folder(config))


def own_path(note: Note) -> Path:
    """Where an edit of this note is written: its own file, or, for a peer's synced copy, this machine's folder under the same name
    (an edit never lands in a folder sync overwrites)."""

    parts = note.path.parts
    if "hosts" in parts and parts[-2] == FOLDER:
        return Path(*parts[:parts.index("hosts")]) / FOLDER / note.path.name
    return note.path


def attachments_of(folder: Path) -> Path:
    """The one attachments folder of a notes folder: beside it (``vibetracks/attachments``), or inside a space's own."""

    return Path(folder).parent / ATTACHMENTS


def read_all(configured: Path | None, spaces: Mapping[str, Path]) -> list[Note]:
    out: list[Note] = []
    seen: set[str] = set()
    for folder in folders(configured, spaces):
        for note in notes_in(folder):
            if note.id not in seen:
                seen.add(note.id)
                out.append(note)
    return out


def find(configured: Path | None, spaces: Mapping[str, Path], rid: str, file: str | None = None) -> Note | None:
    """The note with this id. ``file``, its name as the bundle last said it, finds it with one read; else the folders are read."""

    if file and "/" not in file and "\\" not in file:
        for folder in folders(configured, spaces):
            note = read_note(Path(folder) / file) if (Path(folder) / file).is_file() else None
            if note is not None and note.id == rid:
                return note
    return next((note for note in read_all(configured, spaces) if note.id == rid), None)


# ---------------------------------------------------------------- what vt state makes of a note


def parse_added(value: Any, zone: Any = None) -> datetime | None:
    """``added`` as a UTC time. WHY both forms: Obsidian's date picker writes local time with no zone, so a time with no zone is
    this machine's local time; yaml reads an unquoted one as a datetime."""

    if isinstance(value, datetime):
        when = value
    elif isinstance(value, str):
        try:
            when = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if when.tzinfo is None:
        when = when.astimezone() if zone is None else when.replace(tzinfo=zone)
    return when.astimezone(timezone.utc)


def local_stamp(when: datetime) -> str:
    return when.astimezone().strftime("%Y-%m-%dT%H:%M:%S")


def media_names(body: str) -> list[str]:
    """The files a section embeds, each by its last path segment."""

    return list(dict.fromkeys((a or b).strip().rsplit("/", 1)[-1] for a, b in EMBED.findall(body or "")))


def link_of(value: Any) -> dict[str, str] | None:
    """``source`` as the bundle's ``link``: a URL opens; anything else is a note reference."""

    from . import records  # noqa: PLC0415

    return records.parse_link(value) if isinstance(value, str) and value.strip() else None


def obsidian_uri(path: Path, vault: Mapping[str, str] | None) -> str | None:
    """``obsidian://open`` for a file inside the vault, or None: no vault, no link."""

    if not vault:
        return None
    try:
        rel = Path(path).relative_to(vault["root"])
    except ValueError:
        return None
    return f"obsidian://open?vault={quote(vault['name'], safe='')}&file={quote(rel.as_posix(), safe='')}"


def vault_of(folder: Path, config: Any = None) -> dict[str, str] | None:
    """The Obsidian vault a folder lies in: ``[feedback] vault`` names it, else the nearest parent holding ``.obsidian``."""

    named = (config.section("feedback").get("vault") if config is not None and hasattr(config, "section") else None)
    for parent in Path(folder).parents:
        if (parent / ".obsidian").is_dir():
            return {"name": str(named) if named else parent.name, "root": str(parent)}
    return None


def line_of(note: Note, zone: Any = None) -> dict[str, Any]:
    """The issue line of a note (``_schema: person``), so PEP 0016's proof and work apply to it as to any issue. Words as written."""

    from . import rules  # noqa: PLC0415

    f = note.data
    observed, desired = note.sections.get("Observed", ""), note.sections.get("Desired", "")
    when = parse_added(f.get("added"), zone) or parse_added(f.get("date created"), zone) or datetime(1970, 1, 1, tzinfo=timezone.utc)
    said = rules.fmt_ts(when)
    line: dict[str, Any] = {"id": note.id, "t": said, "kind": "feedback", "title": note.title, "reported": said, "source": None,
                            "observed": observed, "desired": desired, "why": note.sections.get("Why", ""), "_schema": "person",
                            "_note": note, "tracks": note.tracks, "tags": note.tags, "_by": _by_of(f), "_edited": None}
    if f.get("polarity") in ("positive", "negative"):
        line["polarity"] = f["polarity"]
    for key in ("from", "words", "reacting_to", "model"):
        if isinstance(f.get(key), str) and f[key]:
            line[key] = f[key]
    if isinstance(f.get("became"), str) and f["became"]:
        line["became"] = f["became"]
    for box, words in (("observed_media", observed), ("desired_media", desired)):
        names = media_names(words)
        if names:
            line[box] = names
    link = link_of(f.get("source"))
    if link:
        line["link"] = link
    return line


def ref_maker(spaces: Mapping[str, Path], key: Callable[[Path], str]) -> Callable[[Path], str]:
    """How a bundle names a file of the registry: by its space when it lies in one, else over vt serve's local roots (a vault).
    WHY no path: no ref or field of a bundle holds an absolute path, and a space's ref reads the same on every machine."""

    # WHY each folder's key once (2026-11-13): the key is a realpath, and every note of a folder asked it again (~750
    # notes a pass, ~5 % of the tick); a ref_maker lives for one pass, or for vt serve's notes watcher, which reads the
    # feedback folders once at its start anyway
    keys: dict[Path, str] = {}

    def ref(path: Path) -> str:
        for name, root in spaces.items():
            if Path(root) in Path(path).parents:
                rel = Path(path).relative_to(root).parts
                host, rest = (rel[1], rel[2:]) if rel[0] == "hosts" and len(rel) > 2 else ("self", rel)
                return f"f/{name}/{host}/{'/'.join(rest)}"
        folder = Path(path).parent
        if folder not in keys:
            keys[folder] = key(folder)
        return f"f/local/{keys[folder]}/{Path(path).name}"
    return ref


def view_of(note: Note, vault: Mapping[str, str] | None, ref: Callable[[Path], str]) -> dict[str, Any]:
    """Where a note is, for the page: its ref (the raw file), its name, and the link that opens it in Obsidian when it lies in a vault."""

    uri = obsidian_uri(note.path, vault)
    return {"ref": ref(note.path), "file": note.path.name, **({"uri": uri} if uri else {})}


def media_view(note: Note, name: str, ref: Callable[[Path], str]) -> dict[str, Any]:
    """One file a note embeds: beside the folder, or missing, as ``attachments.view`` says of a space's."""

    path = attachments_of(note.path.parent) / name
    kind = "video" if Path(name).suffix.lower() in (".mp4", ".webm", ".mov", ".m4v", ".ogv") else "image"
    return {"name": name, "kind": kind, **({"ref": ref(path)} if path.is_file() else {"missing": True})}


#: What a note says, on its row: all of these come from the file, and no other field of a row does.
NOTE_FIELDS = ("title", "reported", "observed", "desired", "why", "tracks", "tags", "note", "filed_by", "polarity", "from", "words",
               "reacting_to", "model", "observed_media", "desired_media", "link", "problems")


def row_fields(note: Note, zone: Any, vault: Mapping[str, str] | None, ref: Callable[[Path], str]) -> dict[str, Any]:
    """A row's fields as the note says them: one definition for ``vt state`` and for :func:`patch_bundle`."""

    from . import rules  # noqa: PLC0415

    line = line_of(note, zone)
    out: dict[str, Any] = {"title": note.title, "reported": rules.as_written(line["reported"]), "observed": line["observed"], "desired": line["desired"], "why": line["why"],
                           "tracks": note.tracks, "tags": note.tags, "note": view_of(note, vault, ref),
                           "filed_by": {"name": line["_by"].get("person") or "someone", "person": None, "agent": None}}
    out.update({name: line[name] for name in ("polarity", "from", "words", "reacting_to", "model", "link") if name in line})
    for box in ("observed_media", "desired_media"):
        if line.get(box):
            out[box] = [media_view(note, name, ref) for name in line[box]]
    if note.problems:
        out["problems"] = list(note.problems)
    return out


def patch_bundle(bundle: Path, paths: Iterable[Path], vault: Mapping[str, str] | None, zone: Any, ref: Callable[[Path], str]) -> bool:
    """The notes at ``paths``, onto the bundle as it stands, at once. WHY (Zach: "as soon as new data is added"): a full ``vt state`` takes
    seconds on a real machine, and a person who saves a note in Obsidian should see the row move within about a second. What a note says
    is read from the note alone, so this is the answer the next pass gives: words and properties move here; proof, work, repeats and
    conflicts stay as the last pass computed them, and a new row starts as a pass would start it.

    WHY only the notes that moved: this runs beside a pass in one process, and each file read gives up the GIL to a thread that keeps it
    for 5 ms: reading the whole folder here took 12 s (measured, 569 notes), one read 1 ms. True when ``state.json`` changed."""

    from . import issues as issue_rules  # noqa: PLC0415
    from . import rules  # noqa: PLC0415

    path = Path(bundle) / "state.json"
    try:
        raw = path.read_text(encoding="utf-8")
        state = json.loads(raw)
    except (OSError, ValueError):
        return False
    block = state.get("issues") if isinstance(state.get("issues"), dict) else {"items": []}
    known = {t.get("id") for t in state.get("tracks") or []}
    producers = [x for x in block.get("items") or [] if x.get("filed_as") != "person"]
    taken = {x["id"] for x in producers}
    rows = {x["id"]: x for x in block.get("items") or [] if x.get("filed_as") == "person"}
    gone = {x["id"]: x for x in block.get("withdrawn") or []}
    before = json.dumps([rows, gone], sort_keys=True)
    notes = [note for note in (read_note(Path(p)) for p in paths if Path(p).is_file()) if note is not None and note.id not in taken]
    here = {note.id for note in notes}
    missing = {Path(p).name for p in paths if not Path(p).is_file()}
    for table in (rows, gone):
        for rid, row in list(table.items()):
            if rid not in here and (row.get("note") or {}).get("file") in missing:
                del table[rid]                      # deleted; a rename is the same id under a new name, and keeps its row
    for note in notes:
        fields = row_fields(note, zone, vault, ref)
        was = rows.pop(note.id, None) or gone.pop(note.id, None)
        if note.withdrawn:
            gone[note.id] = {"id": note.id, "track": next(iter(note.tracks), None), **{k: v for k, v in fields.items() if k in
                             ("title", "tracks", "tags", "reported", "note", "observed", "desired", "why", "polarity", "from", "words", "filed_by")}}
            continue
        keep = was if was and "proof" in was else None
        row = {k: v for k, v in keep.items() if k not in NOTE_FIELDS} if keep else {
            "id": note.id, "folder": None, "kind": "feedback", "severity": "degraded", "last_seen": None, "occurrences": None, "source": None,
            "kpi": None, "repro": None, "filed_as": "person", "spec": [], "tests": [],
            "proof": {"state": "unguarded", "why": "no test guards it yet: it needs a failing test first", "since": None,
                      "clean_days": issue_rules.CLEAN_DAYS, "watching_day": None, "closes": None, "notes": []},
            "work": {"state": "ready", "why": "no one holds it", "holder": None, "lease": None}}
        row["track"] = keep["track"] if keep and keep.get("track") in note.tracks else next((t for t in note.tracks if t in known), None)
        row.update(fields)
        sid = note.data.get("became")
        if isinstance(sid, str) and sid:
            if not (keep and (keep.get("became") or {}).get("id") == sid):
                row["became"] = {"id": sid, "result": None, "missing": True}
        else:
            row.pop("became", None)
        rows[note.id] = row
    if json.dumps([rows, gone], sort_keys=True) == before:
        return False
    rank = issue_rules.PROOF_RANK
    items = sorted([*producers, *rows.values()], key=lambda r: (rank.get(r["proof"]["state"], 9), rules.parse_ts(r["reported"]), r["track"] or "", r["id"]))
    block = {**block, "items": items, "counts": issue_rules.counts(items), "rules": block.get("rules") or {
        "clean_days": issue_rules.CLEAN_DAYS, "lease_ttl": issue_rules.LEASE_TTL_S, "in_progress_per_account": issue_rules.IN_PROGRESS_PER_ACCOUNT}}
    block.pop("withdrawn", None)
    if gone:
        block["withdrawn"] = list(gone.values())
    state["issues"] = block
    write_atomic(path, json.dumps(state, ensure_ascii=False, indent=1) + ("\n" if raw.endswith("\n") else ""))
    return True


def _by_of(front: Mapping[str, Any]) -> dict[str, Any]:
    name = front.get("filed_by")
    return {"person": str(name)} if isinstance(name, str) and name else {}


# ---------------------------------------------------------------- writing


def mint_id() -> str:
    return "fb-" + secrets.token_hex(4)


def clean_title(words: str, rid: str) -> str:
    """A name that reads in Obsidian's quick switcher and that Windows can hold: the first line, cut at a word, no link characters."""

    first = next((line for line in (words or "").splitlines() if line.strip()), "")
    first = re.sub(r"!\[\[[^\]]*\]\]|!\[[^\]]*\]\([^)]*\)|\[\[|\]\]", " ", first)
    first = "".join(c for c in unicodedata.normalize("NFC", first) if c.isprintable())
    first = first.replace("?", "？").replace('"', "”")
    first = re.sub(r"[\\/:*<>|#^\[\]`]+", " ", first)
    first = re.sub(r"\s+", " ", first).strip(" .-")
    if len(first) > TITLE_MAX:
        cut = first[:TITLE_MAX + 1].rsplit(" ", 1)[0]
        first = (cut if len(cut) >= TITLE_MAX // 2 else first[:TITLE_MAX]).rstrip(" .,;:-")
    return first or rid


def free_path(folder: Path, day: str, title: str) -> Path:
    stem = f"{day} {title}"
    path = folder / f"{stem}.md"
    n = 2
    while path.exists():
        path = folder / f"{stem} {n}.md"
        n += 1
    return path


def yaml_value(value: Any) -> str:
    """One scalar as Obsidian reads it: plain when YAML would read it back the same, double quoted otherwise."""

    text = str(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    plain = yaml.safe_load(text) == text if re.fullmatch(r"[\w .,@/()+-]+", text) else False
    return text if plain else '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def front_text(fields: Mapping[str, Any]) -> str:
    """The frontmatter, in the registry's order. ``added`` stays unquoted so Obsidian shows its date control."""

    lines: list[str] = []
    for key in [*PROPERTIES, *(k for k in fields if k not in PROPERTIES)]:
        if key not in fields or fields[key] is None:
            continue
        value = fields[key]
        if isinstance(value, (list, tuple)):
            lines.append(f"{key}: []" if not value else f"{key}:")
            lines += [f"  - {yaml_value(item)}" for item in value]
        elif key == "added":
            lines.append(f"added: {value}")
        else:
            lines.append(f"{key}: {yaml_value(value)}")
    return "\n".join(lines)


def compose(fields: Mapping[str, Any], sections: Mapping[str, str]) -> str:
    """A new note's text: its properties, then Observed, Desired and Why, each there even when empty."""

    body = "\n".join(f"# {name}\n" + (f"\n{sections[name].rstrip()}\n" if (sections.get(name) or "").strip() else "") for name in SECTIONS)
    return f"---\n{front_text(fields)}\n---\n\n{body}"


def write_atomic(path: Path, text: str) -> None:
    """A temp file and a rename: Obsidian and the watcher never see half a note. WHY a dot name: the watcher skips it."""

    Path(path).parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(prefix=f".{Path(path).name}.", dir=Path(path).parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="") as out:
            out.write(text)
        if Path(path).exists():
            os.chmod(temp, os.stat(path).st_mode & 0o777)
        else:
            os.chmod(temp, 0o644)
        os.replace(temp, path)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def set_section(text: str, heading: str, value: str) -> str:
    """``text`` with the body under ``heading`` set to ``value``; every other byte stays. A heading it lacks is added at the end."""

    eol = "\r\n" if "\r\n" in text else "\n"
    match = _FRONT.match(text)
    at = match.end() if match else 0
    fence: str | None = None
    start = None
    bounds: tuple[int, int, int] | None = None
    pos = at
    for raw in text[at:].splitlines(keepends=True):
        line = raw.rstrip("\r\n")
        marker = _FENCE.match(line)
        if fence:
            if marker and marker.group(1)[0] == fence[0] and len(marker.group(1)) >= len(fence) and not line[marker.end():].strip():
                fence = None
        elif marker:
            fence = marker.group(1)
        else:
            head = _H1.match(line)
            if head and head.group(1):
                if start is not None:
                    bounds = (start, pos + 0, 0)
                    break
                if head.group(1) == heading:
                    start = pos + len(raw)
        pos += len(raw)
    body = (value or "").rstrip()
    if start is None:
        lead = text.rstrip()
        return f"{lead}{eol}{eol}# {heading}{eol}{(eol + body + eol) if body else ''}"
    end = bounds[1] if bounds else len(text)
    tail = eol if bounds else ""
    return f"{text[:start]}{(eol + body + eol) if body else ''}{tail}{text[end:]}"


def with_comment(text: str, who: str, words: str, day: str) -> str:
    """An agent's commentary, in an ``[!ai]`` callout under Why, so a person's words stay apart from it."""

    block = "\n".join(f"> {line}" if line.strip() else ">" for line in [f"[!ai] {who}, {day}", *words.strip().splitlines()])
    now = split(text)[1].get("Why", "")
    return set_section(text, "Why", f"{now}\n\n{block}" if now else block)


def set_property(text: str, key: str, value: Any) -> str:
    """One property set, every other byte kept, the way Obsidian writes it: a list two spaces in, ``added`` unquoted.

    WHY: the note is Obsidian's file too, and its next save would rewrite any other style: a diff of nothing in the vault's git."""

    text = edits.replace_frontmatter_entry(text, key, value)
    match = _FRONT.match(text)
    if not match:
        return text
    lines: list[str] = []
    inside = False
    for line in match.group("yaml").splitlines(keepends=True):
        if re.match(rf"^{re.escape(key)}[ \t]*:", line):
            inside = True
            if key == "added":
                line = line.replace("'", "")
        elif inside and line.startswith("- "):
            line = f"  {line}"
        else:
            inside = False
        lines.append(line)
    return text[:match.start("yaml")] + "".join(lines) + text[match.end("yaml"):]


def edit(note: Note, fields: Mapping[str, Any], by_agent: bool = False) -> str:
    """The note's text with ``fields`` set: properties spliced one key at a time, sections one heading at a time; bytes not named
    stay. ``None`` removes a property. Refused: an agent changing words a person wrote."""

    text = note.text
    if by_agent and note.data.get("words") == "exact":
        changed = [name for name, key in (("Observed", "observed"), ("Desired", "desired")) if key in fields
                   and fields[key] != note.sections.get(name, "")]
        if changed:
            raise Refused(f"{' and '.join(changed)} here are a person's exact words: an agent never rewrites them. "
                          "Add a comment instead (--comment), which lands in an [!ai] callout.")
    for name, key in (("Observed", "observed"), ("Desired", "desired"), ("Why", "why")):
        if key in fields and fields[key] != note.sections.get(name, ""):
            text = set_section(text, name, fields[key] or "")
    for key, value in fields.items():
        if key in ("observed", "desired", "why"):
            continue
        if value is None:
            text = _drop_key(text, key)
        elif note.data.get(key) != value:
            text = set_property(text, key, value)
    return text


def _drop_key(text: str, key: str) -> str:
    """One property out of the frontmatter, list lines included."""

    match = _FRONT.match(text)
    if not match:
        return text
    kept: list[str] = []
    dropping = False
    for line in match.group("yaml").splitlines(keepends=True):
        if re.match(rf"^{re.escape(key)}[ \t]*:", line):
            dropping = True
            continue
        if dropping and (line.startswith((" ", "\t", "- ")) or line.strip() == "-"):
            continue
        dropping = False
        kept.append(line)
    return text[:match.start("yaml")] + "".join(kept).rstrip("\r\n") + text[match.end("yaml"):]


def says_something(observed: str, desired: str) -> bool:
    return bool((observed or "").strip() or (desired or "").strip())


def create(folder: Path, fields: Mapping[str, Any], sections: Mapping[str, str], now: datetime, rid: str | None = None, via: str = "vt",
           title: str | None = None) -> Note:
    """A new note in ``folder``, captured. ``fields`` are its properties; ``id`` and ``added`` default to a new id and ``now``; ``title`` to its
    first words."""

    rid = rid or fields.get("id") or mint_id()
    added = fields.get("added") or local_stamp(now)
    props = {"tracks": [], **fields, "id": rid, "added": added}
    words = title or sections.get("Observed") or sections.get("Desired") or ""
    path = free_path(Path(folder), str(added)[:10], clean_title(words, rid))
    text = compose(props, sections)
    write_atomic(path, text)
    capture(path, rid, text, str(fields.get("filed_by") or "someone"), via, now)
    return read_note(path)  # type: ignore[return-value]


# ---------------------------------------------------------------- what was said first, and what changed it


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _utc(when: datetime) -> str:
    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _entries(folder: Path, rid: str) -> list[dict[str, Any]]:
    out = []
    try:
        lines = (Path(folder) / TRAIL / f"{rid}.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue                                # a torn line says nothing
    return out


def _append(folder: Path, rid: str, entry: Mapping[str, Any]) -> None:
    (Path(folder) / TRAIL).mkdir(parents=True, exist_ok=True)
    with open(Path(folder) / TRAIL / f"{rid}.jsonl", "a", encoding="utf-8", newline="\n") as out:
        out.write(json.dumps(entry, ensure_ascii=False) + "\n")


def capture(path: Path, rid: str, text: str, by: str, via: str, when: datetime) -> None:
    """The row as first seen: written once, read-only, never changed. A second call changes nothing."""

    folder = Path(path).parent
    (folder / TRAIL).mkdir(parents=True, exist_ok=True)
    try:
        with open(folder / TRAIL / f"{rid}.md", "x", encoding="utf-8", newline="") as out:
            out.write(text)
    except FileExistsError:
        return
    os.chmod(folder / TRAIL / f"{rid}.md", 0o444)
    _append(folder, rid, {"at": _utc(when), "by": by, "via": via, "what": ["captured"], "sha": digest(text)})


def save(note: Note, text: str, by: str, via: str, what: Iterable[str], when: datetime | None = None) -> Path:
    """A write vt makes to a note, and its line in the trail. An edit made outside vt since the last line is said first, under no name,
    so the two are never read as one."""

    when = when or datetime.now(timezone.utc)
    path = own_path(note)
    entries = _entries(note.path.parent, note.id)
    if entries and entries[-1].get("sha") != digest(note.text):
        _append(path.parent, note.id, {"at": _utc(when), "by": None, "via": "outside", "what": ["the note"], "sha": digest(note.text)})
    write_atomic(path, text)
    _append(path.parent, note.id, {"at": _utc(when), "by": by, "via": via, "what": list(what), "sha": digest(text)})
    return path


def diff_rows(old: str, new: str) -> list[dict[str, str]]:
    """Original against now, line by line (stdlib ``difflib``): {op: same | gone | new, text}."""

    a, b = old.splitlines(), new.splitlines()
    out: list[dict[str, str]] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            out += [{"op": "same", "text": line} for line in a[i1:i2]]
            continue
        out += [{"op": "gone", "text": line} for line in a[i1:i2]]
        out += [{"op": "new", "text": line} for line in b[j1:j2]]
    return out


def trail_of(note: Note) -> dict[str, Any]:
    """Who said a row first and what changed it, computed now. ``outside``: the note differs from vt's last line, so it was edited outside
    vt, by Obsidian or a hand; such an edit has no author, and the reader is told so. ``diff`` is the first copy against the note."""

    folder = note.path.parent
    entries = _entries(folder, note.id)
    try:
        first = (folder / TRAIL / f"{note.id}.md").read_text(encoding="utf-8")
    except OSError:
        first = None
    now = digest(note.text)
    out: dict[str, Any] = {"id": note.id, "captured": entries[0] if entries else None, "edits": entries[1:],
                           "outside": bool(entries) and entries[-1].get("sha") != now, "changed": first is not None and first != note.text,
                           "words": note.data.get("words")}
    if out["changed"]:
        out["diff"] = diff_rows(first, note.text)
    return out


def embed_of(name: str) -> str:
    """How a note embeds an attachment: a relative wikilink, which Obsidian resolves from the note's own folder."""

    return f"![[../{ATTACHMENTS}/{name}]]"


# ---------------------------------------------------------------- the tick's step


_adopted: dict[str, tuple[int, int]] = {}


def adopt(config: Any, now: datetime | None = None) -> dict[str, Any]:
    """Each new note gets what makes it a row for good: an ``id``, and an ``added`` from when the file was made. A note Obsidian
    just created has neither, and a copied note has another's id. WHY here and not in state: state writes nothing and reads no file
    time. Each file is looked at again only when it changes."""

    spaces = {name: Path(entry.path) for name, entry in config.spaces.items()}
    written = 0
    for folder in folders(configured_folder(config), spaces):
        seen: set[str] = set()
        for note in notes_in(folder):
            named = note.data.get("id")
            duplicate = isinstance(named, str) and named in seen
            if isinstance(named, str):
                seen.add(named)
            try:
                info = note.path.stat()
            except OSError:
                continue
            look = (info.st_size, info.st_mtime_ns)
            if _adopted.get(str(note.path)) == look and not duplicate:
                continue
            problem = [p for p in note.problems if "can't be read" in p or "not a list" in p]
            good = isinstance(named, str) and ID.match(named) and not duplicate
            when = parse_added(note.data.get("added")) or parse_added(note.data.get("date created"))
            if not problem and (not good or when is None):
                text = note.text
                if not good:
                    text = set_property(text, "id", mint_id() if duplicate else note.id)
                if when is None:
                    text = set_property(text, "added", local_stamp(datetime.fromtimestamp(info.st_mtime, timezone.utc)))
                write_atomic(note.path, text)
                written += 1
                # WHY the note as found, its id added: what a person made by hand, and from here the trail says what changes it
                note = read_note(note.path) or note
                capture(note.path, note.id, note.text, "outside vt", "obsidian", datetime.now(timezone.utc))
                info = note.path.stat()
                look = (info.st_size, info.st_mtime_ns)
            elif not problem and not (folder / TRAIL / f"{note.id}.md").exists():
                capture(note.path, note.id, note.text, str(note.data.get("filed_by") or "outside vt"), "obsidian", datetime.now(timezone.utc))
            _adopted[str(note.path)] = look
    return {"written": written}


__all__ = ["ATTACHMENTS", "NOTE_FIELDS", "TRAIL", "capture", "diff_rows", "digest", "save", "trail_of", "media_view", "patch_bundle", "ref_maker", "row_fields", "view_of", "EMBED", "FROM", "ID", "NOT_SURE", "Note", "PROPERTIES", "Refused", "SECTIONS", "WORDS", "adopt", "attachments_of",
           "clean_title", "compose", "configured_folder", "create", "derived_id", "edit", "embed_of", "find", "folders", "front_text",
           "folder_for", "home_folder", "line_of", "own_path", "link_of", "listed", "local_stamp", "media_names", "mint_id", "notes_in", "obsidian_uri", "parse_added",
           "read_all", "read_note", "set_property", "set_section", "split", "vault_of", "with_comment", "write_atomic"]
