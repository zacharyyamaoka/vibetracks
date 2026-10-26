"""The files a track note declares for its page, the ``/trackfile`` route (docs/peps/0006).

    GET /trackfile?track=<id>&kind=readme      -> the note's ``vibe-readme`` (text/markdown, at most 256 KB)
    GET /trackfile?track=<id>&kind=tab&i=<n>   -> the note's n-th ``vibe-tabs`` file (text/html, at most 8 MB)

The page reaches it relative to itself as ``../trackfile?...``, like ``../kpi/...``. It renders the README with a stock
Markdown parser and sanitiser (static/readme.js) and a custom tab in an ``<iframe sandbox="allow-scripts">``.

WHY addressed by index and never by a path: the note is the allowlist. A request can only name a slot the note
declares (``vibetracks.dashboard.registry.track_files`` checks the note), so no query can reach any other file.
WHY a sandbox header on top of the iframe's: a tab is agent-written HTML served from this origin; opened on its own
(a new tab, a pasted URL) ``Content-Security-Policy: sandbox allow-scripts`` still gives it an opaque origin, so its
scripts can never read the home's API or storage.

Answers: 400 for a malformed query, 404 for an unknown track or an undeclared or missing file, 413 for a file over
its cap. GET only. Stdlib plus the registry's YAML reader.

The track page (detail.py) builds its links from ``declared`` and ``file_info``; ``handle``'s HTTP mount went with the
plugin backend, and it is kept for the PEP 0011 §9 deletions.
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any, Iterable, Mapping

from ..dashboard.registry import (README_MAX_BYTES, TAB_MAX_BYTES, find_registry, read_registry, track_files)
from ..descriptor import load_descriptor
from ..edits import read_note_exact
from ..notes import parse_frontmatter
from ..core.config import legacy_workspace

TYPES = {"readme": "text/markdown; charset=utf-8", "tab": "text/html; charset=utf-8"}
CAPS = {"readme": README_MAX_BYTES, "tab": TAB_MAX_BYTES}

Response = tuple[int, dict[str, str], Iterable[bytes]]


def workspace() -> Path:
    return legacy_workspace()   # $VIBETRACKS_WORKSPACE, else workspace/ (vibetracks/core/config.py)


def _json(status: int, payload: Any) -> Response:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return status, {"Content-Type": "application/json; charset=utf-8", "Content-Length": str(len(body)),
                    "Cache-Control": "no-store"}, [body]


def declared(note: str | os.PathLike[str] | None) -> dict[str, Any]:
    """What a track note declares: ``{readme, tabs, problems}`` (``track_files`` of its frontmatter).

    A note that cannot be read declares nothing and says why."""

    if not note:
        return {"readme": None, "tabs": [], "problems": []}
    try:
        frontmatter, _ = parse_frontmatter(read_note_exact(Path(note)))
    except Exception as error:  # noqa: BLE001 - an unreadable note declares nothing; the page says why
        return {"readme": None, "tabs": [], "problems": [f"the note could not be read: {error}"]}
    readme, tabs, problems = track_files(frontmatter.get("vibe-readme"), frontmatter.get("vibe-tabs"))
    return {"readme": readme, "tabs": tabs, "problems": problems}


def file_info(path: str | None, kind: str) -> dict[str, Any] | None:
    """``{path, bytes, mtime, missing, too_big}`` for a declared file (None when nothing is declared)."""

    if not path:
        return None
    try:
        info = os.stat(path)
    except OSError:
        return {"path": path, "bytes": None, "mtime": None, "missing": True, "too_big": False}
    return {"path": path, "bytes": info.st_size, "mtime": info.st_mtime, "missing": False,
            "too_big": info.st_size > CAPS[kind]}


# ------------------------------------------------------------------------------------------------ track -> note

_NOTES: dict[str, tuple[tuple, dict[str, str]]] = {}
_LOCK = threading.Lock()


def _stamp(folder: Path) -> tuple:
    stamps = []
    for path in sorted(folder.rglob("*.md")) if folder.is_dir() else []:
        try:
            stamps.append((str(path), path.stat().st_mtime_ns))
        except OSError:
            continue
    return tuple(stamps)


def note_of(track_id: str, space: Path | None = None) -> str | None:
    """The note a track's page files come from: its work-track note, else its home-only note (``vibe-track:
    activity``); the same precedence as the home (vibetracks/home/compose.py). None for an unknown track."""

    space = space or workspace()
    descriptor = find_registry(space)
    if descriptor is None:
        return None
    source = load_descriptor(descriptor).source
    stamp = _stamp(source)
    with _LOCK:
        cached = _NOTES.get(str(space))
    if cached is None or cached[0] != stamp:
        table = {track.id: track.note_path for track in read_registry(space).tracks}
        for path in sorted(source.rglob("*.md")):
            try:
                frontmatter, _ = parse_frontmatter(path.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001 - one unreadable note never takes the route down
                continue
            note_id = frontmatter.get("vibe-id")
            if str(frontmatter.get("vibe-track", "")) == "activity" and isinstance(note_id, str) and note_id not in table:
                table[note_id] = str(path.resolve())
        cached = (stamp, table)
        with _LOCK:
            _NOTES[str(space)] = cached
    return cached[1].get(track_id)


# ------------------------------------------------------------------------------------------------ the route


def _one(query: Mapping[str, list[str]], name: str) -> str:
    return ((query.get(name) or [""])[0] or "").strip()


def handle(method: str, subpath: str, query: Mapping[str, list[str]], headers: Mapping[str, str],
           space: Path | None = None) -> Response:
    if method != "GET":
        return _json(501, {"error": "track files are read-only"})
    if subpath not in ("", "/"):
        return _json(404, {"error": f"no trackfile route {subpath!r}"})
    track, kind, index = _one(query, "track"), _one(query, "kind"), _one(query, "i")
    if not track or kind not in TYPES:
        return _json(400, {"error": "track and kind=readme|tab are required"})
    note = note_of(track, space)
    if note is None:
        return _json(404, {"error": f"no track {track!r}"})
    files = declared(note)
    if kind == "readme":
        path = files["readme"]
        if not path:
            return _json(404, {"error": f"track {track!r} declares no vibe-readme"})
    else:
        if not index.isdigit():
            return _json(400, {"error": "kind=tab needs i=<index of the tab in vibe-tabs>"})
        if int(index) >= len(files["tabs"]):
            return _json(404, {"error": f"track {track!r} declares no custom tab {index}"})
        path = files["tabs"][int(index)]["path"]
    try:
        info = os.stat(path)
        if not os.path.isfile(path):
            raise FileNotFoundError(path)
    except OSError:
        return _json(404, {"error": f"the declared file is missing: {path}"})
    if info.st_size > CAPS[kind]:
        return _json(413, {"error": f"{path} is {info.st_size} bytes; a {kind} is served up to {CAPS[kind]} bytes"})
    with open(path, "rb") as handle_:
        body = handle_.read(CAPS[kind] + 1)
    if len(body) > CAPS[kind]:   # it grew between the stat and the read
        return _json(413, {"error": f"{path} is over {CAPS[kind]} bytes"})
    return 200, {"Content-Type": TYPES[kind], "Content-Length": str(len(body)), "Cache-Control": "no-cache",
                 "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox allow-scripts",
                 "Referrer-Policy": "no-referrer"}, [body]
