"""``GET api/vault/properties``, ``api/vault/property-values`` and ``api/vault/links``: what a note's Properties panel and `[[` completion
need of the whole vault (PEP 0023), beside views/vault.py's resolve and file.

    GET api/vault/properties                    {types, keys: [{key, type, count}]}
    GET api/vault/property-values?key=<k>       ["value", ...]        the key's values across the vault, most frequent first
    GET api/vault/links?q=<words>               [{target, label, detail}, ...]   at most 12

Zach, 2026-10-31: in Obsidian a property is edited in place and raw YAML shows only in Source mode. The viewer cannot know the vault's
types or what its other notes say, so the host does. The same owner-only, loopback, inside-the-vault rules as vault.py: nothing is read
through a symlink or from a dot folder.

**One index.** Every note's front matter and inline `#tags`, read once and refreshed by mtime (only the notes that moved are read again).
WHY a child process and PyYAML's C loader: a vault has tens of thousands of notes, and a scan in vt serve's own process gives up the GIL
at each file to a pass that keeps it for 5 ms (vault.py measured the same). The child is given what the index knows, stats every note,
and answers with the ones that changed. WHY the answers are built when the index is, not per request: a request then only orders and
serialises, which is what keeps a warm answer in milliseconds on a vault of 22,000 notes.

Obsidian's order for the keys of an empty query (the Properties view): a key with an assigned type first, in types.json order, then the
rest by how many notes hold it, then by name. A type no one assigned is inferred from what the key mostly holds: a list is multitext,
`tags` and `aliases` are themselves, true/false a checkbox, a number a number, YYYY-MM-DD a date, YYYY-MM-DDTHH:MM (no seconds, as
Obsidian writes it) a datetime, anything else text.
"""

from __future__ import annotations

import heapq
import json
import re
import subprocess
import sys
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from ..core import properties as types_file
from .vault import FRESH_S

LINKS_MAX = 12
#: A suggestion list is a menu, not a table: a key like `source` holds a different value in every note.
VALUES_MAX = 2000
QUERY_MAX = 200

#: Runs in a child process, never imported. stdin: {path: mtime_ns} of what the index holds. stdout: {"changed": {path: [mtime_ns,
#: front matter, inline tags]}, "gone": [path]}. YAML timestamps stay text (a date is YYYY-MM-DD as written, never a date object that
#: would print another way); a malformed note has no front matter and still has its tags; one bad note never fails the scan.
SCAN = r'''
import json, os, re, sys
import yaml
root = sys.argv[1]
known = json.load(sys.stdin)

class Loader(getattr(yaml, "CSafeLoader", yaml.SafeLoader)):
    pass
Loader.yaml_implicit_resolvers = {
    ch: [(tag, rx) for tag, rx in rules if tag != "tag:yaml.org,2002:timestamp"]
    for ch, rules in Loader.yaml_implicit_resolvers.items()}

FRONT = re.compile(r"\A\ufeff?---[ \t]*\r?\n(.*?)\r?\n(?:---|\.\.\.)[ \t]*(?:\r?\n|\Z)", re.S)
FENCE = re.compile(r"^[ \t]*(```|~~~).*?^[ \t]*\1[ \t]*$", re.S | re.M)
INLINE = re.compile(r"`[^`\n]*`")
TAG = re.compile(r"#([^\s#!\"$%&'()*+,.:;<=>?@^`{|}~\[\]\\]+)")

def found(text):
    return [m.group(1) for m in TAG.finditer(text) if m.start() == 0 or text[m.start() - 1].isspace()]

def tags_of(body):
    # WHY a bare `#word` first and the context check after: a pattern that looks behind each character took 2.6 s over 20,000 notes,
    # and one that starts at `#` took 0.1 s; code is stripped only for a note that has a candidate left
    if not found(body):
        return []
    return sorted({t for t in found(INLINE.sub(" ", FENCE.sub(" ", body))) if not t.isdigit()})

def read(path):
    with open(path, "rb") as handle:
        text = handle.read().decode("utf-8", "replace")
    front, body = {}, text
    match = FRONT.match(text)
    if match:
        body = text[match.end():]
        try:
            loaded = yaml.load(match.group(1), Loader=Loader) if len(match.group(1)) < 65536 else None
            if isinstance(loaded, dict):
                front = json.loads(json.dumps({str(k): v for k, v in loaded.items()}, default=str))
        except Exception:
            front = {}
    return front, tags_of(body)

changed, seen, stack = {}, set(), [("", root)]
while stack:
    rel, folder = stack.pop()
    try:
        entries = list(os.scandir(folder))
    except OSError:
        continue
    for entry in entries:
        name = entry.name
        if name.startswith(".") or entry.is_symlink():
            continue
        path = name if not rel else rel + "/" + name
        try:
            if entry.is_dir(follow_symlinks=False):
                if name not in ("node_modules", "__pycache__"):
                    stack.append((path, entry.path))
            elif name.endswith(".md") and entry.is_file(follow_symlinks=False):
                mtime = entry.stat(follow_symlinks=False).st_mtime_ns
                seen.add(path)
                if known.get(path) != mtime:
                    changed[path] = [mtime, *read(entry.path)]
        except Exception:
            continue
json.dump({"changed": changed, "gone": [p for p in known if p not in seen]}, sys.stdout, ensure_ascii=False, separators=(",", ":"))
'''

DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
DATETIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")
WORD_START = re.compile(r"[\s/_.\-]")
#: A kind's rank when two are equally common: the one that says more.
KIND_ORDER = ("multitext", "tags", "aliases", "checkbox", "number", "datetime", "date", "text")


def kind_of(key: str, value: Any) -> str | None:
    """The type a value suggests, or None for an empty one (it says nothing)."""

    if key in ("tags", "aliases"):
        return key
    if value is None or value == "" or value == []:
        return None
    if isinstance(value, list):
        return "multitext"
    if isinstance(value, bool):
        return "checkbox"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "datetime" if DATETIME.fullmatch(value) else "date" if DATE.fullmatch(value) else "text"
    return "text"


def texts_of(value: Any) -> list[str]:
    """What a value contributes to a key's value list: a list gives each item; nothing nested, nothing empty."""

    out: list[str] = []
    for item in value if isinstance(value, list) else [value]:
        if isinstance(item, bool):
            out.append("true" if item else "false")
        elif isinstance(item, (int, float)):
            out.append(str(item))
        elif isinstance(item, str) and item.strip():
            out.append(item)
    return out


def tag_names(value: Any) -> list[str]:
    """Front-matter `tags` as Obsidian reads them: a list, or one string of comma- or space-separated words; `#` is optional."""

    words = value if isinstance(value, list) else re.split(r"[,\s]+", value) if isinstance(value, str) else []
    return [w.strip().lstrip("#") for w in words if isinstance(w, str) and w.strip().lstrip("#")]


@dataclass
class Snapshot:
    """Everything the three answers read, built together from the files the index holds."""

    keys: Counter = field(default_factory=Counter)
    kinds: dict[str, str] = field(default_factory=dict)
    values: dict[str, Counter] = field(default_factory=dict)
    notes: list[tuple[str, str, str, int, str]] = field(default_factory=list)  # (name, casefolded path, path, mtime, casefolded name)
    names: Counter = field(default_factory=Counter)


def build(files: Mapping[str, list]) -> Snapshot:
    snap = Snapshot()
    votes: dict[str, Counter] = {}
    for path, (mtime, front, inline) in files.items():
        for key, value in front.items():
            snap.keys[key] += 1
            kind = kind_of(key, value)
            if kind:
                votes.setdefault(key, Counter())[kind] += 1
            if key != "tags":
                counter = snap.values.setdefault(key, Counter())
                for text in set(texts_of(value)):
                    counter[text] += 1
        tags = {*tag_names(front.get("tags")), *inline}
        if tags:
            counter = snap.values.setdefault("tags", Counter())
            for tag in tags:
                counter[tag] += 1
        stem = path[:-3]
        name = stem.rsplit("/", 1)[-1]
        snap.notes.append((name, stem.casefold(), stem, mtime, name.casefold()))
        snap.names[name.casefold()] += 1
    for key, counter in votes.items():
        snap.kinds[key] = max(counter, key=lambda kind: (counter[kind], -KIND_ORDER.index(kind)))
    if "tags" in snap.values:
        snap.keys.setdefault("tags", 0)
    return snap


@dataclass
class Index:
    root: Path
    files: dict[str, list] = field(default_factory=dict)
    snap: Snapshot = field(default_factory=Snapshot)
    at: float = 0.0
    lock: threading.Lock = field(default_factory=threading.Lock)

    def refresh(self) -> None:
        """Read again what moved. A scan that fails leaves the index as it was (and `at` moved on, so it is tried again in FRESH_S)."""

        with self.lock:
            known = {path: row[0] for path, row in self.files.items()}
            try:
                out = subprocess.run([sys.executable, "-c", SCAN, str(self.root)], input=json.dumps(known), capture_output=True,
                                     text=True, encoding="utf-8", timeout=300)
                found = json.loads(out.stdout)
            except (OSError, ValueError, subprocess.SubprocessError):
                self.at = time.monotonic()
                return
            if found["changed"] or found["gone"] or not self.at:
                files = {p: r for p, r in self.files.items() if p not in set(found["gone"])}
                files.update(found["changed"])
                self.snap = build(files)
                self.files = files
            self.at = time.monotonic()

    def fresh(self) -> "Index":
        """The index: the first time, now; after that as it stands, and a new look behind the answer when it is old."""

        if not self.at:
            self.refresh()
        elif time.monotonic() - self.at > FRESH_S and not self.lock.locked():
            self.at = time.monotonic()
            threading.Thread(target=self.refresh, name="vt-vault-properties", daemon=True).start()
        return self


_indexes: dict[str, Index] = {}
_make = threading.Lock()


def index_of(root: Path) -> Index:
    with _make:
        index = _indexes.setdefault(str(root), Index(Path(root)))
    return index.fresh()


def properties(root: Path) -> dict[str, Any]:
    """``{types, keys}``: the vault's assigned types verbatim, and every key in Obsidian's order."""

    snap = index_of(root).snap
    types = types_file.types_of(root)
    assigned = [{"key": key, "type": kind, "count": snap.keys.get(key, 0)} for key, kind in types.items()]
    rest = sorted((key for key in snap.keys if key not in types), key=lambda key: (-snap.keys[key], key.casefold(), key))
    return {"types": types, "keys": assigned + [{"key": key, "type": snap.kinds.get(key, "text"), "count": snap.keys[key]} for key in rest]}


def property_values(root: Path, key: str) -> list[str]:
    """The key's distinct values, the most frequent first (then by name); for `tags`, every tag in the vault, without `#`."""

    counter = index_of(root).snap.values.get(key)
    if not counter:
        return []
    return [value for value, _ in sorted(counter.items(), key=lambda item: (-item[1], item[0].casefold(), item[0]))[:VALUES_MAX]]


def links(root: Path, query: str) -> list[dict[str, str]]:
    """Notes whose name matches ``query``, best first: the name itself, then one that starts with it, a word that does, any part of the
    name, then a match in the folders. With nothing typed, the notes touched last. ``target`` is the name when no other note has it,
    else the path, so the link opens the note it was picked for."""

    snap = index_of(root).snap
    words = query.casefold().split()
    want = " ".join(words)

    def rank(note: tuple[str, str, str, int, str]) -> tuple | None:
        name, stem_cf, stem, mtime, name_cf = note
        if not words:
            return (-mtime, stem)
        if not all(word in stem_cf for word in words):
            return None
        if name_cf == want:
            tier = 0
        elif name_cf.startswith(want):
            tier = 1
        elif any(name_cf.startswith(want, m.end()) for m in WORD_START.finditer(name_cf)):
            tier = 2
        elif want in name_cf:
            tier = 3
        elif all(word in name_cf for word in words):
            tier = 4
        else:
            tier = 5
        return (tier, len(name), stem.count("/"), stem)

    best = heapq.nsmallest(LINKS_MAX, ((r, n) for n in snap.notes if (r := rank(n)) is not None), key=lambda pair: pair[0])
    out = []
    for _, (name, _stem_cf, stem, _mtime, name_cf) in best:
        folder = stem.rsplit("/", 1)[0] if "/" in stem else ""
        out.append({"target": name if snap.names[name_cf] == 1 else stem, "label": name, **({"detail": folder} if folder else {})})
    return out


def answer(root: Path, what: str, query: Mapping[str, list[str]]) -> Any:
    """The three reads. ``what`` is `properties`, `property-values` or `links`; a bad query is an empty answer, never an error."""

    if what == "properties":
        return properties(root)
    if what == "property-values":
        return property_values(root, (query.get("key") or [""])[0])
    return links(root, (query.get("q") or [""])[0][:QUERY_MAX])


__all__ = ["Index", "answer", "build", "index_of", "kind_of", "links", "properties", "property_values", "texts_of"]
