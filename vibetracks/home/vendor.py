"""Vendored third-party files for the home, mounted at ``/vendor`` (clank/backend/mounts.py).

    GET /vendor/<path>  -> a file under vibetracks/home/static/vendor/, e.g. perspective/cdn/perspective.js

The page reaches it relative to itself as ``../vendor/...``, the same way it reaches ``../kpi/...``, so it works on the
bare backend and through Clank's proxy alike. First tenant: Perspective 5.6.0 (Apache-2.0, @perspective-dev/*), the
engine under <vt-pivot> (static/pivot.js); static/vendor/perspective/README.md says what was copied from where.

WHY a mount of its own and not ``home/static``: ``api._static`` serves a flat allowlist of the files directly in
static/ and knows no ``.wasm``; Perspective's ES modules fetch ``../wasm/*.wasm`` relative to themselves, so they need
their folder layout kept and ``application/wasm`` (WebAssembly.compileStreaming refuses anything else).
WHY no CDN: the home must work offline and on a machine with no internet (Zach's hub, the Windows box).

Only files under the vendor folder, with a suffix in ``TYPES``, are served: ``..``, absolute paths, backslashes, NUL
and symlinks that leave the folder answer 404. Answers carry an ETag (size and mtime) so a warm load revalidates
with a 304 instead of re-reading 3 MB of WebAssembly. GET only. Stdlib only.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Iterable, Mapping
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent / "static" / "vendor"
TYPES = {".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".wasm": "application/wasm", ".json": "application/json",
         ".md": "text/markdown; charset=utf-8", ".txt": "text/plain; charset=utf-8"}


def _json(status: int, payload: object) -> tuple[int, dict[str, str], list[bytes]]:
    body = json.dumps(payload).encode("utf-8")
    return status, {"Content-Type": "application/json; charset=utf-8", "Content-Length": str(len(body))}, [body]


def resolve(subpath: str, root: Path = ROOT) -> Path | None:
    """The file ``subpath`` (still percent-encoded, starting with ``/``) names under ``root``, or None."""
    name = unquote(subpath).lstrip("/")
    if not name or "\x00" in name or "\\" in name or name.startswith("/"):
        return None
    parts = name.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return None
    base = os.path.realpath(root)
    target = os.path.realpath(os.path.join(base, *parts))
    if os.path.commonpath([base, target]) != base or not os.path.isfile(target):
        return None
    if Path(target).suffix.lower() not in TYPES:
        return None
    return Path(target)


def handle(method: str, subpath: str, query: Mapping[str, list[str]], headers: Mapping[str, str],
           root: Path = ROOT) -> tuple[int, dict[str, str], Iterable[bytes]]:
    if method != "GET":
        return _json(501, {"error": "vendor files are read-only"})
    path = resolve(subpath, root)
    if path is None:
        return _json(404, {"error": f"no vendored file {subpath!r}"})
    stat = path.stat()
    etag = f'"{stat.st_size:x}-{stat.st_mtime_ns:x}"'
    sent = next((value for key, value in (headers or {}).items() if key.lower() == "if-none-match"), None)
    common = {"ETag": etag, "Cache-Control": "no-cache"}
    if sent == etag:
        return 304, {**common, "Content-Length": "0"}, [b""]
    body = path.read_bytes()
    return 200, {**common, "Content-Type": TYPES[path.suffix.lower()], "Content-Length": str(len(body))}, [body]
