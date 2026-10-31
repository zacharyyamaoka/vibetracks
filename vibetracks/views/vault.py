"""``GET api/vault/*``: what a feedback note's ``[[links]]`` and ``![[embeds]]`` point at (PEP 0023).

    GET api/vault/resolve?target=<words>&from=<note file>   {exists, path, uri}
    GET api/vault/file?target=<words>&from=<note file>      a picture, a video or a note's text

Zach, 2026-10-31: "if I want to be able to access all of my other obsidan notes... (which I do)". A link in a note is resolved the
way Obsidian does, against the whole vault: a path from the note's folder, a path from the vault's root, else the name anywhere,
the note's own folder first and then the shortest path. Aliases do not resolve, in Obsidian or here.

Only the owner's vt serve answers, loopback as every route, and only inside the vault's root, never through a symlink, and only the
kinds in ``TYPES``. With no vault the root is the folder above the notes, so `![[../attachments/x.png]]` still draws.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Mapping

TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp",
         ".svg": "image/svg+xml", ".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime",
         ".md": "text/markdown; charset=utf-8"}
SKIP = {".git", ".obsidian", ".trash", ".claude", "node_modules", "__pycache__", ".venv"}
#: A new note should resolve soon after it is made; a walk of a big vault should not run per link.
FRESH_S = 15.0
WALK = """
import os, sys
root, skip = sys.argv[1], set(sys.argv[2:])
for folder, dirs, files in os.walk(root, followlinks=False):
    dirs[:] = [d for d in dirs if d not in skip]
    rel = os.path.relpath(folder, root).replace(os.sep, "/")
    for name in files:
        print(name if rel == "." else rel + "/" + name)
"""


@dataclass
class Index:
    root: Path
    names: dict[str, list[str]] = field(default_factory=dict)
    paths: set[str] = field(default_factory=set)
    at: float = 0.0

    def refresh(self) -> None:
        """Every file a link can name. WHY in a child process: a vault has thousands of folders, and a walk in vt serve's own process
        gives up the GIL at each one to a pass that keeps it for 5 ms: seconds for a click on a link."""

        out = subprocess.run([sys.executable, "-S", "-c", WALK, str(self.root), *sorted(SKIP)], capture_output=True, text=True, encoding="utf-8", timeout=60)
        names: dict[str, list[str]] = {}
        paths: set[str] = set()
        for path in out.stdout.splitlines():
            if PurePosixPath(path).suffix.lower() in TYPES:
                paths.add(path.casefold())
                names.setdefault(PurePosixPath(path).name.casefold(), []).append(path)
        self.names, self.paths, self.at = names, paths, time.monotonic()

    def fresh(self) -> "Index":
        """The index: the first time, now; after that as it stands, and a new look behind the answer when it is old."""

        if not self.at:
            self.refresh()
        elif time.monotonic() - self.at > FRESH_S:
            self.at = time.monotonic()
            threading.Thread(target=self.refresh, name="vt-vault-index", daemon=True).start()
        return self


_indexes: dict[str, Index] = {}


def index_of(root: Path) -> Index:
    return _indexes.setdefault(str(root), Index(Path(root))).fresh()


def clean(target: str) -> str:
    """The file a link names: its `#heading` and `|alias` off."""

    return target.split("|", 1)[0].split("#", 1)[0].strip()


def resolve(index: Index, target: str, source: str | None = None) -> str | None:
    """The vault-relative path ``target`` opens from the note at ``source`` (vault-relative), or None: Obsidian's order."""

    want = clean(target)
    if not want:
        return None
    here = str(PurePosixPath(source).parent) if source else "."
    tries = [want] if Path(want).suffix.lower() in TYPES else [f"{want}.md", want]
    for name in tries:
        if name.startswith(("./", "../")):
            parts: list[str] = [] if here == "." else here.split("/")
            for seg in name.split("/"):
                if seg == "..":
                    if not parts:
                        return None
                    parts.pop()
                elif seg != ".":
                    parts.append(seg)
            found = "/".join(parts)
            if found.casefold() in index.paths:
                return next(p for p in index.names.get(parts[-1].casefold(), []) if p.casefold() == found.casefold())
            continue
        if "/" in name:
            hits = [p for p in index.names.get(name.rsplit("/", 1)[1].casefold(), [])
                    if p.casefold() == name.casefold() or p.casefold().endswith(f"/{name.casefold()}")]
        else:
            hits = index.names.get(name.casefold(), [])
        if hits:
            same = [p for p in hits if str(PurePosixPath(p).parent) == here]
            return sorted(same or hits, key=lambda p: (p.count("/"), len(p), p))[0]
    return None


def source_of(root: Path, folders: list[Path], name: str | None) -> str | None:
    """A note's vault-relative path from its file name: only a file in a feedback folder may be a `from`."""

    if not name or "/" in name or "\\" in name:
        return None
    for folder in folders:
        if (folder / name).is_file():
            try:
                return (folder / name).relative_to(root).as_posix()
            except ValueError:
                return None
    return None


def answer(root: Path, folders: list[Path], query: Mapping[str, list[str]], vault: Mapping[str, str] | None) -> dict[str, Any]:
    from ..core import feedback_notes as fn  # noqa: PLC0415

    target = (query.get("target") or [""])[0]
    path = resolve(index_of(root), target, source_of(root, folders, (query.get("from") or [None])[0]))
    return {"exists": path is not None, "path": path, **({"uri": fn.obsidian_uri(root / path, vault)} if path and vault else {})}


def file_of(root: Path, folders: list[Path], query: Mapping[str, list[str]]) -> tuple[Path, str] | None:
    """(the file, its media type) a link names inside the root, or None."""

    target = (query.get("target") or [""])[0]
    path = resolve(index_of(root), target, source_of(root, folders, (query.get("from") or [None])[0]))
    if path is None:
        return None
    full = root / path
    real, base = os.path.realpath(full), os.path.realpath(root)
    if os.path.commonpath([real, base]) != base or not os.path.isfile(real):
        return None
    return Path(real), TYPES[full.suffix.lower()]


__all__ = ["FRESH_S", "Index", "TYPES", "answer", "clean", "file_of", "index_of", "resolve", "source_of"]
