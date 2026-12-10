"""``vt check [paths] [--strict] [--summary] [--sync] [--publishable] [--json]``: are these files the contracts?

PEP 0011 §7 lists what it validates. Paths are spaces, files or folders inside one, producer folders anywhere, or
bundles; with none, the current folder.

- **Schemas** (§2). ``--strict`` applies the strict schemas to the files this host wrote: an unknown field, type or
  ``vibe-*`` key, or a retired key, is an error, so a typo never silently does nothing (the per-track C1 check runs
  this). Peers' copies under ``hosts/<peer>/`` are always read in read mode, as ``vt state`` reads them: unknown fields
  ignored, unknown event and record types skipped and counted "newer than me", an unknown ``vibe-*`` key a warning, so
  a newer peer's line is kept, never fatal. Without ``--strict`` this host's files are read in read mode too, and
  whatever only the strict schemas refuse is shown as a warning, never dropped silently.
- **Files**: one JSON value per line, a torn last line (no newline) skipped and counted, each line's ``host`` equal to
  its folder, ``(host, id)`` unique, no time more than 2 minutes in the future, null (never 0) for an unmeasured point,
  an ask on one line, Windows-legal names with no two differing only in case, and nothing at PEP 0010's old event
  path (``hosts/<host>/events/<date>.jsonl``, which folder-sync never publishes).
- **Notes**: retired keys named with their replacement, ``vibe-id`` equal to the file name, refs that resolve on one
  host only (``{repo, path}``, ``{local}``) said so, and the tree: a parent in the same space, no cycles, ids unique
  across spaces, every `` in <track>`` inside the note's subtree.
- **Deprecated forms** (a schema's ``deprecated: true``: an old note's ``vibe-project``, an old bundle's memory scope)
  are warnings, never errors, in every mode: an old file still reads (PEP 0011 §14). A note's ``vibe-project`` is read
  as its ``vibe-parent`` when it has none, and the warning names the track it is read under.
- **Shares and bundles**: a share's tracks exist; a public or domain share with an unshared child is warned; a
  bundle's ``state.json`` points only at track files it holds, whose summaries match.
- **A producer path held by two machines** is a warning (the core reads both, the writer host's first).
- **The pytest spool** (docs/peps/0012 §2.4): files ``vt ingest`` matched to no track, kept 7 days, are counted (a
  warning), so a recorder whose runs go nowhere is seen.
- **Track onboarding**: check the committed New Track Report when a locally created track folder is the check path.
  ``--onboarding`` checks just onboarding and includes all locally created tracks when no paths are given.
- ``--sync``: folder-sync's rules too: ``.folder-sync.toml`` with ``peers_dir = "hosts"``, the single-writer rule
  (when ``config.toml`` pins this space's writer and ``~/.folder-sync/host.json`` names this machine), day files over
  4 MB, lines filed under the wrong UTC day, and paths too long for ``hosts/<uuid>/`` on Windows.
- ``--summary``: for each producer folder, the latest L0 and L1 values, headline points (all and last 7 days), gate
  verdicts, needs groups and the newest ``t``: how a lane proves its graphs are tracking before the new page exists.
- ``--publishable``: fails on private paths, names, emails or machine ids in the tree and in ``git log --all -p``
  (§9). The private terms come from this machine (its home path, its host id and name) and from an optional
  ``publishable-deny.txt`` beside ``config.toml``, so the public repo never has to name them.

Exit status: 0 when there is no error (warnings allowed), 1 on any error, 2 on a usage error.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import socket
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import yaml

from . import rules, schema
from . import feedback_notes as fn

FUTURE_SLACK = dt.timedelta(minutes=2)
DAY_FILE = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:\.(\d+))?\.jsonl$")
HOST_ID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
ROLL_BYTES = 4 * 1024 * 1024
REL_MAX = 150
PRODUCER_FILES = {"kpi_catalog.json": "vt-kpi-catalog-1", "kpi_series.jsonl": "vt-kpi-point-1",
                  "runs_table.jsonl": "vt-run-1", "needs.jsonl": "vt-need-1",
                  # the issue tracker (docs/peps/0016); bugs.jsonl (vt-bug/1, superseded) is read but not checked
                  "issues.jsonl": "vt-issue-1",
                  # the spec producer's test history (docs/peps/0012 §2.1)
                  "history_grid.json": "vt-spec-history-grid-1",
                  # candidates a producer evaluated, and what it measured there (docs/peps/0019)
                  "iterations.jsonl": "vt-iteration-1"}
BUNDLE_FILES = {"bundle.json": "vt-bundle-1", "state.json": "vt-state-1"}
SKIP_DIRS = {".git", ".obsidian", "__pycache__", ".trash", "node_modules"}
UNMEASURED = {"not_measured", "unmeasured", "missing", "unknown", "not_run"}
WINDOWS_BAD = re.compile(r'[<>:"|?*\x00-\x1f\\]')
WINDOWS_RESERVED = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?$", re.I)

#: Retired note keys and what replaces each (PEP 0011 §2.1, "Retired keys").
RETIRED_KEYS = {
    "vibe-adapter": "adapters are found from events now; a note never names one",
    "vibe-sources": "producers write vt-kpi/1 folders; list them in vibe-kpi",
    "vibe-roadmap": "the roadmap projector is retired; the feature tree lives in vibe-spec",
    "vibe-children": "children name their parent with vibe-parent",
    "vibe-heartbeat": "activity is computed from events and producer writes",
    "vibe-loop-files": "a loop writes a producer folder; list it in vibe-kpi",
    "vibe-owner": "the owner is the space's (space.yaml)",
    "vibe-audits": "use audit claims: vt claim <track> audit --verdict … --file …",
}
#: Deprecated note keys: still read, and ``vt check`` warns, never refuses (PEP 0011 §14, 2026-10-25). WHY not retired:
#: Zach (Oct 25), "lets just have one concept. that of a track. tracks can have children tracks"; an old note that
#: names its group in vibe-project loads as a sub-track of the track it names, so no old file stops reading.
DEPRECATED_KEYS = {
    "vibe-project": "there is one concept, a track: write vibe-parent: <the track it sits under>",
}


def hist_problem(hist: dict) -> str | None:
    """What a point's ``hist`` cannot mean, or None: the shape the schema cannot say (edges that do not ascend, one
    count fewer than edges). WHY here and in the page both: a producer hears it from vt check before a chart draws
    bars against the wrong bins."""

    edges, counts = hist.get("edges"), hist.get("counts")
    if not isinstance(edges, list) or not isinstance(counts, list):
        return "edges and counts are lists"
    if any(isinstance(e, bool) or not isinstance(e, (int, float)) for e in edges):
        return "every edge is a number"
    if any(b <= a for a, b in zip(edges, edges[1:])):
        return "edges ascend"
    if len(counts) != len(edges) - 1:
        return f"{len(edges)} edges make {len(edges) - 1} bins, not {len(counts)}"
    return None


def legacy_parent(named: Any, track: str | None, titles: dict[str, Any]) -> tuple[str | None, str]:
    """The parent a deprecated ``vibe-project`` value names among one space's tracks (``titles``: id -> vibe-title):
    the track whose id it is, else whose title it is (case and spacing aside), else whose id its slug is. Returns
    ``(id or None, why in words)``. WHY by title too: before PEP 0011 a note named its project by name ("BAM Robotics"),
    and a name is all such a note carries."""

    if not isinstance(named, str) or not named.strip():
        return None, f"vibe-project {named!r} names nothing: shown at top level"
    norm = lambda text: " ".join(str(text).split()).casefold()  # noqa: E731
    slug = re.sub(r"[^a-z0-9]+", "-", named.casefold()).strip("-")
    by_title = sorted(tid for tid, title in titles.items() if isinstance(title, str) and norm(title) == norm(named))
    found = named if named in titles else by_title[0] if len(by_title) == 1 else slug if slug in titles else None
    if found is None:
        what = f"names {len(by_title)} tracks by title ({', '.join(by_title)})" if len(by_title) > 1 else \
            "names no track in this space"
        return None, f"vibe-project {named!r} (deprecated) {what}: shown at top level; write vibe-parent instead"
    if found == track:
        return None, f"vibe-project {named!r} (deprecated) names this track itself: it is a top-level track; remove it"
    return found, (f"vibe-project {named!r} is deprecated and read as vibe-parent: {found}, so this track is a sub-track "
                   f"of {found} (write vibe-parent: {found})")
OLD_MARKERS = {"worktrack", "activity"}
REF_KEYS = ("vibe-kpi", "vibe-readme", "vibe-tabs", "vibe-reports", "vibe-history")


# ---------------------------------------------------------------- the report


@dataclass
class Problem:
    level: str      # error | warning | note
    where: str
    what: str

    def as_dict(self) -> dict[str, str]:
        return {"level": self.level, "where": self.where, "what": self.what}


@dataclass
class Report:
    problems: list[Problem] = field(default_factory=list)
    files: int = 0
    lines: int = 0
    newer: int = 0
    torn: int = 0
    summaries: list[dict] = field(default_factory=list)
    onboarding: list[dict] | None = None

    def add(self, level: str, where: str, what: str) -> None:
        self.problems.append(Problem(level, where, what))

    def count(self, level: str) -> int:
        return sum(1 for p in self.problems if p.level == level)

    @property
    def ok(self) -> bool:
        return self.count("error") == 0

    def as_dict(self) -> dict[str, Any]:
        data = {"ok": self.ok, "errors": self.count("error"), "warnings": self.count("warning"), "files": self.files,
                "lines": self.lines, "newer": self.newer, "torn": self.torn,
                "problems": [p.as_dict() for p in self.problems], "summaries": self.summaries}
        if self.onboarding is not None:
            data["onboarding"] = self.onboarding
        return data


# ---------------------------------------------------------------- helpers


def _plain(value: Any) -> Any:
    """YAML to JSON values: dates become ISO strings and keys strings (Obsidian writes dates unquoted)."""

    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    if isinstance(value, (dt.datetime, dt.date)):
        return value.isoformat()
    return value


#: A note's text -> its front matter as :func:`front_matter` answers it, bounded (a pass reads a few dozen notes).
_FRONT: dict[str, tuple[dict | None, str | None]] = {}
_FRONT_MAX = 2048


def _copied(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _copied(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_copied(item) for item in value]
    return value


def front_matter(text: str) -> tuple[dict | None, str | None]:
    """The note's front matter as JSON values, or (None, why).

    WHY remembered by the text (2026-11-12, the idle-cpu lane's finding; 2026-11-13): every note's YAML was parsed again
    by vt state each pass, by vt serve's watcher every 10 s (its roots) and by apply once per vibe-parent record, in
    pure-Python YAML, though a note rarely changes. The answer depends only on the text, so a text is parsed once;
    each caller gets its own copy to change."""

    held = _FRONT.get(text)
    if held is None:
        held = _front_matter(text)
        if len(_FRONT) >= _FRONT_MAX:
            _FRONT.clear()
        _FRONT[text] = held
    data, why = held
    return (_copied(data) if data is not None else None), why


def _front_matter(text: str) -> tuple[dict | None, str | None]:
    match = re.match(r"^﻿?---\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)", text, re.S)
    if not match:
        return None, "no front matter: a track note starts with a --- block holding vibe-track: 1"
    try:
        data = yaml.safe_load(match.group(1))
    except yaml.YAMLError as exc:
        return None, f"front matter is not YAML: {str(exc).splitlines()[0]}"
    if not isinstance(data, dict):
        return None, "front matter is not a mapping of keys"
    return _plain(data), None


def _times(line: dict) -> Iterable[tuple[str, str]]:
    for key in ("ts", "t", "t0", "t1", "created", "last_seen"):
        value = line.get(key)
        if isinstance(value, str):
            yield key, value


def _ref_strings(value: Any) -> Iterable[Any]:
    """Every ref inside a note's ref-bearing key (strings and {repo,path}/{local} objects)."""

    if isinstance(value, list):
        for item in value:
            yield from _ref_strings(item)
    elif isinstance(value, dict) and "title" in value and "path" in value and "repo" not in value:
        yield value["path"]     # a vibe-tabs entry
    elif value is not None:
        yield value


def _space_root(path: Path) -> Path | None:
    """The nearest folder holding space.yaml or .folder-sync.toml, skipping peers' copies under hosts/<peer>/."""

    start = path if path.is_dir() else path.parent
    for candidate in (start, *start.parents):
        if (candidate / "space.yaml").is_file() or (candidate / ".folder-sync.toml").is_file():
            outer = candidate.parent.parent
            if candidate.parent.name == "hosts" and ((outer / "space.yaml").is_file()
                                                     or (outer / ".folder-sync.toml").is_file()):
                continue
            return candidate
    return None


def _walk(path: Path) -> Iterable[Path]:
    if path.is_file():
        yield path
        return
    for child in sorted(path.iterdir()):
        if child.is_dir():
            if child.name in SKIP_DIRS:
                continue
            yield from _walk(child)
        elif child.is_file():
            yield child


def _config_dir() -> Path:
    home = os.environ.get("VT_HOME")
    return Path(home) if home else Path.home() / ".vibetracks"


def _this_host() -> tuple[str | None, str | None]:
    """(host id, host name) from folder-sync's ~/.folder-sync/host.json, the one machine id both tools share."""

    try:
        data = json.loads((Path.home() / ".folder-sync" / "host.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, None
    host = data.get("id") if isinstance(data, dict) else None
    return (host if isinstance(host, str) and HOST_ID.match(host) else None), (data.get("name") if isinstance(data, dict) else None)


def _writer_pins() -> dict[Path, str]:
    """Space path -> pinned writer host, from config.toml's [spaces.<name>] path, writer (PEP 0011 §1)."""

    try:
        config = tomllib.loads((_config_dir() / "config.toml").read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return {}
    pins = {}
    for entry in (config.get("spaces") or {}).values():
        if isinstance(entry, dict) and isinstance(entry.get("path"), str) and isinstance(entry.get("writer"), str):
            pins[Path(os.path.expanduser(entry["path"])).resolve()] = entry["writer"]
    return pins


# ---------------------------------------------------------------- the checker


@dataclass
class Note:
    space: Path
    path: Path
    where: str
    data: dict
    in_space: bool = False


#: The same problem on more lines of one file than this is summarised, not repeated.
REPEATS = 3


class Checker:
    def __init__(self, *, strict: bool, sync: bool, now: dt.datetime, report: Report) -> None:
        self.strict = strict
        self.sync = sync
        self.now = now
        self.report = report
        self._repeats: dict[tuple[str, str], int] = {}
        self.notes: list[Note] = []
        self.context: list[Note] = []      # a space's other notes, read silently so the tree rules see them
        self.shares: list[tuple[Path, str, dict]] = []
        self.producers: dict[tuple[Path, str], list[str]] = {}
        self.seen: set[Path] = set()

    # -- entry
    def check(self, paths: list[Path], display: dict[Path, str]) -> None:
        spaces: dict[Path, list[Path]] = {}
        loose: list[Path] = []
        for path in paths:
            root = _space_root(path)
            if root is not None:
                spaces.setdefault(root, []).append(path)
                continue
            below = sorted({found.parent for name in ("space.yaml", ".folder-sync.toml") for found in path.rglob(name)
                            if "hosts" not in found.relative_to(path).parts}) if path.is_dir() else []
            if not below:
                loose.append(path)
                continue
            # a folder of spaces (~/vt, fixtures/): each space whole, and whatever lies outside them as loose files
            for space in below:
                spaces.setdefault(space, []).append(space)
                display.setdefault(space, f"{display.get(path, str(path))}/{space.relative_to(path).as_posix()}")
            for child in sorted(path.iterdir()):
                if child.name not in SKIP_DIRS and not any(child == s or child in s.parents for s in below):
                    loose.append(child)
        for root, wanted in spaces.items():
            self._check_space(root, wanted, display)
        for path in loose:
            self._check_loose(path, display.get(path, str(path)))
        self._check_tree()
        self._check_shadowed_rules()
        self._check_refs()
        self._check_kpi_layouts()
        self._check_shares()
        for (root, name), holders in sorted(self.producers.items()):
            if len(holders) > 1:
                self.report.add("warning", f"producers/{name}", f"held by {len(holders)} machines ({', '.join(holders)}): "
                                "the core reads them as two folders, the writer host's first; give each machine its "
                                "own producer folder (PEP 0011 §2.2)")

    def _where(self, root: Path, path: Path, label: str) -> str:
        try:
            rel = path.relative_to(root).as_posix()
        except ValueError:
            return str(path)
        return f"{label}/{rel}" if rel != "." else label

    # -- a space
    def _check_space(self, root: Path, wanted: list[Path], display: dict[Path, str]) -> None:
        label = display.get(root) or root.name
        whole = any(p.resolve() == root.resolve() for p in wanted)
        files = sorted({f for p in wanted for f in _walk(p)})
        self._check_names(root, files, label)
        for path in files:
            if path in self.seen:
                continue
            self.seen.add(path)
            rel = path.relative_to(root)
            self._check_space_file(root, path, rel.parts, self._where(root, path, label))
        if not whole and (root / "tracks").is_dir():
            for path in sorted((root / "tracks").glob("*.md")):
                if path in self.seen:
                    continue
                data, _ = front_matter(path.read_text(encoding="utf-8", errors="replace"))
                if isinstance(data, dict) and data.get("vibe-track") == 1:
                    self.context.append(Note(root, path, self._where(root, path, label), data, in_space=True))
        if self.sync and whole:
            self._check_sync(root, label)

    def _check_space_file(self, root: Path, path: Path, parts: tuple[str, ...], where: str) -> None:
        peer = None
        inner = parts
        if parts[0].startswith("."):
            return                                    # .folder-sync.toml (checked by --sync), editor folders
        if parts[0] == "hosts":
            if len(parts) == 4 and parts[2] == "events" and DAY_FILE.match(parts[3]):
                self.report.add("error", where, "events filed at PEP 0010's old path hosts/<host>/events/<date>.jsonl: "
                                "hosts/ is folder-sync's peers_dir, which it never publishes, so these never leave this "
                                "machine; write events/<host>/<date>.jsonl (PEP 0011 §3)")
                return
            if len(parts) < 3:
                self.report.add("warning", where, "loose file in hosts/: folder-sync keeps peers' copies at "
                                "hosts/<peer>/<path>; vt never writes here")
                return
            peer, inner = parts[1], parts[2:]
            if not HOST_ID.match(peer):
                self.report.add("warning", where, f"hosts/{peer}/ is not a machine id; vt reads peers only from "
                                "hosts/<uuid>/")
        mode = self._own_mode() if peer is None else "read"
        head = inner[0]
        if head.startswith("."):
            return
        self.report.files += 1
        if inner == ("space.yaml",):
            declared = self._check_yaml(path, where, "vt-space-1", "vt-space/1", mode)
            from .config import RESERVED_SPACES  # noqa: PLC0415

            if isinstance(declared, dict) and declared.get("name") in RESERVED_SPACES:
                self.report.add("error", where, f"name {declared['name']!r} is reserved (the owner bundle's host-local "
                                "refs are f/local/<key>); name the space something else")
        elif head == "tracks" and len(inner) == 2 and inner[1].endswith(".md"):
            data = self._check_note(path, where, mode)
            if data is not None and peer is None:
                self.notes.append(Note(root, path, where, data, in_space=True))
        elif head == "tracks":
            pass                                   # files a note points at: custom tabs, reports (names only)
        elif head == "producers":
            if len(inner) < 3:
                self.report.add("warning", where, "a producer writes inside producers/<name>/")
                return
            name = inner[1]
            holder = peer or "this machine"
            holders = self.producers.setdefault((root, name), [])
            if holder not in holders:
                holders.append(holder)
            if inner[-1] in PRODUCER_FILES and len(inner) == 3:
                self._check_producer_file(path, where, inner[-1], mode)
        elif head == "events":
            self._check_logged(path, inner, where, mode, peer, "vt-event-1", "vt-event/1", "events")
        elif head == "records":
            self._check_logged(path, inner, where, mode, peer, "vt-record-1", "vt-record/1", "records")
        elif head == "shares":
            if len(inner) == 2 and inner[1].endswith(".yaml"):
                data = self._check_yaml(path, where, "vt-share-1", "vt-share/1", mode)
                if data is not None:
                    if data.get("id") != inner[1][:-5]:
                        self.report.add("error", where, f"share id {data.get('id')!r} must equal the file name "
                                        f"{inner[1][:-5]!r}")
                    if peer is None:
                        self.shares.append((root, where, data))
            else:
                self.report.add("warning", where, "shares/ holds only shares/<id>.yaml")
        elif head == "exports":
            if len(inner) >= 3:
                self._check_bundle_file(path, inner[2:], where, mode)
        elif head == "hosts":
            self.report.add("warning", where, "a peer's copy holds its own hosts/ folder: folder-sync never publishes "
                            "peers_dir, so this file is out of place")
        elif head == "attachments":
            # PEP 0020: images and video, stored once, named by their content
            if not re.match(r"^[0-9a-f]{32}\.(png|jpg|gif|webp|mp4|webm)$", path.name):
                self.report.add("warning", where, "attachments/ holds only files vt stored, named by their content")
        elif head == "views":
            # PEP 0021: each machine's view files
            if path.suffix != ".base":
                self.report.add("warning", where, "views/ holds only the space's view files, views/<name>.base")
        elif head == "feedback":
            # PEP 0023: the space's feedback notes; a .csv here is the raw file of before, read by nothing
            if path.suffix not in (".md", ".csv") and fn.TRAIL not in path.parts:
                self.report.add("warning", where, "feedback/ holds the space's feedback notes, one .md per row")
        elif head == "releases":
            # PEP 0034: the space's release notes, one .md per release
            if path.suffix != ".md":
                self.report.add("warning", where, "releases/ holds the space's release notes, one .md per release")
        elif head == "spec":
            # PEP 0020: each machine's raw file, written by vt and by hand; vt state reports what is wrong with one
            if path.suffix != ".csv":
                self.report.add("warning", where, f"{head}/ holds only each track's raw file, {head}/<track>.csv")
        else:
            self.report.add("warning", where, "not part of a space's layout (PEP 0011 §1); vt ignores it")

    # -- outside a space
    def _check_loose(self, path: Path, label: str) -> None:
        root = path if path.is_dir() else path.parent
        files = list(_walk(path))
        self._check_names(root, files, label)
        bundle_root = next((d for d in (root, *root.parents) if (d / "bundle.json").is_file()), None)
        for file in files:
            if file in self.seen:
                continue
            self.seen.add(file)
            where = self._where(root, file, label) if path.is_dir() else label
            self.report.files += 1
            if file.name in PRODUCER_FILES:
                self._check_producer_file(file, where, file.name, self._own_mode())
            elif bundle_root is not None and file.suffix == ".json" and (
                    file.parent == bundle_root or (file.parent.name == "tracks" and file.parent.parent == bundle_root)):
                self._check_bundle_file(file, file.relative_to(bundle_root).parts, where, self._own_mode())
            elif file.suffix == ".md":
                text = file.read_text(encoding="utf-8", errors="replace")
                if re.match(r"^﻿?---\r?\n", text) and re.search(r"^vibe-track\s*:", text, re.M):
                    data = self._check_note(file, where, self._own_mode())
                    if data is not None:
                        self.notes.append(Note(file.parent, file, where, data))
            elif file.name == "space.yaml":
                self._check_yaml(file, where, "vt-space-1", "vt-space/1", self._own_mode())
            elif file.suffix in (".json", ".jsonl", ".yaml", ".yml"):
                self._check_by_schema_field(file, where)

    def _check_by_schema_field(self, path: Path, where: str) -> None:
        """A loose file is a contract only if it says so with a vt-* schema field; others are left alone."""

        text = path.read_text(encoding="utf-8", errors="replace")
        if path.suffix == ".jsonl":
            first = next((line for line in text.splitlines() if line.strip()), "")
            try:
                value = json.loads(first).get("schema")
            except (ValueError, AttributeError):
                return
            name, why = schema.contract_for(value)
            if schema.family(value) is not None:
                if name is None:
                    self.report.add("error", where, why)
                else:
                    for _ in self._check_lines(path, where, name, value, self._own_mode()):
                        pass
            return
        try:
            data = json.loads(text) if path.suffix == ".json" else _plain(yaml.safe_load(text))
        except (ValueError, yaml.YAMLError):
            return
        value = data.get("schema") if isinstance(data, dict) else None
        if schema.family(value) is not None:      # other vt-* names (kept contracts, fixtures) are left alone
            name, why = schema.contract_for(value)
            if name is None:
                self.report.add("error", where, why)
            else:
                self._validate(data, name, self._own_mode(), where)

    # -- one contract each
    def _own_mode(self) -> str:
        """This host's files: strict with --strict; otherwise "own", read mode with strict-only findings as warnings."""

        return "strict" if self.strict else "own"

    def _validate(self, data: Any, name: str, mode: str, where: str, skip: set[str] = frozenset(),
                  quiet: set[str] = frozenset()) -> bool:
        def found(which: str) -> list:
            return [e for e in schema.validator(name, which).errors(data) if e.path.split(".")[0].split("[")[0] not in skip]

        errors = found("strict" if mode == "strict" else "read")
        for error in errors[:8]:
            self.report.add("error", where, f"{error} ({'strict' if mode == 'strict' else 'read'})")
        if len(errors) > 8:
            self.report.add("error", where, f"{len(errors) - 8} more schema errors")
        if mode == "own" and not errors:
            for error in found("strict")[:8]:
                self.report.add("warning", where, f"{error} (--strict refuses it)")
        # a form the schema marks deprecated (an old file's): read in every mode, so a warning, never an error (§14)
        old = [d for d in schema.validator(name, "read").deprecations(data)
               if d.path.split(".")[0].split("[")[0] not in skip | quiet]
        for hit in old[:3]:
            self.report.add("warning", where, f"{hit} (still read)")
        if len(old) > 3:
            self.report.add("warning", where, f"{len(old) - 3} more deprecated values (still read)")
        return not errors

    def _check_yaml(self, path: Path, where: str, name: str, expect: str, mode: str) -> dict | None:
        try:
            data = _plain(yaml.safe_load(path.read_text(encoding="utf-8")))
        except (yaml.YAMLError, UnicodeDecodeError) as exc:
            self.report.add("error", where, f"not YAML: {str(exc).splitlines()[0]}")
            return None
        if not isinstance(data, dict):
            self.report.add("error", where, f"expected a {expect} mapping")
            return None
        if data.get("schema") != expect:
            got, why = schema.contract_for(data.get("schema"))
            self.report.add("error", where, why if got is None else f"expected {expect}, found {data.get('schema')}")
            return None
        self._validate(data, name, mode, where)
        return data

    def _check_note(self, path: Path, where: str, mode: str) -> dict | None:
        data, why = front_matter(path.read_text(encoding="utf-8", errors="replace"))
        if data is None:
            self.report.add("error", where, why)
            return None
        marker = data.get("vibe-track")
        if marker in OLD_MARKERS:
            self.report.add("error", where, f"vibe-track: {marker} is the retired marker; a vt-track/1 note carries "
                            "vibe-track: 1 (run the migration)")
            for key, instead in RETIRED_KEYS.items():
                if key in data:
                    self.report.add("error", where, f"{key} is retired: {instead}")
            return None
        if marker != 1:
            if isinstance(marker, int) and not isinstance(marker, bool):
                self.report.add("error", where, f"vt-track/{marker} is a version this vt does not read (it reads "
                                "vt-track/1); upgrade vt on this machine")
            else:
                self.report.add("error", where, f"not a vt-track/1 note: vibe-track is {json.dumps(marker)}, not 1")
            return None
        named: set[str] = set()
        level = "error" if mode == "strict" else "warning"
        for key, instead in RETIRED_KEYS.items():
            if key in data:
                named.add(key)
                self.report.add(level, where, f"{key} is retired: {instead}")
        kpi = data.get("vibe-kpi")
        for ref in (kpi if isinstance(kpi, list) else [kpi]):
            if isinstance(ref, str) and re.match(r"^[A-Za-z][\w.-]+:(?![\\/])", ref):
                named.add("vibe-kpi")
                self.report.add(level, where, f"vibe-kpi {ref!r}: the <importer>:<path> form is retired; point vibe-kpi "
                                "at a producer folder that writes vt-kpi/1")
        sessions = data.get("vibe-sessions")
        repos = sessions.get("repos") if isinstance(sessions, dict) else None
        for repo in repos if isinstance(repos, list) else []:
            if isinstance(repo, str) and ":" in repo:
                named.add("vibe-sessions")
                self.report.add(level, where, f"vibe-sessions.repos {repo!r}: a repos entry with a ':<path>' part is "
                                "retired (a session's cwd is the repo root, so path rules never matched); use cwds")
        # quiet: the tree check names a deprecated vibe-project once, with the parent it is read as (_check_tree)
        self._validate(data, schema.TRACK, mode, where, skip=named, quiet=set(DEPRECATED_KEYS))
        if mode == "read":
            known = set(schema.load(schema.TRACK)["properties"])
            for key in sorted(k for k in data if k.startswith("vibe-") and k not in known and k not in named):
                self.report.add("warning", where, f"unknown key {key} (a newer vt's, or a typo; --strict refuses it): "
                                "the note still loads")
        stem = path.stem
        if data.get("vibe-id") != stem:
            self.report.add("error", where, f"vibe-id {data.get('vibe-id')!r} must equal the file name {stem!r}: "
                            "ids never move, a rename changes vibe-title only")
        for key in REF_KEYS:
            for ref in _ref_strings(data.get(key)):
                if isinstance(ref, dict) and "local" in ref:
                    self.report.add("warning", where, f"{key} {{local: {ref['local']}}} resolves only on the host that "
                                    "has it, and never in an export from another")
                elif isinstance(ref, dict) and "repo" in ref:
                    self.report.add("warning", where, f"{key} {{repo: {ref['repo']}, path: {ref.get('path')}}} resolves "
                                    "only on hosts whose config.toml [repos] maps that repo")
        return data

    def _check_producer_file(self, path: Path, where: str, fname: str, mode: str) -> None:
        name = PRODUCER_FILES[fname]
        expect = name[:-2] + "/1"
        if fname.endswith(".json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (ValueError, UnicodeDecodeError) as exc:
                self.report.add("error", where, f"not JSON: {exc}")
                return
            if not isinstance(data, dict) or data.get("schema") != expect:
                got, why = schema.contract_for(data.get("schema") if isinstance(data, dict) else None)
                self.report.add("error", where, why if got is None else f"expected {expect}")
                return
            self._validate(data, name, mode, where)
            for kind in ("kpis", "gates"):
                ids = [entry.get("id") for entry in data.get(kind) or [] if isinstance(entry, dict)]
                for dup in sorted({i for i in ids if ids.count(i) > 1 and i is not None}):
                    self.report.add("warning", where, f"{kind[:-1]} {dup!r} is defined twice; readers take the first")
            return
        run_lines: dict[str, str] = {}
        for line, where_line in self._check_lines(path, where, name, expect, mode):
            if name == "vt-run-1" and isinstance(line.get("run_id"), str):
                # WHY (PEP 0011 §2.1; fix round C-15): a run is identified by (folder, run_id), so a repeated run_id is
                # two runs no reader can tell apart; a scratch runs table with one run twice read "3 runs", 0 errors
                first = run_lines.setdefault(line["run_id"], where_line)
                if first != where_line:
                    level = "error" if mode == "strict" else "warning"
                    self.report.add(level, where_line, f"run_id {line['run_id']!r} repeats line "
                                    f"{first.rsplit(':', 1)[-1]} (lines {first.rsplit(':', 1)[-1]} and "
                                    f"{where_line.rsplit(':', 1)[-1]}): a run is identified by (folder, run_id)")
            if name == "vt-kpi-point-1" and line.get("status") in UNMEASURED and line.get("value") == 0 \
                    and not isinstance(line.get("value"), bool):
                self.report.add("error", where_line, f"an unmeasured point ({line['status']}) carries value null, never 0")
            if name == "vt-kpi-point-1" and isinstance(line.get("hist"), dict):
                why = hist_problem(line["hist"])
                if why:
                    self.report.add("error" if mode == "strict" else "warning", where_line, f"hist: {why}")
            if name == "vt-need-1" and isinstance(line.get("ask"), str) and "\n" in line["ask"]:
                self.report.add("error", where_line, "ask is one line; the full question goes in question_md")
            if name == "vt-run-1":
                paths = [(line.get("items") or {}).get("path") if isinstance(line.get("items"), dict) else None]
                paths += [m.get("path") for m in line.get("media") or [] if isinstance(m, dict)]
                for value in [p for p in paths if isinstance(p, str)]:
                    if value.startswith(("/", "~")) or re.match(r"^[A-Za-z]:[\\/]", value):
                        self.report.add("warning", where_line, f"{value!r} is absolute: it shows only on its own host "
                                        "(paths in producer files are relative to the producer folder)")

    def _check_logged(self, path: Path, inner: tuple[str, ...], where: str, mode: str, peer: str | None,
                      name: str, expect: str, folder: str) -> None:
        if len(inner) != 3:
            self.report.add("error", where, f"{folder}/ holds only {folder}/<host>/<YYYY-MM-DD>.jsonl"
                            + (" and events/<host>/live.json" if folder == "events" else ""))
            return
        host, fname = inner[1], inner[2]
        if not HOST_ID.match(host):
            self.report.add("error", where, f"{folder}/{host}/ is not a machine id (the uuid in ~/.folder-sync/host.json)")
            return
        if peer is not None and host != peer:
            self.report.add("error", where, f"peer {peer}'s copy holds {host}'s {folder}: each machine writes only its own folder")
        if folder == "events" and fname == "live.json":
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (ValueError, UnicodeDecodeError) as exc:
                self.report.add("error", where, f"not JSON: {exc}")
                return
            if not isinstance(data, dict) or data.get("schema") != "vt-live/1":
                got, why = schema.contract_for(data.get("schema") if isinstance(data, dict) else None)
                self.report.add("error", where, why if got is None else "expected vt-live/1")
                return
            if self._validate(data, "vt-live-1", mode, where):
                if data.get("host") != host:
                    self.report.add("error", where, f"host {data.get('host')} must equal its folder {host}")
                self._future(data, where)
            return
        day = DAY_FILE.match(fname)
        if not day:
            self.report.add("error", where, f"a {folder} file is named <YYYY-MM-DD>.jsonl (UTC day; <date>.1.jsonl past 4 MB)")
            return
        seen: set[str] = set()
        known = schema.known_types(name)
        file_day = dt.date.fromisoformat(day.group(1))
        for line, where_line in self._check_lines(path, where, name, expect, mode, types=known):
            if line.get("host") != host:
                self.report.add("error", where_line, f"host {line.get('host')} must equal its folder {host}")
            key = line.get("id")
            if key in seen:
                self.report.add("warning", where_line, f"id {key!r} repeats: readers keep the first line for "
                                "(host, id)")
            seen.add(key)
            if self.sync and isinstance(line.get("ts"), str):
                try:
                    line_day = rules.parse_ts(line["ts"]).astimezone(dt.timezone.utc).date()
                except ValueError:
                    continue
                if abs((line_day - file_day).days) > 1:
                    self.report.add("warning", where_line, f"ts {line['ts']} is filed under {file_day}: readers use "
                                    "file names to skip days, with a day of slack")
        if self.sync and path.stat().st_size > ROLL_BYTES:
            self.report.add("warning", where, "past 4 MB: roll to <date>.1.jsonl (folder-sync re-uploads the whole file)")

    def _check_lines(self, path: Path, where: str, name: str, expect: str, mode: str,
                     types: frozenset[str] | None = None) -> Iterable[tuple[dict, str]]:
        """Yields each valid line; reports the rest. A torn last line is skipped and counted, never fatal."""

        raw = path.read_bytes()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            self.report.add("error", where, f"not UTF-8: {exc}")
            return
        lines = text.split("\n")
        torn = bool(lines and lines[-1].strip())
        if not lines[-1].strip():
            lines = lines[:-1]
        for number, body in enumerate(lines, start=1):
            where_line = f"{where}:{number}"
            if torn and number == len(lines):
                self.report.torn += 1
                self.report.add("warning", where_line, "last line has no newline (a write in progress?): skipped")
                break
            if not body.strip():
                continue
            self.report.lines += 1
            try:
                line = json.loads(body)
            except ValueError as exc:
                self.report.add("error", where_line, f"not JSON: {exc}")
                continue
            if not isinstance(line, dict):
                self.report.add("error", where_line, "a line is one JSON object")
                continue
            if line.get("schema") != expect:
                got, why = schema.contract_for(line.get("schema"))
                self.report.add("error", where_line, why if got is None else f"expected {expect}, found {line.get('schema')}")
                continue
            if types is not None and line.get("type") not in types:
                if mode == "read":
                    self.report.newer += 1   # PEP 0011 §2: a newer peer's type is skipped and counted, never fatal
                    continue
                level = "error" if mode == "strict" else "warning"
                self._line(level, where, where_line, f"{level}:an unknown {expect} type",
                           f"unknown {expect} type {line.get('type')!r} ({'strict' if mode == 'strict' else '--strict refuses it'}); "
                           f"this vt knows {', '.join(sorted(types))}")
                continue
            if not self._validate(line, name, mode, where_line):
                continue
            self._future(line, where_line, where)
            yield line, where_line
        self._flush_repeats(where)

    def _line(self, level: str, file_where: str, where: str, kind: str, what: str) -> None:
        """A per-line problem: the first few of a kind in one file are shown, the rest counted."""

        seen = self._repeats[(file_where, kind)] = self._repeats.get((file_where, kind), 0) + 1
        if seen <= REPEATS:
            self.report.add(level, where, what)

    def _flush_repeats(self, file_where: str) -> None:
        for (where, kind), seen in sorted(self._repeats.items()):
            if where == file_where and seen > REPEATS:
                level = "error" if kind.startswith("error:") else "warning"
                self.report.add(level, file_where, f"{seen - REPEATS} more lines: {kind.split(':', 1)[1]}")

    def _future(self, line: dict, where: str, file_where: str | None = None) -> None:
        for key, value in _times(line):
            try:
                when = rules.parse_ts(value)
            except ValueError:
                continue
            if when > self.now + FUTURE_SLACK:
                self._line("error", file_where or where, where, "error:a time more than 2 minutes in the future",
                           f"{key} {value} is more than 2 minutes in the future")

    def _check_bundle_file(self, path: Path, parts: tuple[str, ...], where: str, mode: str) -> None:
        if len(parts) == 1 and parts[0] in BUNDLE_FILES:
            name = BUNDLE_FILES[parts[0]]
        elif len(parts) == 2 and parts[0] == "tracks" and parts[1].endswith(".json"):
            name = "vt-state-track-1"
        else:
            return                                    # evidence/… copies, served as files
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            self.report.add("error", where, f"not JSON: {exc}")
            return
        expect = {"vt-bundle-1": "vt-bundle/1", "vt-state-1": "vt-state/1", "vt-state-track-1": "vt-state-track/1"}[name]
        if not isinstance(data, dict) or data.get("schema") != expect:
            got, why = schema.contract_for(data.get("schema") if isinstance(data, dict) else None)
            self.report.add("error", where, why if got is None else f"expected {expect}")
            return
        if not self._validate(data, name, mode, where):
            return
        root = path.parent if len(parts) == 1 else path.parent.parent
        if name == "vt-state-1":
            for summary in data.get("tracks", []):
                detail = root / summary["detail"]
                if not detail.is_file():
                    self.report.add("error", where, f"track {summary['id']}: detail {summary['detail']} is not in the bundle")
                    continue
                try:
                    track = json.loads(detail.read_text(encoding="utf-8"))
                except ValueError:
                    continue
                if isinstance(track, dict) and not schema.json_equal(track.get("summary"), summary):
                    self.report.add("error", where, f"track {summary['id']}: {summary['detail']}'s summary differs from "
                                    "state.json's")
        elif name == "vt-state-track-1" and data.get("id") != Path(parts[-1]).stem:
            self.report.add("error", where, f"id {data.get('id')!r} must equal the file name {Path(parts[-1]).stem!r}")

    # -- names, tree, shares, sync
    def _check_names(self, root: Path, files: list[Path], label: str) -> None:
        seen_dirs: dict[Path, dict[str, str]] = {}
        for path in files:
            try:
                parts = path.relative_to(root).parts
            except ValueError:
                parts = (path.name,)
            parent = root
            for part in parts:
                bad = WINDOWS_BAD.search(part) or WINDOWS_RESERVED.match(part) or part.endswith((" ", "."))
                folded = seen_dirs.setdefault(parent, {})
                if bad and part not in folded.values():
                    self.report.add("error", self._where(root, parent / part, label),
                                    f"{part!r} is not a legal file name on Windows (no :<>\"|?*\\, control "
                                    "characters, reserved names, or a trailing dot or space)")
                other = folded.get(part.lower())
                if other is not None and other != part:
                    self.report.add("error", self._where(root, parent / part, label),
                                    f"{part!r} and {other!r} differ only in case: one file on Windows and macOS")
                folded.setdefault(part.lower(), part)
                parent = parent / part
            if self.sync and len("/".join(parts)) > REL_MAX:
                self.report.add("warning", self._where(root, path, label), f"path longer than {REL_MAX} characters: no "
                                "room for hosts/<uuid>/ under a Windows profile")

    def _check_tree(self) -> None:
        everything = self.notes + self.context
        by_id: dict[str, list[Note]] = {}
        for note in everything:
            by_id.setdefault(note.data.get("vibe-id"), []).append(note)
        for track, notes in by_id.items():
            if len(notes) > 1:
                for note in (n for n in notes if n in self.notes):
                    others = ", ".join(n.where for n in notes if n is not note)
                    self.report.add("error", note.where, f"track id {track!r} is also used by {others}: ids are unique "
                                    "across spaces")
        index = {(n.space, n.data.get("vibe-id")): n for n in everything}
        titles: dict[Path, dict[str, Any]] = {}
        for n in everything:
            titles.setdefault(n.space, {})[n.data.get("vibe-id")] = n.data.get("vibe-title")
        # Each note's parent as vt state reads it: vibe-parent, else what a deprecated vibe-project names (§14)
        parents: dict[int, str | None] = {}
        for note in everything:
            parent = note.data.get("vibe-parent")
            if "vibe-project" in note.data:
                mine = note in self.notes
                if parent is not None:
                    if mine:
                        self.report.add("warning", note.where, f"vibe-project {note.data['vibe-project']!r} is deprecated "
                                        f"and ignored: vibe-parent {parent} says where this track sits; remove it")
                else:
                    parent, why = legacy_parent(note.data["vibe-project"], note.data.get("vibe-id"), titles[note.space])
                    if mine:
                        self.report.add("warning", note.where, why)
            parents[id(note)] = parent
        for note in self.notes:
            parent = parents[id(note)]
            if parent is not None and (note.space, parent) not in index:
                elsewhere = [n.where for n in by_id.get(parent, [])]
                self.report.add("error", note.where, f"vibe-parent {parent!r} is not a track in this space"
                                + (f" (it is in {elsewhere[0]}; a parent is in the same space)" if elsewhere else ""))
            chain, cursor = [note.data.get("vibe-id")], parent
            while cursor is not None and (note.space, cursor) in index:
                if cursor in chain:
                    self.report.add("error", note.where, f"vibe-parent cycle: {' → '.join(chain + [cursor])}")
                    break
                chain.append(cursor)
                cursor = parents[id(index[(note.space, cursor)])]
        children: dict[tuple[Path, str], list[str]] = {}
        for note in everything:
            if parents[id(note)]:
                children.setdefault((note.space, parents[id(note)]), []).append(note.data.get("vibe-id"))

        def subtree(space: Path, track: str) -> set[str]:
            out, todo = set(), [track]
            while todo:
                for child in children.get((space, todo.pop()), []):
                    if child not in out:
                        out.add(child)
                        todo.append(child)
            return out

        for note in self.notes:
            refs = [c for c in note.data.get("vibe-done-when") or [] if isinstance(c, str)]
            if isinstance(note.data.get("vibe-headline"), str):
                refs.append(note.data["vibe-headline"])
            below = None
            for ref in refs:
                match = re.search(r" in ([a-z0-9][a-z0-9-]{0,62})$", ref)
                if not match:
                    continue
                below = subtree(note.space, note.data.get("vibe-id")) if below is None else below
                if match.group(1) not in below:
                    self.report.add("error", note.where, f"{ref!r}: {match.group(1)!r} is not inside this track's "
                                    "subtree (a track reads a number from one of its own sub-tracks)")
        self._children = children
        self._parents = parents

    def _check_shadowed_rules(self) -> None:
        """A ``vibe-sessions`` rule another track declares identically at the same depth can never join a session:
        the join's tie-break (the deepest track, then the longest pattern, then the track id; PEP 0011 §2.4) always
        gives it to the first id. Each losing note gets a warning naming the winner.

        WHY (polish round K-13): a top-level track added the repo and cwd another top-level track already declared;
        every session of that repo joined the other one, and the added rules joined none, with nothing said."""

        from ..activity.join import RULE_KINDS, parse_rules  # noqa: PLC0415

        everything = self.notes + self.context
        index = {(n.space, n.data.get("vibe-id")): n for n in everything}

        # the parents _check_tree read (vibe-parent, or a deprecated vibe-project's), so a depth is vt state's depth
        parents = getattr(self, "_parents", {})
        parent_of = lambda note: parents.get(id(note), note.data.get("vibe-parent"))  # noqa: E731

        def depth(note: Note) -> int:
            n, cursor, seen = 0, parent_of(note), {note.data.get("vibe-id")}
            while cursor is not None and (note.space, cursor) in index and cursor not in seen:
                seen.add(cursor)
                n, cursor = n + 1, parent_of(index[(note.space, cursor)])
            return n

        claims: dict[tuple[str, str, int], list[Note]] = {}
        for note in everything:
            tid = note.data.get("vibe-id")
            if not isinstance(tid, str):
                continue
            rules_ = parse_rules(tid, note.data.get("vibe-sessions"), depth(note))
            for _by, key in RULE_KINDS:
                for value in sorted(set(getattr(rules_, key))):
                    same = value.casefold() if key == "titles" else value
                    claims.setdefault((key, same, rules_.depth), []).append(note)
        for (key, value, level), notes in sorted(claims.items(), key=lambda pair: pair[0][:2]):
            ids = sorted({n.data["vibe-id"] for n in notes})
            if len(ids) < 2:
                continue
            winner = ids[0]
            for note in notes:
                if note in self.notes and note.data["vibe-id"] != winner:
                    self.report.add("warning", note.where, f"vibe-sessions {key} {value!r} is also declared by {winner} "
                                    f"at the same depth ({level}): the join's tie-break (depth, then pattern length, then "
                                    f"track id) always picks {winner}, so this rule never joins a session to "
                                    f"{note.data['vibe-id']}; drop it here, or move one track (PEP 0011 §2.4)")

    def _check_refs(self) -> None:
        """A plain ref in a note is relative to the space root; one that isn't there is shown, so a typo never
        silently draws nothing."""

        for note in self.notes:
            if not note.in_space:
                continue
            for key in REF_KEYS:
                for ref in _ref_strings(note.data.get(key)):
                    if isinstance(ref, str) and not re.search(r"[*?\[]", ref) and not (note.space / ref).exists():
                        self.report.add("warning", note.where, f"{key} {ref!r} is not in this space")

    def _check_kpi_layouts(self) -> None:
        """``vibe-kpi-layout`` (PEP 0014): its shape is the schema's; here, what the schema cannot say. A KPI listed
        twice keeps its first place (vt state says so on the page too), so the second is a warning naming both."""

        for note in self.notes:
            layout = note.data.get("vibe-kpi-layout")
            if not isinstance(layout, dict) or not isinstance(layout.get("groups"), list):
                continue
            seen: dict[str, str] = {}
            for group in layout["groups"]:
                if not isinstance(group, dict):
                    continue
                places = [(str(group.get("title")), group.get("kpis"))]
                places += [(f"{group.get('title')} › {sub.get('title')}", sub.get("kpis"))
                           for sub in group.get("groups") or [] if isinstance(sub, dict)]
                for where, entries in places:
                    for item in entries if isinstance(entries, list) else []:
                        kid = item.get("id") if isinstance(item, dict) else item
                        if not isinstance(kid, str):
                            continue
                        if kid in seen:
                            self.report.add("warning", note.where, f"vibe-kpi-layout lists {kid} twice ({seen[kid]}, "
                                            f"{where}): the first place is kept")
                        else:
                            seen[kid] = where

    def _check_shares(self) -> None:
        children = getattr(self, "_children", {})
        everything = self.notes + self.context
        ids = {(n.space, n.data.get("vibe-id")) for n in everything}
        anywhere = {n.data.get("vibe-id") for n in everything}
        for space, where, share in self.shares:
            listed = [t for t in share.get("tracks") or [] if isinstance(t, str)]
            for track in listed:
                if (space, track) in ids:
                    continue
                if track in anywhere:
                    # WHY a note, not an error: a home space's share may name any space's track (that is how
                    # shares/me.yaml shows the owner everything, PEP 0011). check does not know which space is home.
                    self.report.add("note", where, f"track {track!r} is in another space: fine in the home space; "
                                    "any other space's share may name only its own tracks")
                elif any(n.space == space for n in everything):
                    self.report.add("warning", where, f"track {track!r} is not a track here")
            audience = share.get("audience") or {}
            if audience.get("public") or audience.get("domains"):
                for track in listed:
                    for child in children.get((space, track), []):
                        if child not in listed:
                            self.report.add("warning", where, f"{track!r} has a child {child!r} this share does not "
                                            "list: a public or company page never gains a track silently")

    def _check_sync(self, root: Path, label: str) -> None:
        config = root / ".folder-sync.toml"
        if not config.is_file():
            self.report.add("warning", label, "no .folder-sync.toml: this space is not a folder-sync project yet")
        else:
            try:
                peers_dir = tomllib.loads(config.read_text(encoding="utf-8")).get("peers_dir", "hosts")
            except tomllib.TOMLDecodeError as exc:
                self.report.add("error", f"{label}/.folder-sync.toml", f"not TOML: {exc}")
                peers_dir = "hosts"
            if peers_dir != "hosts":
                self.report.add("error", f"{label}/.folder-sync.toml", f"peers_dir is {peers_dir!r}: vt reads peers' "
                                "copies under hosts/, so set peers_dir = \"hosts\"")
        writer = _writer_pins().get(root.resolve())
        host, _name = _this_host()
        if writer is None or host is None:
            self.report.add("note", label, "single-writer rule not checked: "
                            + ("no writer pinned for this space in config.toml" if writer is None
                               else "no machine id in ~/.folder-sync/host.json"))
            return
        if writer == host:
            return
        for rel, instead in (("space.yaml", "the writer host writes space.yaml"),):
            if (root / rel).is_file():
                self.report.add("error", f"{label}/{rel}", f"this machine is not the writer host ({writer}); {instead}")
        for note in sorted((root / "tracks").glob("*.md")) if (root / "tracks").is_dir() else []:
            self.report.add("error", f"{label}/tracks/{note.name}", f"this machine is not the writer host ({writer}): "
                            "propose a note with `vt new`, change one with `vt set`")
        for share in sorted((root / "shares").glob("*.yaml")) if (root / "shares").is_dir() else []:
            self.report.add("error", f"{label}/shares/{share.name}", f"this machine is not the writer host ({writer}); "
                            "shares are written there")


# ---------------------------------------------------------------- --summary


def _read_jsonl(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    out = []
    text = path.read_text(encoding="utf-8")
    lines = text.split("\n")
    if lines and lines[-1].strip():
        lines = lines[:-1]                            # torn last line: skipped, as readers do
    for body in lines:
        try:
            line = json.loads(body) if body.strip() else None
        except ValueError:
            continue
        if isinstance(line, dict):
            out.append(line)
    return out


def summarize(folder: Path, now: dt.datetime, label: str | None = None) -> dict[str, Any]:
    """The producer folder at a glance (PEP 0011 §7, ``--summary``)."""

    try:
        catalog = json.loads((folder / "kpi_catalog.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        catalog = {}
    series = [p for p in _read_jsonl(folder / "kpi_series.jsonl") if isinstance(p.get("t"), str)]
    runs = _read_jsonl(folder / "runs_table.jsonl")
    needs = [n for n in _read_jsonl(folder / "needs.jsonl") if isinstance(n.get("t"), str) and "id" in n]
    cut = now - dt.timedelta(days=rules.WINDOW_D)
    kpis = []
    for kpi in catalog.get("kpis") or []:
        if not isinstance(kpi, dict) or kpi.get("level") not in (0, 1):
            continue
        points = rules.headline_points(series, kpi["id"], kpi.get("headline_role"))
        latest = points[-1] if points else None
        row = {"id": kpi["id"], "level": kpi["level"], "unit": kpi.get("unit"), "direction": kpi.get("direction"),
               "headline_role": kpi.get("headline_role"),
               "latest": {"t": latest["t"], "value": latest["value"]} if latest else None,
               "points": len(points), "points_7d": sum(1 for p in points if rules.parse_ts(p["t"]) >= cut)}
        facet = rules.lines_facet(kpi)
        if facet:
            # VT-076: each line of a lines KPI, so a lane proves every line is tracking, not only the whole KPI
            row["lines_by"], row["lines"] = facet, []
            for value in rules.line_values(kpi, series)[:rules.LINES_CAP]:
                mine = rules.line_points(series, kpi["id"], facet, value, kpi.get("headline_role"))
                row["lines"].append({"value": value, "latest": {"t": mine[-1]["t"], "value": mine[-1]["value"]} if mine
                                     else None, "points": len(mine),
                                     "points_7d": sum(1 for p in mine if rules.parse_ts(p["t"]) >= cut)})
        kpis.append(row)
    latest_needs = rules.latest_needs(needs)
    return {"folder": label or str(folder), "newest_t": rules.last_producer_write(series, runs, needs),
            "generated_at": catalog.get("generated_at"), "kpis": kpis,
            "gates": rules.gate_verdicts(catalog, series) if catalog else [],
            "needs": rules.need_counts(latest_needs, now), "series": len(series), "runs": len(runs),
            "needs_lines": len(needs)}


def _format_summary(summary: dict) -> str:
    lines = [f"summary {summary['folder']}",
             f"  newest t   {summary['newest_t'] or 'none'}  (series, runs and needs; never generated_at)"]
    for kpi in summary["kpis"]:
        latest = kpi["latest"]
        value = (f"one line per {kpi['lines_by']}, no whole point" if latest is None and kpi.get("lines_by")
                 else "no headline point yet" if latest is None
                 else f"{latest['value']:g}{(' ' + kpi['unit']) if kpi['unit'] else ''} at {latest['t']}")
        role = f" (role {kpi['headline_role']})" if kpi["headline_role"] else ""
        lines.append(f"  L{kpi['level']} {kpi['id']:<18} {value} · {kpi['points']} points, {kpi['points_7d']} in the last "
                     f"{rules.WINDOW_D} d{role}")
        for line in kpi.get("lines") or []:
            at = line["latest"]
            said = "not measured" if at is None else f"{at['value']:g}{(' ' + kpi['unit']) if kpi['unit'] else ''} at {at['t']}"
            lines.append(f"     {kpi['lines_by']} {line['value']}: {said} · {line['points']} points, {line['points_7d']} "
                         f"in the last {rules.WINDOW_D} d")
    for gate in summary["gates"]:
        verdict = {True: "pass", False: "fail", None: "not evaluated"}[gate["pass"]]
        lines.append(f"  gate {gate['id']:<16} {verdict}" + (f" ({gate['t']})" if gate["t"] else "")
                     + (" · the worst of its lines: " + ", ".join(
                         f"{line['value']} {({True: 'pass', False: 'fail', None: 'not evaluated'})[line['pass']]}"
                         for line in gate["lines"]) if gate.get("lines") else "")
                     # K-03: the worst of one instant's sliced evaluations, the failing slices named
                     + (f" · {len(gate['slices']['fail'])} of {gate['slices']['of']} slices fail: "
                        + ", ".join(rules.slice_name(cut) for cut in gate["slices"]["fail"])
                        if gate.get("slices") and gate["slices"]["fail"] else ""))
    needs = summary["needs"]
    lines.append(f"  needs      waiting on you {needs['waiting_on_you']} (blocking {needs['blocking']}, no default "
                 f"{needs['no_default']}, waiting {needs['waiting']}) · defaulted {needs['defaulted']} · answered "
                 f"{needs['answered']} · done {needs['done']} (the producer's lines; answer records are not read here)")
    lines.append(f"  lines      {summary['series']} series · {summary['runs']} runs · {summary['needs_lines']} needs")
    return "\n".join(lines)


def _producer_folders(paths: list[Path]) -> list[Path]:
    out = []
    for path in paths:
        if path.is_file():
            path = path.parent
        candidates = [path, *sorted(p.parent for name in PRODUCER_FILES for p in path.rglob(name))] if path.is_dir() else []
        for folder in candidates:
            if any((folder / name).is_file() for name in PRODUCER_FILES) and folder not in out:
                out.append(folder)
    return out


# ---------------------------------------------------------------- --publishable

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
SAFE_EMAIL = re.compile(r"@(?:[\w-]+\.)*(?:example\.(?:com|org|net)|example|invalid|test|localhost)$|^(?:no-?reply)@|"
                        r"@users\.noreply\.github\.com$", re.I)
#: An absolute home path: /home/<user>, /Users/<user>, C:\\Users\\<user> (also JSON-escaped). Not spaces/home/x.
HOME_PATH = re.compile(r"(?:(?<![\w./~-])/home/|(?<![\w./~-])/Users/|\b[A-Za-z]:\\\\?Users\\\\?)([A-Za-z0-9._-]+)")
#: Placeholder user names the synthetic fixtures and docs use; any other user's home path is private.
PLACEHOLDER_USERS = {"fix", "me", "someone", "user", "you", "example", "runner", "name", "alice", "bob"}


def _terms() -> tuple[list[tuple[str, str]], list[str]]:
    """(private terms with their kind, allowed substrings): from this machine and the optional deny/allow files."""

    terms: list[tuple[str, str]] = []
    home = str(Path.home())
    if len(home) > 1:
        terms.append((home + "/", "this machine's home path"))
    host, name = _this_host()
    if host:
        terms.append((host, "this machine's id"))
    for machine in {name, socket.gethostname()}:
        if machine and len(machine) >= 5:
            terms.append((machine, "this machine's name"))
    allowed: list[str] = []
    for fname, sink in (("publishable-deny.txt", "deny"), ("publishable-allow.txt", "allow")):
        try:
            text = (_config_dir() / fname).read_text(encoding="utf-8")
        except OSError:
            continue
        for raw in text.splitlines():
            entry = raw.split("#", 1)[0].strip()
            if entry:
                (terms.append((entry, "a private term (publishable-deny.txt)")) if sink == "deny" else allowed.append(entry))
    return terms, allowed


def _hits(text: str, terms: list[tuple[str, str]], allowed: list[str]) -> list[tuple[str, str]]:
    found = []
    lowered = text.lower()
    for term, kind in terms:
        if term.lower() in lowered:
            found.append((kind, term))
    for match in HOME_PATH.finditer(text):
        if match.group(1).lower() not in PLACEHOLDER_USERS:
            found.append(("a home path", match.group(0)))
    for match in EMAIL.finditer(text):
        if not SAFE_EMAIL.search(match.group(0)):
            found.append(("an email address", match.group(0)))
    return [(kind, value) for kind, value in found if not any(a.lower() in value.lower() or value.lower() in a.lower()
                                                               for a in allowed)]


def publishable(paths: list[Path], report: Report, cap: int = 60) -> None:
    """Fails on private paths, names, emails or machine ids in the tree and its whole git history (PEP 0011 §9)."""

    terms, allowed = _terms()
    shown = 0

    def add(where: str, kind: str, value: str) -> None:
        nonlocal shown
        if shown < cap:
            report.add("error", where, f"{kind}: {value!r}")
        shown += 1

    for path in paths:
        top = subprocess.run(["git", "-C", str(path if path.is_dir() else path.parent), "rev-parse", "--show-toplevel"],
                             capture_output=True, text=True)
        if top.returncode == 0:
            repo = Path(top.stdout.strip())
            listed = subprocess.run(["git", "-C", str(repo), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                                    capture_output=True, check=True).stdout.decode("utf-8", "replace").split("\0")
            files = [repo / name for name in listed if name]
        else:
            repo, files = None, list(_walk(path))
        for file in files:
            if not file.is_file():
                continue
            report.files += 1
            text = file.read_bytes().decode("utf-8", "replace")
            rel = file.relative_to(repo).as_posix() if repo else str(file)
            for kind, value in _hits(rel, terms, allowed):
                add(rel, f"{kind} in the file name", value)
            for number, line in enumerate(text.splitlines(), start=1):
                for kind, value in _hits(line, terms, allowed):
                    add(f"{rel}:{number}", kind, value)
        if repo is None:
            continue
        log = subprocess.Popen(["git", "-C", str(repo), "log", "--all", "-p", "--no-color", "--no-ext-diff",
                                "--format=commit %H%nAuthor: %an <%ae>%nCommitter: %cn <%ce>%n%n%B"],
                               stdout=subprocess.PIPE)
        commit, current = "", ""
        assert log.stdout is not None
        for raw in log.stdout:
            line = raw.decode("utf-8", "replace").rstrip("\n")
            if line.startswith("commit ") and len(line) == 47:
                commit, current = line[7:19], ""
                continue
            if line.startswith("diff --git "):
                current = line.split(" b/", 1)[-1]
            if line.startswith(("index ", "@@")) or re.match(r"^(\+\+\+|---) (a/|b/|/dev/null)", line):
                continue
            for kind, value in _hits(line, terms, allowed):
                add(f"git log {commit}" + (f" {current}" if current else ""), f"{kind} in history", value)
        log.wait()
    if shown > cap:
        report.add("error", "publishable", f"{shown - cap} more hits not shown")


def _check_config(report: Report) -> None:
    """This machine's config.toml: a space may not take a reserved name (``local``: the owner bundle's host-local refs
    are ``f/local/<key>``, which ``f/<space>/…`` of a space so named would shadow; PEP 0011 contract B)."""

    from .config import space_name_problem  # noqa: PLC0415

    try:
        data = tomllib.loads((_config_dir() / "config.toml").read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return
    for name in sorted((data.get("spaces") or {}) if isinstance(data.get("spaces"), dict) else {}):
        problem = space_name_problem(str(name))
        if problem:
            report.add("error", f"config.toml [spaces.{name}]", problem)


def _check_spool(report: Report) -> None:
    """This machine's pytest spool: files ``vt ingest`` could not file under any track are kept 7 days and counted here
    (docs/peps/0012 §2.4), so a recorder whose runs go nowhere is seen, never silent."""

    from ..spec.spool import unmatched_files  # noqa: PLC0415

    found = unmatched_files()
    if found:
        report.add("warning", "spool/pytest", f"{len(found)} pytest spool file(s) matched no track (no vibe-spec repo "
                   f"and suite start covers them); kept 7 days in {found[0].parent}: {', '.join(p.name for p in found[:3])}"
                   + (f" and {len(found) - 3} more" if len(found) > 3 else ""))


# ---------------------------------------------------------------- the command


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vt check", description=(
        "Check spaces, notes, producer folders and bundles against the vt-*/1 contracts (docs/peps/0011). "
        "Exit 1 on any error."))
    parser.add_argument("paths", nargs="*", help="spaces, files or folders (default: the current folder)")
    parser.add_argument("--strict", action="store_true", help="strict schemas on this host's files (peers' copies "
                        "under hosts/<peer>/ are always read in read mode)")
    parser.add_argument("--summary", action="store_true", help="print each producer folder's latest L0/L1 values, "
                        "points, gate verdicts, needs groups and newest t")
    parser.add_argument("--sync", action="store_true", help="also check folder-sync's rules: peers_dir, the single "
                        "writer, day files, path lengths")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--publishable", action="store_true", help="fail on private paths, names, emails or machine "
                      "ids in the tree and in git log --all -p")
    mode.add_argument("--onboarding", action="store_true", help="check the New Track Report for locally created "
                      "tracks after their grace period (default 24 hours). With paths, check those track folders. "
                      "A regular check of a track folder also checks its report")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    parser.add_argument("--now", help="evaluate time rules at this RFC 3339 time (default: now)")
    return parser


def _check_onboarding(report: Report, now: dt.datetime, folders: list[Path], *, explicit: bool) -> None:
    from . import boxes, config, onboarding  # noqa: PLC0415

    if explicit:
        report.onboarding = []
    try:
        findings = onboarding.inspect(_config_dir(), now, folders, explicit=explicit)
    except (boxes.TreeError, config.ConfigError, OSError, UnicodeError) as error:
        report.add("error", "onboarding", str(error))
        return
    if findings:
        report.onboarding = [finding.as_dict() for finding in findings]
    for finding in findings:
        if finding.status in ("missing", "invalid"):
            report.add("error", finding.track, finding.message)


def run(argv: list[str] | None = None) -> tuple[int, Report, argparse.Namespace]:
    args = build_parser().parse_args(argv)
    now = rules.parse_ts(args.now) if args.now else dt.datetime.now(dt.timezone.utc)
    report = Report()
    if args.onboarding:
        _check_onboarding(report, now, [Path(path).expanduser().resolve() for path in args.paths], explicit=True)
        return (0 if report.ok else 1), report, args
    raw = args.paths or ["."]
    paths, display = [], {}
    for given in raw:
        path = Path(os.path.expanduser(given))
        if not path.exists():
            report.add("error", given, "no such file or folder")
            continue
        paths.append(path.resolve())
        display[path.resolve()] = given.rstrip("/") or given
    if args.publishable:
        publishable(paths, report)
    else:
        _check_config(report)
        _check_spool(report)
        Checker(strict=args.strict, sync=args.sync, now=now, report=report).check(paths, display)
        _check_onboarding(report, now, [path for path in paths if path.is_dir()], explicit=False)
        if args.summary:
            for folder in _producer_folders(paths):
                label = display.get(folder) or next((f"{display[p]}/{folder.relative_to(p).as_posix()}"
                                                     for p in paths if p in folder.parents), str(folder))
                report.summaries.append(summarize(folder, now, label))
    return (0 if report.ok else 1), report, args


def main(argv: list[str] | None = None) -> int:
    code, report, args = run(argv)
    if args.json:
        print(json.dumps(report.as_dict(), indent=1, ensure_ascii=False))
        return code
    for problem in report.problems:
        print(f"{problem.level:<7} {problem.where}: {problem.what}")
    findings = report.onboarding or []
    for finding in findings:
        if finding["status"] == "pending":
            print(f"pending {finding['track']}: New Track Report due {finding['due_at']}")
        elif finding["status"] == "ready":
            print(f"ready   {finding['track']}: {finding['href']}")
    if args.onboarding:
        print(f"vt check: {len(findings)} track(s) checked for a New Track Report · {report.count('error')} errors")
        return code
    for summary in report.summaries:
        print(_format_summary(summary))
    newer = f" · {report.newer} line{'s' if report.newer != 1 else ''} newer than this vt (skipped)" if report.newer else ""
    torn = f" · {report.torn} torn" if report.torn else ""
    print(f"vt check: {report.files} files, {report.lines} lines · {report.count('error')} errors · "
          f"{report.count('warning')} warnings{newer}{torn}" + (" · publishable scan" if args.publishable else ""))
    return code


if __name__ == "__main__":   # pragma: no cover
    sys.exit(main())
