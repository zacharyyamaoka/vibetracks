"""Vendored third-party files for the home, served at ``/vendor`` by vt serve (vibetracks/views/serve.py).

    GET /vendor/<path>  -> a file under vibetracks/home/static/vendor/, e.g. perspective/cdn/perspective.js

The page reaches it relative to itself, so it works under any prefix. First tenant: Perspective 5.6.0 (Apache-2.0,
@perspective-dev/*), the engine under <vt-pivot> (static/pivot.js); static/vendor/perspective/README.md says what was
copied from where.

WHY a mount of its own and not ``home/static``: ``api._static`` serves a flat allowlist of the files directly in
static/ and knows no ``.wasm``; Perspective's ES modules fetch ``../wasm/*.wasm`` relative to themselves, so they need
their folder layout kept and ``application/wasm`` (WebAssembly.compileStreaming refuses anything else).
WHY no CDN: the home must work offline and on a machine with no internet (Zach's hub, the Windows box).

**Versioned paths (PEP 0023 Stage 0).** ``/vendor/<lib>@<version>/<path>`` is the same file, and answers only for the version on
disk now (:func:`version_of`, the build's manifest hash); any other version is a 410. WHY: on 2026-10-31 Zach's Preview window, open
for 27 hours, held the old data-ui.js in its module map; the vendor update had landed 25 hours before, so its first table view in that
life fetched the new views/table.js and linked it against the old core: "does not provide an export named 'fmtClock'". A lazy chunk has
no version of its own: it finds ``../data-ui.js`` by URL. With the version in the path a whole kit is one namespace, so a page can
never link one build's chunk to another's core: it gets a clean refusal, and reloads (static/core.js ``VT.checkKit``).

Only files under the vendor folder, with a suffix in ``TYPES``, are served: ``..``, absolute paths, backslashes, NUL
and symlinks that leave the folder answer 404. Answers carry an ETag (size and mtime) so a warm load revalidates
with a 304 instead of re-reading 3 MB of WebAssembly. GET only. Stdlib only.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Iterable, Mapping
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent / "static" / "vendor"
TYPES = {".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".wasm": "application/wasm", ".json": "application/json",
         ".md": "text/markdown; charset=utf-8", ".txt": "text/plain; charset=utf-8",
         # PEP 0025: a box's own data-ui view file (the blackbox_agent viewer's feedback.base), which the roll-up reads
         ".base": "text/yaml; charset=utf-8"}
VERSIONED = re.compile(r"^/([a-z0-9-]+)@([0-9a-f]{12})(/.*)$")


def _json(status: int, payload: object) -> tuple[int, dict[str, str], list[bytes]]:
    body = json.dumps(payload).encode("utf-8")
    return status, {"Content-Type": "application/json; charset=utf-8", "Content-Length": str(len(body))}, [body]


def version_of(lib: str, root: Path = ROOT) -> str | None:
    """The 12 hex characters that name this build of a vendored library: its VENDOR.json's manifest hash. None for a library that has none."""

    try:
        sha = json.loads((Path(root) / lib / "VENDOR.json").read_text(encoding="utf-8")).get("manifest_sha256")
    except (OSError, ValueError):
        return None
    return sha[:12] if isinstance(sha, str) and len(sha) >= 12 else None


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
    pinned = VERSIONED.match(subpath)
    if pinned:
        lib, version, rest = pinned.groups()
        now = version_of(lib, root)
        if version != now:
            return _json(410, {"error": f"{lib}@{version} is not the build on this machine ({now}): reload the page", "reload": True})
        subpath = f"/{lib}{rest}"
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
