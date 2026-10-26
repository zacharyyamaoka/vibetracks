"""The home's routes on the dashboard backend, mounted at ``/home`` (clank/backend/mounts.py; docs/peps/0001).

    GET /home                -> the ``vibetracks-home/1`` document (JSON). A browser asking for HTML (``Accept:
                                text/html`` without JSON) is redirected to ``home/``, the page.
    GET /home/doc            -> the same document (the page fetches this, relative to itself)
    GET /home/               -> the page (static/index.html)
    GET /home/static/<file>  -> the page's CSS and JS (an allowlist: the files in static/, nothing else)
    GET /home/track?id=<id>  -> vibetracks-home-track/1 (KPIs and gates, activity timeline, audits; detail.py)
    GET /home/project?id=<id> -> vibetracks-home-project/1 (north star, leading KPIs, worked per day; detail.py)
    GET /home/audit?track=<id>&name=<file> -> one audit file of that track, text/plain (only what its globs list)
    GET /home/font/<name>    -> Anthropic Sans, from this machine's local copy (vibetracks.core.config.font_dirs)

Through Clank the page is ``/api/plugins/vibetracks/home/`` on every channel (Stable, Preview, a lane), same origin
as Clank itself, so its links into Clank's track pages and review are plain ``/?vtdash=...#vt?...`` hrefs.

The workspace is ``$VIBETRACKS_WORKSPACE`` (the backend exports its ``--workspace``), else this repo's ``workspace/``.
Other machines (r3): the share is ``$VIBETRACKS_SHARE`` (``off`` disables), else ``~/vibetracks-share`` when it is a
share clone (vibetracks/home/remote.py); without one the document is the single-machine one. The hub serves these
same routes with its own ``Context`` (its workspace, share and projection; no writes, no Clank links).
The transcript index persists in ``$VIBETRACKS_HOME_CACHE``, else ``~/.local/share/vibetracks/home``, so a restarted
backend reads only what changed instead of 4.6 GB (~12 s cold).

GET only (the backend answers 501 for anything else on a mount). Stdlib only.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import traceback
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from . import detail
from .compose import LAST, build_home
from ..core.config import font_dirs, legacy_workspace

STATIC = Path(__file__).resolve().parent / "static"
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".svg": "image/svg+xml", ".json": "application/json"}
_LOCK = threading.Lock()
#: Anthropic Sans is read from ``vibetracks.core.config.font_dirs()``, first hit wins: $VIBETRACKS_HOME_FONT_DIR,
#: ~/.vibetracks/fonts, ~/.local/share/vibetracks/fonts, then config.toml's ``[fonts] dirs``. WHY never committed:
#: the face is Anthropic's, extracted from Claude Desktop on one machine; this page uses it locally (so its sidebar
#: reads exactly like Claude's) and falls back to system-ui where no copy exists. WHY no literal folders here: they
#: named one person's home (PEP 0011 §9); a machine lists its own in config.toml.
FONTS = {"anthropic-sans.woff2": "cc27851ad-DDVos-BJ.woff2", "anthropic-sans-italic.woff2": "c9d3a3a49-CJtkx3-S.woff2"}


def workspace() -> Path:
    return legacy_workspace()   # $VIBETRACKS_WORKSPACE, else workspace/ (vibetracks/core/config.py)


class Context:
    """Where a home document comes from. The dashboard backend's default: the environment's workspace and share,
    the live projection, renames allowed, links into Clank. The hub (vibetracks/remote/hub.py) passes its own."""

    def __init__(self, *, workspace: Path | None = None, share: Path | None | str = "env", own_hosts: Iterable[str] | None = None,
                 projection: Callable[[], Mapping[str, Any] | None] | None = None, writable: bool = True,
                 workbench: bool = True, cache_dir: Path | None | str = "env", claude_homes: Iterable[Any] | None = None,
                 proc_root: str | os.PathLike[str] = "/proc"):
        self._workspace, self._share, self.own_hosts = workspace, share, own_hosts
        self.projection, self.writable, self.workbench = projection, writable, workbench
        self._cache_dir, self.claude_homes, self.proc_root = cache_dir, claude_homes, proc_root

    @property
    def workspace(self) -> Path:
        return self._workspace or workspace()

    @property
    def share(self) -> Path | None:
        if self._share == "env":
            from .remote import default_share  # noqa: PLC0415

            return default_share()
        return Path(self._share) if self._share else None

    @property
    def cache_dir(self) -> Path | None:
        return cache_dir() if self._cache_dir == "env" else self._cache_dir

    def build(self) -> dict[str, Any]:
        projection = self.projection() if self.projection else None
        return build_home(self.workspace, cache_dir=self.cache_dir, share=self.share, own_hosts=self.own_hosts,
                          projection=projection, writable=self.writable, workbench=self.workbench,
                          claude_homes=self.claude_homes, proc_root=self.proc_root)


DEFAULT_CONTEXT = Context()


def cache_dir() -> Path:
    return Path(os.environ.get("VIBETRACKS_HOME_CACHE") or Path.home() / ".local/share/vibetracks/home").expanduser()


def _json(status: int, payload: Any) -> tuple[int, dict[str, str], list[bytes]]:
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return status, {"Content-Type": "application/json; charset=utf-8", "Content-Length": str(len(body)),
                    "Cache-Control": "no-store"}, [body]


def document(context: Context | None = None) -> dict[str, Any]:
    # WHY one request at a time: the transcript index and the caches are shared; a poll every few seconds never queues.
    with _LOCK:
        doc = (context or DEFAULT_CONTEXT).build()
    _save_later()
    return doc


_SAVER: threading.Thread | None = None


def _save_later() -> None:
    """Persist the transcript index off the request path (at most once a minute; the index throttles itself)."""

    global _SAVER
    if _SAVER is not None and _SAVER.is_alive():
        return
    from .compose import _INDEXES  # noqa: PLC0415

    def run() -> None:
        for index in list(_INDEXES.values()):
            try:
                index.save()
            except Exception:  # noqa: BLE001 - a cache that cannot be written only costs the next cold start
                traceback.print_exc()

    _SAVER = threading.Thread(target=run, name="vibetracks-home-save", daemon=True)
    _SAVER.start()


def _wants_html(headers: Mapping[str, str]) -> bool:
    accept = next((value for key, value in (headers or {}).items() if key.lower() == "accept"), "") or ""
    return "text/html" in accept and "application/json" not in accept


def _static(name: str) -> tuple[int, dict[str, str], Iterable[bytes]]:
    allowed = {path.name: path for path in STATIC.iterdir() if path.is_file()} if STATIC.is_dir() else {}
    # Vendored libraries: static/vendor/<lib>/<file>, the files that are there and nothing else (no "..", no deeper).
    vendor = STATIC / "vendor"
    if vendor.is_dir():
        allowed.update({f"vendor/{lib.name}/{path.name}": path for lib in vendor.iterdir() if lib.is_dir()
                        for path in lib.iterdir() if path.is_file()})
    path = allowed.get(name)
    if path is None or path.suffix not in TYPES:
        return _json(404, {"error": f"no page file {name!r}"})
    body = path.read_bytes()
    if name == "tokens.css":
        body = _declared_fonts(body.decode("utf-8")).encode("utf-8")
    # WHY a day for vendor files: a pinned library never changes under its name (a new version is a new file), and
    # ECharts is 715 KB the page would otherwise re-read on every load.
    cache = "max-age=86400" if name.startswith("vendor/") else "no-cache"
    return 200, {"Content-Type": TYPES[path.suffix], "Content-Length": str(len(body)), "Cache-Control": cache}, [body]


def _font_file(name: str) -> Path | None:
    real = FONTS.get(name)
    if real is None:
        return None
    for folder in font_dirs():
        for candidate in (Path(folder) / name, Path(folder) / real):
            if candidate.is_file():
                return candidate
    return None


#: One ``@font-face`` rule of tokens.css, which keeps each on a single line, and the font file it asks for.
_FONT_FACE = re.compile(r'^@font-face\b[^\n]*url\("\.\./font/([^"]+)"\)[^\n]*\n', re.M)


def _declared_fonts(css: str) -> str:
    """tokens.css with an ``@font-face`` only for the faces this machine has. WHY: the page asked for
    ``/font/anthropic-sans.woff2`` three times on a Mac with no local font and got three 404s (found 2026-10-25); the
    fallback (system-ui) was already right, so a face that isn't here is not mentioned."""

    return _FONT_FACE.sub(lambda m: m.group(0) if _font_file(m.group(1)) else "", css)


def _font(name: str) -> tuple[int, dict[str, str], Iterable[bytes]]:
    found = _font_file(name)
    if found is not None:
        body = found.read_bytes()
        return 200, {"Content-Type": "font/woff2", "Content-Length": str(len(body)),
                     "Cache-Control": "max-age=86400"}, [body]
    return _json(404, {"error": f"no local copy of {name}; the page falls back to system-ui"})


def handle(method: str, subpath: str, query: Mapping[str, list[str]], headers: Mapping[str, str],
           context: Context | None = None):
    if method != "GET":
        return _json(501, {"error": "the home is read-only"})
    if subpath == "" and _wants_html(headers):
        # WHY a relative Location: the same answer is right on the bare backend (/home -> /home/) and through Clank's
        # proxy (/api/plugins/vibetracks/home -> .../home/).
        return 302, {"Location": "home/", "Content-Length": "0"}, [b""]
    if subpath in ("", "/doc"):
        started = time.perf_counter()
        try:
            doc = document(context)
        except Exception as error:  # noqa: BLE001 - the page shows the reason, never a stale or made-up document
            traceback.print_exc()
            return _json(500, {"error": "the home could not be built", "detail": f"{type(error).__name__}: {error}"})
        doc["sources"]["timing_ms"]["total"] = round((time.perf_counter() - started) * 1000, 1)
        return _json(200, doc)
    if subpath in ("/track", "/project"):
        key = (query.get("id") or [""])[0]
        try:
            doc = document(context)
            last = LAST.get(str((context or DEFAULT_CONTEXT).workspace.resolve()))
            built = (detail.build_track if subpath == "/track" else detail.build_project)(doc, last, key) if last else None
        except Exception as error:  # noqa: BLE001 - the page shows the reason
            traceback.print_exc()
            return _json(500, {"error": f"the {subpath[1:]} page could not be built", "detail": f"{type(error).__name__}: {error}"})
        if built is None:
            return _json(404, {"error": f"no {subpath[1:]} {key!r}"})
        return _json(200, built)
    if subpath == "/audit":
        served = detail.serve_audit(document(context), (query.get("track") or [""])[0], (query.get("name") or [""])[0])
        return served if served else _json(404, {"error": "not an audit file of that track"})
    if subpath.startswith("/font/"):
        return _font(subpath[len("/font/"):])
    if subpath in ("/", "/index.html"):
        return _static("index.html")
    if subpath.startswith("/static/"):
        return _static(subpath[len("/static/"):])
    return _json(404, {"error": f"no home route {subpath!r}"})
