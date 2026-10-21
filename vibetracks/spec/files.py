"""One atomic write for every file the spec runner keeps: a temp file beside the target, then a rename.

    write_atomic(path, text)                   -> True (written)
    write_atomic(path, text, if_changed=True)  -> False when the file already holds exactly these bytes

WHY not ``tempfile.mkstemp``: it creates the file 0600, and ``os.replace`` keeps that mode, so a producer folder in a
space ended up ``-rw-------`` (P-03: ``kpi_catalog.json``, ``history.json``, every item file), unlike the files the
same runner appends to. The temp file here is opened with mode 0o666 and ``O_EXCL``, so the kernel applies the umask
exactly as it does for ``open(path, "w")``: the mode is the umask's, never a constant.

WHY ``if_changed``: a file a peer syncs is rewritten only when its bytes change (PEP 0011 §2.2, "How producers write"),
so folder-sync uploads, and copies to its trash, only real changes (``tree.json``, contract C(3)).
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path

MODE = 0o666


def write_atomic(path: Path, text: str, *, if_changed: bool = False) -> bool:
    """Write ``text`` (UTF-8) to ``path`` through a temp file and a rename; the mode follows the umask."""

    data = text.encode("utf-8")
    if if_changed:
        try:
            if path.read_bytes() == data:
                return False
        except OSError:
            pass
    tmp = path.parent / f".{path.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), MODE)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return True


__all__ = ["MODE", "write_atomic"]
