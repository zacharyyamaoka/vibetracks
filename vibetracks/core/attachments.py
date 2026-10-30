"""Attachments (PEP 0020): the images and video a row holds, stored once in the space and named by their content.

WHY (Zach, 2026-10-30): "very oftena picture is worth 100% words right." and "deifntily not desireable to have like
duplicates copies of verything...". So a file is stored once, at ``<space>/attachments/<name>``, and a row only names it;
the same image pasted into two rows is one file.

``<name>`` is the first 32 hex digits of the file's sha256 and the extension of the type its first bytes say it is
(never the name or the type a client claims). WHY the type from the bytes: the name decides how ``vt serve`` serves the
file (``views/refs.py``), and only raster images and video are stored: no SVG or HTML, which could run in the page.

Sync: each machine holds its own attachments at its own root and folder-sync carries them to ``hosts/<peer>/`` like any
other file, so one copy per machine that attached it, identical by construction, and a name never collides. A name is
looked up here first, then in each peer's copy (:func:`locate`); a row may reach a machine before its file does, and
then reads ``missing`` until the next sync.

Nothing is ever deleted here: a row that stops naming a file leaves the file (records are never rewritten either, and
an older record still names it).
"""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
from pathlib import Path
from typing import BinaryIO

FOLDER = "attachments"
NAME = re.compile(r"^[0-9a-f]{32}\.(png|jpg|gif|webp|mp4|webm)$")
#: The most one attachment may be. WHY this much: a 60 s screen recording, and each one is uploaded by every sync.
MAX_BYTES = 100 * 1024 * 1024
KINDS = {"png": "image", "jpg": "image", "gif": "image", "webp": "image", "mp4": "video", "webm": "video"}
CHUNK = 1 << 16
SNIFF_BYTES = 16


class Refused(ValueError):
    """Not something a row can hold; the message says why in plain words."""


def sniff(head: bytes) -> str | None:
    """The extension the first bytes say, or None for anything but a raster image or a video."""

    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[4:8] == b"ftyp":
        return "mp4"
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        return "webm"
    return None


def kind_of(name: str) -> str:
    return KINDS[name.rsplit(".", 1)[1]]


def store(space_root: Path, stream: BinaryIO, limit: int = MAX_BYTES) -> tuple[str, int]:
    """Copy ``stream`` into ``<space_root>/attachments/`` and return ``(name, size)``. The same bytes twice are one file:
    the second copy is dropped. A temp file (a dot name, which nothing reads or syncs as a finished file) is renamed in,
    so a reader never sees half of one."""

    folder = Path(space_root) / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=str(folder), prefix=".incoming-")
    digest = hashlib.sha256()
    size = 0
    head = b""
    try:
        with os.fdopen(fd, "wb") as out:
            while True:
                chunk = stream.read(CHUNK)
                if not chunk:
                    break
                size += len(chunk)
                if size > limit:
                    raise Refused(f"an attachment is at most {limit // (1024 * 1024)} MB")
                if len(head) < SNIFF_BYTES:
                    head += chunk[:SNIFF_BYTES - len(head)]
                digest.update(chunk)
                out.write(chunk)
        if size == 0:
            raise Refused("an attachment needs some bytes")
        ext = sniff(head)
        if ext is None:
            raise Refused("a row holds images (PNG, JPEG, GIF, WebP) and video (MP4, WebM) only")
        name = f"{digest.hexdigest()[:32]}.{ext}"
        target = folder / name
        if target.exists():
            os.unlink(temp)
        else:
            os.replace(temp, target)
        return name, size
    except BaseException:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise


def store_path(space_root: Path, path: Path) -> str:
    """:func:`store` of a file on this machine: what ``vt feedback --observed-media <file>`` and a path typed into the
    raw file do. Refuses anything but a regular file."""

    path = Path(path).expanduser()
    if not path.is_file():
        raise Refused(f"no such file: {path}")
    with open(path, "rb") as stream:
        return store(space_root, stream)[0]


def locate(space_root: Path, name: str) -> str | None:
    """Who holds ``name``: ``self``, else the first peer (by id) whose synced copy has it, else None."""

    root = Path(space_root)
    if (root / FOLDER / name).is_file():
        return "self"
    try:
        peers = sorted(p for p in (root / "hosts").iterdir() if p.is_dir())
    except OSError:
        return None
    return next((peer.name for peer in peers if (peer / FOLDER / name).is_file()), None)


def view(space: str, space_root: Path, name: str) -> dict:
    """What the bundle says of one attachment: its name, kind and ref, or ``missing`` while no copy is on this machine."""

    holder = locate(space_root, name)
    out = {"name": name, "kind": kind_of(name)}
    if holder is None:
        return {**out, "missing": True}
    return {**out, "ref": f"f/{space}/{holder}/{FOLDER}/{name}"}


__all__ = ["FOLDER", "KINDS", "MAX_BYTES", "NAME", "Refused", "SNIFF_BYTES", "kind_of", "locate", "sniff", "store", "store_path", "view"]
