"""Search (PEP 0031): the palette's backend, over the boxes' own files. Read-only: it never writes a box (PEP 0028 C1).

    GET /search?q=<text>&track=<open track>&k=<sections>    the places in the boxes' files that say <text>, the open
                                                            track's first, grouped by track (``answer``)
    GET /search/catalog                                     the quick switch's items: every box's files and headings,
                                                            each with the page that shows it (``catalog``)

Zach, 2026-11-25: "my goal is to be abel to like quickly jump to any section in the app with that text. Priority should
be given to the open vibe track. My use case was that I wanted to see where else it spoke about like ruler v1 so I
wanted to search the files for ruler v1."

**The contract with a backend is the Keyword Search Agent's** (~/keyword_search_agent, OBJECTIVES.md §1), one contract
for both: a backend is an object with ``index(docs)`` and ``search(query, k=20, scope=None)``. A doc is ONE SECTION of one
file, ``{id, scope, file, title, heading, line, text}`` (``scope`` the track id, ``title`` the file's title, ``heading``
the heading path, "" for the preamble, ``line`` the 1-based line the section starts on, ``text`` its lines). ``search``
answers ``[{id, score, line?}]`` best first: a section may come back once per matching line (``line`` absolute in the
file), and ranking ``scope`` (the open track) first is the backend's job. vt serve loads the backend named by
``VT_SEARCH_BACKEND`` ("package.module:factory"; default ``vibetracks.core.search:PhraseScan``), calls ``index`` again
whenever a file changed, and ``search`` per keystroke the page sends. Everything the page draws (the line's text and
its matches, the track's title, the page that shows the hit) is derived here from (doc, line), so a backend returns
nothing else.

**A box's files** are its Markdown as git lists it (tracked, and untracked but not ignored: ``git ls-files --cached
--others --exclude-standard``), so a box's build output (``outputs/``, a gitignored ``site/``) never floods the hits;
a folder that is not a repo is walked with the usual build and cache folders left out. Under any of them, vendored
copies (a ``vendor/`` or ``node_modules/`` folder, a LICENSES or THIRD_PARTY file) and the box's built ``site/`` are
left out too. WHY: on Zach's 49 boxes a plain walk reads 401k lines, 329k of them generated; git's list is 74k.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import re
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Iterable

SCHEMA = "vt-search/1"
CATALOG_SCHEMA = "vt-search-catalog/1"
#: The backend vt serve uses when VT_SEARCH_BACKEND names none.
DEFAULT_BACKEND = "vibetracks.core.search:PhraseScan"
#: How often the corpus is looked at again (stat of every file): a burst of keystrokes is one look.
CHECK_S = 1.0
#: A box's file list is asked of git again when its signature moved, and at least this often regardless (a new file in
#: a folder that held no Markdown before moves no folder the signature watches).
RELIST_S = 30.0
#: Hits in one answer: at most this many sections, and this many places per track drawn (the count is always all).
K_DEFAULT = 1000
K_MAX = 5000
PER_TRACK = 100
#: The page asks for full text from this many characters (Claude's palette: content search starts at two).
MIN_QUERY = 2
#: A line longer than this is cut around its first match, an explicit "…" where it is cut (truthful rendering).
LINE_SHOWN = 240
QUERY_MAX = 200
MD_SUFFIXES = (".md", ".markdown")
#: Folders a walk (a box that is not a git repo) never enters: build output, caches, dependencies.
PRUNE = frozenset({".git", "node_modules", "site", ".venv", "venv", "dist", "build", "outputs", "__pycache__",
                   ".pytest_cache", "target", ".mypy_cache", ".ruff_cache", ".cache"})
#: Any path through one of these is a vendored copy, not the box's own words.
VENDORED = frozenset({"vendor", "node_modules"})
LICENSES = re.compile(r"^(LICEN[CS]ES?|THIRD[_-]?PARTY|NOTICES?)\b", re.I)
HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$")
FENCE = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})")
SPEC_ID = re.compile(r"^([A-Z][A-Z0-9]*\d+(?:\.\d+)*)\b")


# ------------------------------------------------------------------------------------------------ which files


def box_files(folder: Path) -> list[str]:
    """The box's Markdown files, relative POSIX paths, sorted: git's list (tracked + untracked, not ignored), else a walk."""

    folder = Path(folder)
    listed: list[str] | None = None
    if (folder / ".git").exists():
        try:
            out = subprocess.run(["git", "-C", str(folder), "ls-files", "-z", "--cached", "--others", "--exclude-standard",
                                  "--", *[f"*{s}" for s in MD_SUFFIXES]],
                                 capture_output=True, timeout=20, check=False)
            if out.returncode == 0:
                listed = [p for p in out.stdout.decode("utf-8", "replace").split("\0") if p]
        except (OSError, subprocess.SubprocessError):
            listed = None
    if listed is None:
        listed = []
        for root, dirs, files in os.walk(folder):
            dirs[:] = sorted(d for d in dirs if d not in PRUNE and not d.startswith("."))
            rel = Path(root).relative_to(folder)
            listed += [(rel / f).as_posix() for f in files if f.lower().endswith(MD_SUFFIXES)]
    return sorted({p for p in listed if own(p)})


def own(rel: str) -> bool:
    """A path that is the box's own words: not vendored, not a licence roll, not its built site/."""

    parts = rel.split("/")
    if not parts[-1].lower().endswith(MD_SUFFIXES) or any(p.startswith(".") for p in parts):
        return False
    if any(p in VENDORED for p in parts[:-1]) or LICENSES.match(parts[-1]):
        return False
    return parts[0] != "site"


# ------------------------------------------------------------------------------------------------ a file as sections


def frontmatter(lines: list[str]) -> tuple[dict[str, str], int]:
    """The leading ``---`` block's top-level ``key: value`` pairs (strings, quotes dropped) and how many lines it takes."""

    if not lines or lines[0].strip() != "---":
        return {}, 0
    for n in range(1, min(len(lines), 400)):
        if lines[n].strip() in ("---", "..."):
            out = {}
            for line in lines[1:n]:
                m = re.match(r"^([A-Za-z_][\w-]*):[ \t]*(.*?)[ \t]*$", line)
                if m and m.group(2) and not m.group(2).startswith(("[", "{", "|", ">")):
                    out[m.group(1)] = m.group(2).strip("\"'")
            return out, n + 1
    return {}, 0


def where(rel: str, meta: dict[str, str]) -> dict[str, str]:
    """The page of a box's dashboard that shows a file (PEP 0031 §4; the viewer's routes, CONTRACT §18): ``kind`` one of
    landing, objective, spec, feedback, tab, file, with ``id`` (a spec's or a note's) or ``tab``. The page maps it to its
    address with the track's own site (static/search.js ``openOf``): a box with no dashboard shows everything on its
    landing; a spec, a feedback note and the objective open on their own page only when the box is linked (its
    SOURCES.md: ``Corpus.linked``), else on the tab that lists them (Spec, Feedback)."""

    parts = rel.split("/")
    name = parts[-1]
    top = parts[0] if len(parts) > 1 else ""
    if rel == "README.md":
        return {"kind": "landing"}
    if rel == "OBJECTIVES.md":
        return {"kind": "objective"}
    if top == "specs":
        found = meta.get("id") or (SPEC_ID.match(name) or [None, None])[1]
        return {"kind": "spec", "id": found} if found else {"kind": "tab", "tab": "spec"}
    if top == "feedback":
        return {"kind": "feedback", "id": meta["id"]} if meta.get("id") else {"kind": "tab", "tab": "feedback"}
    if rel == "ideas.md":
        return {"kind": "tab", "tab": "ideas"}
    if rel == "REFERENCES.md":
        return {"kind": "tab", "tab": "references"}
    if rel == "NOTES.md" or top == "notes":
        return {"kind": "tab", "tab": "notes"}
    if rel == "PROGRESS.md" or top in ("docs", "reports"):
        return {"kind": "tab", "tab": "analysis"}
    return {"kind": "file"}


def sections(scope: str, rel: str, text: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """One file as the backend's docs, one per section (a heading and the lines under it, the preamble before the first
    heading), and the file's facts: its title (first ``#`` heading, else the front matter's ``title``, else its name),
    where it shows, and its headings (level, text, line) for the quick switch. Headings inside fenced code are text."""

    lines = text.split("\n")
    meta, skip = frontmatter(lines)
    heads: list[tuple[int, int, str]] = []          # (line, level, text)
    fence = None
    for n, line in enumerate(lines[skip:], skip + 1):
        f = FENCE.match(line)
        if f:
            mark = f.group(1)[0]
            fence = None if fence == mark else (fence or mark)
            continue
        if fence:
            continue
        m = HEADING.match(line)
        if m:
            heads.append((n, len(m.group(1)), m.group(2).strip()))
    title = next((h for _, lvl, h in heads if lvl == 1), None) or meta.get("title") or Path(rel).stem
    starts = [1] + [n for n, _, _ in heads if n != 1]
    path: list[tuple[int, str]] = []
    by_line = {n: (lvl, h) for n, lvl, h in heads}
    docs = []
    for i, start in enumerate(starts):
        end = starts[i + 1] - 1 if i + 1 < len(starts) else len(lines)
        if start in by_line:
            lvl, h = by_line[start]
            path = [p for p in path if p[0] < lvl] + [(lvl, h)]
        body = "\n".join(lines[start - 1:end])
        if not body.strip():
            continue
        docs.append({"id": f"{scope}/{rel}#L{start}", "scope": scope, "file": rel, "title": title,
                     "heading": " > ".join(h for _, h in path), "line": start, "text": body})
    return docs, {"title": title, "where": where(rel, meta), "headings": heads}


# ------------------------------------------------------------------------------------------------ the corpus


class Corpus:
    """Every listed box's files as sections, kept in memory and looked at again at most once a second: a file whose
    mtime or size moved is read again, a box whose git index or folders moved is listed again (else every RELIST_S)."""

    def __init__(self) -> None:
        self.boxes: dict[str, dict[str, Any]] = {}     # folder -> {files, sig, at}
        self.files: dict[str, dict[str, Any]] = {}     # absolute path -> {stamp, docs, facts}
        self.looked = 0.0
        self.key: tuple = ()
        self.version = ""
        self.docs: list[dict[str, Any]] = []
        self.facts: dict[tuple[str, str], dict[str, Any]] = {}   # (scope, rel) -> facts
        self.lines: dict[tuple[str, str], list[str]] = {}
        self.linked: dict[str, bool] = {}

    @staticmethod
    def _sig(folder: Path, files: Iterable[str]) -> tuple:
        dirs = {folder} | {folder / Path(f).parent for f in files}
        out = []
        for d in sorted(dirs) + [folder / ".git" / "index"]:
            try:
                out.append(os.stat(d).st_mtime_ns)
            except OSError:
                out.append(None)
        return tuple(out)

    def _fresh(self, folder: Path, now: float) -> bool:
        box = self.boxes.get(str(folder))
        return bool(box) and now - box["at"] < RELIST_S and self._sig(folder, box["files"]) == box["sig"]

    def _list(self, folder: Path, now: float) -> None:
        files = box_files(folder) if folder.is_dir() else []
        self.boxes[str(folder)] = {"files": files, "sig": self._sig(folder, files), "at": now}

    def refresh(self, tracks: list[dict[str, Any]], force: bool = False) -> bool:
        """Look at the boxes again (at most once per CHECK_S unless ``force``); True when a doc changed (re-index)."""

        now = time.monotonic()
        key = tuple((t["id"], str(t["folder"])) for t in tracks)
        if not force and key == self.key and now - self.looked < CHECK_S:
            return False
        self.looked = now
        stamps = []
        docs: list[dict[str, Any]] = []
        facts: dict[tuple[str, str], dict[str, Any]] = {}
        lines: dict[tuple[str, str], list[str]] = {}
        seen = set()
        # PEP 0031 §4: a box's dashboard draws a note's own page (#node=spec:<id>, #objective) only with its links,
        # which its SOURCES.md makes; without them that page is empty, and the tab that lists the note is the page
        linked = {t["id"]: (Path(t["folder"]) / "SOURCES.md").is_file() for t in tracks}
        stale = [Path(t["folder"]) for t in tracks if not self._fresh(Path(t["folder"]), now)]
        if stale:
            # WHY threads: each list is a git process (≈10-50 ms), and 49 of them one after another is the cold start
            with ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(lambda folder: self._list(folder, now), stale))
        for t in tracks:
            folder = Path(t["folder"])
            for rel in self.boxes.get(str(folder), {}).get("files", []):
                path = str(folder / rel)
                try:
                    st = os.stat(path)
                except OSError:
                    continue
                stamp = (st.st_mtime_ns, st.st_size)
                cached = self.files.get(path)
                if not cached or cached["stamp"] != stamp or cached["scope"] != t["id"]:
                    try:
                        with open(path, encoding="utf-8", errors="replace") as handle:
                            text = handle.read()
                    except OSError:
                        continue
                    found, fact = sections(t["id"], rel, text)
                    cached = {"stamp": stamp, "scope": t["id"], "docs": found, "facts": fact,
                              "lines": text.split("\n")}
                    self.files[path] = cached
                seen.add(path)
                stamps.append((t["id"], rel, stamp))
                docs += cached["docs"]
                facts[(t["id"], rel)] = cached["facts"]
                lines[(t["id"], rel)] = cached["lines"]
        for gone in set(self.files) - seen:
            del self.files[gone]
        version = hashlib.sha256(json.dumps(stamps).encode("utf-8")).hexdigest()[:16]
        version = hashlib.sha256(json.dumps([version, sorted(linked.items())]).encode("utf-8")).hexdigest()[:16]
        changed = version != self.version or key != self.key
        self.key, self.version, self.docs, self.facts, self.lines, self.linked = key, version, docs, facts, lines, linked
        return changed


# ------------------------------------------------------------------------------------------------ the default backend


def words(query: str) -> list[str]:
    return [w for w in re.split(r"\s+", query.strip()) if w]


def phrase(query: str) -> re.Pattern | None:
    """The query as one phrase: its words in order, any run of spaces between them, case folded."""

    parts = words(query)
    return re.compile(r"\s+".join(re.escape(w) for w in parts), re.I) if parts else None


#: A file's weight when two places tie: the box's front page and objective first, then its spec, its notes, the rest.
FILE_WEIGHT = (("README.md", 60), ("OBJECTIVES.md", 55), ("specs/", 50), ("feedback/", 45), ("ideas.md", 40),
               ("NOTES.md", 35), ("notes/", 35), ("docs/", 30), ("PROGRESS.md", 25))


def file_weight(rel: str) -> int:
    return next((w for p, w in FILE_WEIGHT if rel == p or (p.endswith("/") and rel.startswith(p))), 20)


class PhraseScan:
    """The default backend: the phrase, case folded and space-flexible, found in every section's text in memory. A hit
    per matching line. Ranked: the open track's places first (``scope``), then by the file's weight (README, OBJECTIVES,
    specs, feedback, ideas, notes, docs, the rest), a section whose heading or title holds the phrase, a heading line
    itself; ties keep the tree's order, then the file's, then the line's. Stdlib only."""

    name = "PhraseScan"

    def __init__(self) -> None:
        self.docs: list[dict[str, Any]] = []
        self.low: list[str] = []

    def index(self, docs: list[dict[str, Any]]) -> None:
        docs = list(docs)
        # WHY a lower-cased copy: a substring test of the query's longest word skips most sections before the regex runs
        self.docs, self.low = docs, [d["text"].lower() for d in docs]

    def search(self, query: str, k: int = 20, scope: str | None = None, hits: int | None = None) -> list[dict[str, Any]]:
        rx = phrase(query)
        if rx is None:
            return []
        found = []
        longest = max(words(query), key=len).lower()
        needle = longest if longest.isascii() else None   # str.lower and re.I agree on ASCII; elsewhere scan every section
        docs, low = self.docs, self.low
        for order, doc in enumerate(docs):
            if needle is not None and needle not in low[order]:
                continue
            text = doc["text"]
            m = rx.search(text)
            if not m:
                continue
            base = (1000 if scope is not None and doc["scope"] == scope else 0) + file_weight(doc["file"])
            if rx.search(doc["heading"]) or rx.search(doc["title"]):
                base += 25
            line, at = doc["line"], 0
            while m:
                line += text.count("\n", at, m.start())   # counted on from the last match: one pass over the section
                at = m.start()
                found.append((-(base + (10 if line == doc["line"] and doc["heading"] else 0)), order, line, doc["id"]))
                # the next match starts on the next line: one place per line
                nl = text.find("\n", m.end())
                if nl < 0:
                    break
                line += text.count("\n", at, nl + 1)
                at = nl + 1
                m = rx.search(text, nl + 1)
        found.sort()
        out, ids = [], set()
        for score, _, line, doc_id in found:
            if doc_id not in ids:
                if len(ids) >= k:
                    continue
                ids.add(doc_id)
            out.append({"id": doc_id, "score": -score, "line": line})
            if hits is not None and len(out) >= hits:
                break
        return out


def load_backend(name: str | None = None) -> Any:
    """The backend VT_SEARCH_BACKEND names ("package.module:factory"), else PhraseScan; a name that does not load is an
    error said once in the answer (``backend_error``) and PhraseScan answers instead."""

    spec = name or os.environ.get("VT_SEARCH_BACKEND") or DEFAULT_BACKEND
    module, _, attr = spec.partition(":")
    factory = getattr(importlib.import_module(module), attr or "PhraseScan")
    backend = factory()
    for method in ("index", "search"):
        if not callable(getattr(backend, method, None)):
            raise TypeError(f"{spec} has no {method}()")
    return backend


# ------------------------------------------------------------------------------------------------ the answers


def _marks(text: str, query: str) -> list[list[int]]:
    """Where the line says the query: the phrase's places, else each word's (case folded), merged, as [start, end]."""

    rx = phrase(query)
    spans = [[m.start(), m.end()] for m in rx.finditer(text)] if rx else []
    if not spans:
        for w in words(query):
            spans += [[m.start(), m.end()] for m in re.finditer(re.escape(w), text, re.I)]
    spans.sort()
    out: list[list[int]] = []
    for s in spans:
        if s[1] <= s[0]:
            continue
        if out and s[0] <= out[-1][1]:
            out[-1][1] = max(out[-1][1], s[1])
        else:
            out.append(s)
    return out


def shown_line(text: str, query: str) -> dict[str, Any]:
    """The hit's line as the page draws it: tabs as spaces, cut to LINE_SHOWN around its first match with an explicit
    "…" at each cut (``cut_before`` / ``cut_after``), and the match ranges in what is shown."""

    text = text.replace("\t", "    ").rstrip("\r")
    marks = _marks(text, query)
    start, end = 0, len(text)
    if len(text) > LINE_SHOWN:
        first = marks[0][0] if marks else 0
        start = max(0, min(first - 60, len(text) - LINE_SHOWN))
        end = min(len(text), start + LINE_SHOWN)
    shown = text[start:end]
    ranges = [[max(a, start) - start, min(b, end) - start] for a, b in marks if b > start and a < end]
    return {"text": shown, "ranges": ranges, "cut_before": start > 0, "cut_after": end < len(text)}


class Search:
    """vt serve's one search: the corpus, the backend, and the answers built from both."""

    def __init__(self, backend: Any = None) -> None:
        self.corpus = Corpus()
        self.lock = threading.Lock()
        self.backend_error = None
        if backend is None:
            try:
                backend = load_backend()
            except Exception as error:  # noqa: BLE001 - a broken plug-in must not take the palette down
                self.backend_error = f"{os.environ.get('VT_SEARCH_BACKEND')}: {error}"
                backend = PhraseScan()
        self.backend = backend
        self.indexed = None
        self.refreshing = threading.Lock()   # one corpus look at a time (corpus.refresh is not re-entrant)

    def _index(self) -> None:
        if self.indexed != self.corpus.version:
            self.backend.index(self.corpus.docs)
            self.indexed = self.corpus.version

    def _ready(self, tracks: list[dict[str, Any]]) -> None:
        """Called with self.lock held. The first answer (or one after the tree changed) waits for the corpus; every
        other answers from the index as it is and, when CHECK_S has passed, looks at the files again in the background,
        so a keystroke never waits on a walk: a changed file shows in the hits within about CHECK_S."""

        key = tuple((t["id"], str(t["folder"])) for t in tracks)
        if self.indexed is None or key != self.corpus.key:
            with self.refreshing:
                self.corpus.refresh(tracks, force=True)
            self._index()
            return
        if time.monotonic() - self.corpus.looked >= CHECK_S and self.refreshing.acquire(blocking=False):
            def look() -> None:
                try:
                    changed = self.corpus.refresh(tracks, force=True)
                finally:
                    self.refreshing.release()
                if changed:
                    with self.lock:
                        self._index()
            threading.Thread(target=look, name="vt-search-look", daemon=True).start()

    def answer(self, tracks: list[dict[str, Any]], query: str, track: str | None = None, k: int = K_DEFAULT,
               per: int = PER_TRACK) -> dict[str, Any]:
        """``GET /search``: the places that say ``query``, grouped by track in the backend's order (the open track's
        first), each with its file, line, heading, the line as shown and where it opens. ``count`` is every place in that
        track the backend returned; ``hits`` the first ``per`` of them."""

        query = (query or "").strip()[:QUERY_MAX]
        k = max(1, min(int(k or K_DEFAULT), K_MAX))
        titles = {t["id"]: t.get("title") or t["id"] for t in tracks}
        out = {"schema": SCHEMA, "q": query, "track": track if track in titles else None, "backend": self._name(),
               "tracks": [], "places": 0, "took_ms": 0.0}
        if self.backend_error:
            out["backend_error"] = self.backend_error
        if not query:
            return out
        with self.lock:
            t0 = time.perf_counter()
            self._ready(tracks)
            ready = time.perf_counter()
            ranked = self.backend.search(query, k=k, scope=out["track"])
            done = time.perf_counter()
            by_id = {d["id"]: d for d in self.corpus.docs}
            groups: dict[str, dict[str, Any]] = {}
            for r in ranked:
                doc = by_id.get(r.get("id"))
                if doc is None:
                    continue
                lines = self.corpus.lines.get((doc["scope"], doc["file"])) or []
                line = r.get("line") if isinstance(r.get("line"), int) else doc["line"]
                if not 1 <= line <= len(lines):
                    line = doc["line"]
                g = groups.get(doc["scope"])
                if g is None:
                    g = groups[doc["scope"]] = {"track": doc["scope"], "title": titles.get(doc["scope"], doc["scope"]),
                                                "open": doc["scope"] == out["track"], "count": 0, "hits": [],
                                                "linked": self.corpus.linked.get(doc["scope"], False)}
                g["count"] += 1
                if len(g["hits"]) < per:
                    fact = self.corpus.facts.get((doc["scope"], doc["file"])) or {}
                    g["hits"].append({"id": doc["id"], "file": doc["file"], "line": line, "heading": doc["heading"],
                                      "title": doc["title"], "score": r.get("score"), "where": fact.get("where"),
                                      **shown_line(lines[line - 1] if lines else "", query)})
            out["tracks"] = list(groups.values())
            out["places"] = sum(g["count"] for g in out["tracks"])
            # WHY said: k sections came back, so there may be more; the page writes "1000+" rather than a count that lies
            out["truncated"] = len({r.get("id") for r in ranked}) >= k
            out["took_ms"] = round((done - t0) * 1000, 2)
            out["search_ms"] = round((done - ready) * 1000, 2)
            out["corpus"] = {"version": self.corpus.version, "files": len(self.corpus.facts),
                             "sections": len(self.corpus.docs)}
        return out

    def catalog(self, tracks: list[dict[str, Any]]) -> dict[str, Any]:
        """``GET /search/catalog``: the quick switch's items, per track its files (title, path, where it shows) and their
        headings (level ≤ 3, text, line), the page matching them itself (MiniSearch, PEP 0031 §3). ``version`` changes
        with any file."""

        with self.lock:
            self._ready(tracks)
            items = []
            for (scope, rel), fact in self.corpus.facts.items():
                items.append({"t": scope, "f": rel, "h": fact["title"], "w": fact["where"]})
                first = next((n for n, lvl, h in fact["headings"] if lvl == 1 and h == fact["title"]), None)
                for n, lvl, h in fact["headings"]:
                    if lvl <= 3 and n != first:
                        items.append({"t": scope, "f": rel, "l": n, "h": h, "w": fact["where"]})
            return {"schema": CATALOG_SCHEMA, "version": self.corpus.version, "items": items,
                    "linked": {scope: True for scope, on in self.corpus.linked.items() if on}}

    def _name(self) -> str:
        return getattr(self.backend, "name", None) or type(self.backend).__name__


# ------------------------------------------------------------------------------------------------ vt serve's half


def tracks_of(tree: dict[str, Any]) -> list[dict[str, Any]]:
    """The tree file's boxes (core/boxes.read) as the corpus takes them, in the tree's order: id, folder, title. The
    title is the label, else the README's first heading, else the id (the sidebar's own words)."""

    from . import boxes  # noqa: PLC0415

    out = []
    for raw in tree.get("tracks") or []:
        track, path = raw.get("id"), raw.get("path")
        if not isinstance(track, str) or not isinstance(path, str) or not path:
            continue
        folder = boxes.full_path(path)
        label = raw.get("label") if isinstance(raw.get("label"), str) and raw.get("label").strip() else None
        out.append({"id": track, "folder": folder, "title": label or boxes._title(folder) or track,
                    "archived": raw.get("archived") is True})
    return out


def http(searcher: Search, vt_home: Path, what: str, query: dict[str, list[str]]) -> tuple[int, dict[str, Any]]:
    """vt serve's routes (views/serve.py registers them): (status, JSON). Archived boxes are searched last, never left
    out (a hit names a box the sidebar may hide; Show › Archived shows it)."""

    from . import boxes  # noqa: PLC0415

    try:
        tree = boxes.read(boxes.tree_path(vt_home))
    except boxes.TreeError as error:
        return 409, {"error": str(error)}
    tracks = tracks_of(tree)
    tracks = [t for t in tracks if not t["archived"]] + [t for t in tracks if t["archived"]]
    one = lambda key: (query.get(key) or [""])[0]  # noqa: E731
    if what == "catalog":
        return 200, searcher.catalog(tracks)
    try:
        k = int(one("k") or K_DEFAULT)
    except ValueError:
        return 400, {"error": "k is a number of sections"}
    return 200, searcher.answer(tracks, one("q"), one("track") or None, k=k)


def route(served: Any, config: Any, path: str, query: dict[str, list[str]], headers: Any) -> tuple[int, bytes, dict[str, str]]:
    """vt serve's ``GET /search`` and ``GET /search/catalog`` (views/serve.py hands them here): (status, body, headers)
    for its ``_send``. The owner's page only (a share bundle carries no boxes); the catalog has an ETag (its version), so
    the page's read on each open is a 304 until a file changed. One Search per vt serve, made on the first read; the page
    reads the catalog once when idle after load, and that read builds the corpus and the index (≈ 1 s on his 49 boxes),
    so the first keystroke rarely waits."""

    def reply(status: int, payload: dict[str, Any], extra: dict[str, str] | None = None) -> tuple[int, bytes, dict[str, str]]:
        return status, json.dumps(payload, ensure_ascii=False).encode("utf-8"), {
            "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-cache", **(extra or {})}

    if not served.owner():
        return reply(404, {"error": "a share bundle has no boxes to search"})
    searcher = getattr(served, "search", None)
    if searcher is None:
        searcher = served.search = Search()
    what = "catalog" if path.rstrip("/").endswith("/catalog") else "search"
    status, payload = http(searcher, config.vt_home, what, query)
    if what != "catalog" or status != 200:
        return reply(status, payload)
    etag = f'"{payload["version"]}"'
    if (headers.get("If-None-Match") or "") == etag:
        return 304, b"", {"ETag": etag, "Cache-Control": "no-cache", "Content-Length": "0"}
    return reply(200, payload, {"ETag": etag})
