"""Bundle refs to files: what ``vt serve`` maps ``f/<space>/<host|self>/<path>``, ``f/local/<key>[/<path>]`` and the
bundle's own paths to.

    f/work/self/producers/syn/kpi_series.jsonl   -> <work space>/producers/syn/kpi_series.jsonl
    f/home/<peer host id>/events/...             -> <home space>/hosts/<peer host id>/events/...  (a peer's copy)
    f/local/<key>/kpi_catalog.json               -> <a folder a note's {local} or {repo, path} names>/kpi_catalog.json
    f/local/<key>                                -> <a file a note's vibe-readme, vibe-tabs or vibe-reports names>
    state.json, tracks/t-busy.json, evidence/... -> the same path under the bundle folder

PEP 0011 §2.6: "Refs are bundle-relative. In the owner bundle a ref reads f/<space>/<host|self>/<path>, and vt serve
maps it to the file. In an export it reads evidence/…, a copy. The page treats both the same."

**Host-local refs** (contract B): ``<key>`` is ``sha256(realpath(root))[:16]`` of a root that a note ``vt state`` reads
declares (``core.state.local_roots``), never a path from the request. WHY a key and not the path: no ref holds an
absolute path, a drive letter or ``~``, and only what a note declares is servable. The roots are recomputed on every
request from the notes, so a root a note drops stops being served at once.

Every answer is one regular file inside its root, reached without a symlink (``safe_open.open_no_symlinks`` on the
canonical path): an empty, ``.`` or ``..`` segment, a backslash, a NUL, a name Windows can't hold, a symlink that
leaves the root and anything but a regular file are refused. Only the media types in ``TYPES`` are served.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from .config import HOST_ID, RESERVED_SPACE, SPACE_ID, ServeConfig

#: What a ref may be served as. WHY an allowlist: a space holds whatever producers write; the page shows data, notes,
#: pages and media, never an executable or an archive.
TYPES = {
    ".json": "application/json; charset=utf-8",
    ".jsonl": "application/x-ndjson; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".log": "text/plain; charset=utf-8",
    ".csv": "text/csv; charset=utf-8",
    ".yaml": "text/plain; charset=utf-8",
    ".yml": "text/plain; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".pdf": "application/pdf",
}
#: Served with ``Content-Security-Policy: sandbox allow-scripts``, so a producer's page runs in an opaque origin even
#: when opened on its own: its scripts can never read the page's token or POST act/* as this origin.
ACTIVE = {".html", ".htm", ".svg"}
#: Characters a name may not hold on Windows (PEP 0011 §1, "Names"), plus the controls.
BAD_CHARS = re.compile(r'[:<>|?*"\\\x00-\x1f]')
#: Bundle files the page reads by these names (an export adds evidence/).
BUNDLE_TOP = {"bundle.json", "state.json"}
#: A host-local root's key (contract B2): sha256 of its realpath, 16 lowercase hex characters.
LOCAL_KEY = re.compile(r"^[0-9a-f]{16}$")
NOT_DECLARED = "not a folder a track declares on this machine"


class Refused(Exception):
    """A ref vt serve will not answer: ``status`` is the HTTP status, the message says why in plain words."""

    def __init__(self, status: int, why: str):
        super().__init__(why)
        self.status = status


@dataclass(frozen=True)
class Found:
    path: Path               # canonical, symlink-free
    content_type: str
    active: bool


def _segments(raw: str) -> list[str]:
    path = unquote(raw)
    if not path or path.startswith("/") or "\\" in path or "\x00" in path:
        raise Refused(404, "not a bundle ref")
    parts = path.split("/")
    for part in parts:
        if part in ("", ".", "..") or BAD_CHARS.search(part):
            raise Refused(404, "not a bundle ref: an empty, '.' or '..' segment, or a character Windows can't hold")
    return parts


def _inside(root: Path, parts: list[str]) -> Found:
    base = os.path.realpath(root)
    try:
        target = os.path.realpath(os.path.join(base, *parts), strict=True)
    except OSError:
        raise Refused(404, "no such file") from None
    if os.path.commonpath([base, target]) != base:
        raise Refused(404, "no such file")  # a symlink out of the root: said as plainly as a missing file
    if not os.path.isfile(target):
        raise Refused(404, "not a regular file")
    suffix = Path(target).suffix.lower()
    if suffix not in TYPES:
        raise Refused(403, f"a {suffix or 'suffix-less'} file is not a type the page shows")
    return Found(Path(target), TYPES[suffix], suffix in ACTIVE)


def space_file(config: ServeConfig, raw: str) -> Found:
    """The file an ``f/`` ref names (``raw`` is the part after ``f/``, still percent-encoded)."""

    parts = _segments(raw)
    if parts[0] == RESERVED_SPACE:
        return local_file(config, parts[1:])
    if len(parts) < 3:
        raise Refused(404, "an f/ ref reads f/<space>/<host|self>/<path>")
    space_id, host, rest = parts[0], parts[1], parts[2:]
    space = config.spaces.get(space_id) if SPACE_ID.match(space_id) else None
    if space is None:
        raise Refused(404, f"no space {space_id!r} on this machine")
    if host == "self" or (config.host and host == config.host):
        root = space.path
    elif HOST_ID.match(host):
        # A peer's synced copy: read-only, kept by folder-sync (PEP 0011 §1, "hosts/<peer>/…").
        root = space.path / "hosts" / host
    else:
        raise Refused(404, "an f/ ref's second segment is self or a host id")
    return _inside(root, rest)


def local_context(config: ServeConfig) -> Any:
    """The ``core.state.Context`` ``local_roots`` reads the notes with: this launch's spaces (each with its pinned
    writer) and host, and config.toml's ``[repos]`` (contract B4). Only the notes are read, so no time or input of
    this context matters."""

    from ..core import state  # noqa: PLC0415 - the notes' reader is core's, never a second copy here

    # WHY sorted by name, as vt state's own context is: an id in two spaces is kept from the first, so the same note
    # (and the same roots) win here as in the bundle
    spaces = [state.Space(name, entry.path, entry.writer) for name, entry in sorted(config.spaces.items())]
    return state.Context(now=datetime.now(timezone.utc), host=config.host, host_name=config.host_name,
                         person=config.person, home=config.home_space, spaces=spaces, repos=dict(config.repos),
                         feedback_folder=config.feedback_folder, releases_folder=config.releases_folder)


def local_file(config: ServeConfig, parts: list[str]) -> Found:
    """``f/local/<key>`` (a FILE root) or ``f/local/<key>/<path inside a DIR root>``; ``parts`` are the checked
    segments after ``local``. The roots come from the notes on every call, never cached (contract B5)."""

    from ..core import state  # noqa: PLC0415

    if not parts or not LOCAL_KEY.match(parts[0]):
        raise Refused(404, NOT_DECLARED)
    key, rest = parts[0], parts[1:]
    root = state.local_roots(local_context(config)).get(key)
    if root is None:
        raise Refused(404, NOT_DECLARED)
    if root.kind == "file":
        if rest:
            raise Refused(404, "f/local/<key> names one file a track declares; nothing is under it")
        # WHY through _inside on the parent: the same checks as every ref (a regular file, a type the page shows, the
        # sandbox for a page), and a file swapped for a symlink since the notes were read is refused like any other
        path = Path(root.path)
        return _inside(path.parent, [path.name])
    if not rest:
        raise Refused(404, "f/local/<key> is a folder a track declares; a ref names a file inside it")
    return _inside(Path(root.path), rest)


def bundle_file(bundle: Path, raw: str) -> Found:
    """A file of the bundle itself: bundle.json, state.json, tracks/<id>.json, or anything under evidence/."""

    parts = _segments(raw)
    allowed = (len(parts) == 1 and parts[0] in BUNDLE_TOP) or (len(parts) == 2 and parts[0] == "tracks") \
        or (len(parts) >= 2 and parts[0] == "evidence")
    if not allowed:
        raise Refused(404, "not a bundle file")
    return _inside(bundle, parts)
