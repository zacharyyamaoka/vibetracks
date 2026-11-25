"""A file parsed once and kept until it changes: the stat-keyed memo under vt state's readers.

WHY (2026-11-13): the tick (vt serve's, ``vt service run``'s) re-read and re-parsed every file vt state reads on every
pass, though between two passes an agent fleet changes two small files. On the real machine that is ~150 MB in ~4,000
files (the whole event log, every producer's series, every spec run's items, ~2k feedback notes): ~60 % of a ~12 s
state pass, run every ~30 s, plus every feedback note again on each 10 s pass. The Stable vt serve burned 80-90 % of a
core around the clock with no page open. Now a file is parsed again only when its stat says it changed.

**What "changed" means.** :func:`stamp` is (size, modification time, change time, inode). A write moves the size or
the modification time and always the change time, which nothing sets back (a ``utime`` that restores an old
modification time still moves it); a replace (temp file, then rename) is a new inode. The bundle never reads a file
time (PEP 0011 §1, "Time"): as in PEP 0017's watcher, it is only the trigger to read again.

**Racily clean (git's rule).** File times tick at the kernel clock's granularity (a few ms), so a same-size rewrite
within one tick keeps every stat field. A file whose last change is younger than :data:`RACY_NS` is therefore read and
parsed every time and never kept; once it has been quiet that long, any later write moves its times past the kept ones.
A file being written right now (``pending.jsonl``, ``live.json``) costs exactly what it cost before.

**Shared, read-only.** What :func:`parsed` returns is the one kept value, handed to every caller: a caller copies it
before changing it (the readers here hand out a fresh outer list; ``tests/test_filecache.py`` proves a whole state pass
leaves the kept values as they were).
"""

from __future__ import annotations

import os
import threading
import time
from typing import Any, Callable, TypeVar

T = TypeVar("T")

#: A file changed this recently is not kept (see "Racily clean" above). 2 s is far above any file system's time tick
#: on Linux, macOS and Windows (NTFS 100 ns; FAT's 2 s is not a file system vt runs on).
RACY_NS = 2_000_000_000
#: Past this many kept files, the memo starts over (a pass reads ~4k on the real machine; a test run reads many more
#: one-off temp files, which are racy anyway and never kept).
MAX_FILES = 50_000

#: WHY no change time on Windows: there ``st_ctime`` is the creation time (deprecated since 3.12); the size, the
#: modification time, the file index and the racy rule still hold.
_WINDOWS = os.name == "nt"

_kept: dict[tuple[str, Any], tuple[tuple[int, int, int, int], Any]] = {}
_lock = threading.Lock()


def stamp(path: str | os.PathLike[str]) -> tuple[int, int, int, int] | None:
    """The file's (size, mtime_ns, ctime_ns, inode), or None while it is racily clean (changed within ``RACY_NS``).
    Raises OSError as ``os.stat`` does."""

    info = os.stat(path)
    changed = 0 if _WINDOWS else info.st_ctime_ns
    if time.time_ns() - max(info.st_mtime_ns, changed) < RACY_NS:
        return None
    return (info.st_size, info.st_mtime_ns, changed, info.st_ino)


def get(key: tuple[str, Any], seal: tuple[int, int, int, int] | None) -> tuple[bool, Any]:
    """(True, value) when ``key`` was kept under this same stamp, else (False, None)."""

    if seal is None:
        return False, None
    held = _kept.get(key)
    if held is not None and held[0] == seal:
        return True, held[1]
    return False, None


def put(key: tuple[str, Any], seal: tuple[int, int, int, int] | None, value: Any) -> None:
    """Keep ``value`` for ``key`` under ``seal``; a racy file (``seal`` None) is forgotten instead."""

    with _lock:
        if seal is None:
            _kept.pop(key, None)
            return
        if len(_kept) >= MAX_FILES and key not in _kept:
            _kept.clear()
        _kept[key] = (seal, value)


def parsed(path: str | os.PathLike[str], parse: Callable[[bytes], T]) -> T:
    """``parse(the file's bytes)``, the kept value when the file has not changed since it was parsed. ``parse`` is part
    of the key, so pass a module-level function, never a new lambda per call. Raises OSError as opening the file does,
    and whatever ``parse`` raises (nothing is kept then)."""

    name = os.fspath(path)
    seal = stamp(name)
    found, value = get((name, parse), seal)
    if found:
        return value
    with open(name, "rb") as handle:
        data = handle.read()
    value = parse(data)
    put((name, parse), seal, value)
    return value


#: One string per JSON key seen in a kept file (:func:`shared_keys`); started over past ``MAX_KEYS``.
_keys: dict[str, str] = {}
MAX_KEYS = 100_000
#: One string per string value seen lately in a kept file (:func:`shared_keys`); started over past ``MAX_VALUES``.
_values: dict[str, str] = {}
MAX_VALUES = 200_000
#: A longer string value (a message, a log tail) is kept as it is: it seldom repeats, and hashing it costs.
MAX_VALUE_LEN = 256


def shared_keys(value: Any) -> Any:
    """``value`` (parsed JSON) with every object key, and every string value up to ``MAX_VALUE_LEN`` characters,
    replaced by one shared string per text.

    WHY (2026-11-13): ``json.loads`` makes each line's keys anew, so the kept lines of the real machine held the same
    few dozen key strings ~2 million times over: sharing them cut the kept data by a third (690 MB to 440 MB of RSS for
    the spaces' JSONL). The value is equal to what it was, key order included. WHY a table of our own, not
    ``sys.intern``: an interned string lives forever, and a producer may key a map by its data.

    WHY the values too (2026-11-25): the same holds for what most lines say. An event line's host, schema, source, type
    and session id are its neighbours' (5 of a beat's 10 values, ~340 of its ~1,000 kept bytes), as are a series line's
    KPI, status and labels; on the real machine the kept event log was 458 MB for 134 MB of lines. The table is bounded
    and starts over when full: a value seen only once (an id, a time) costs a slot until then, a repeated one is held
    once per fill, and the strings it holds are nearly all held by the kept lines anyway."""

    kind = type(value)
    if kind is dict:
        if len(_keys) >= MAX_KEYS:
            _keys.clear()
        if len(_values) >= MAX_VALUES:
            _values.clear()
        out = {}
        for key, item in value.items():
            if type(key) is str:
                key = _keys.setdefault(key, key)
            sort = type(item)
            if sort is str:
                if len(item) <= MAX_VALUE_LEN:
                    item = _values.setdefault(item, item)
            elif sort is dict or sort is list:
                item = shared_keys(item)
            out[key] = item
        return out
    if kind is list:
        if len(_values) >= MAX_VALUES:
            _values.clear()
        return [(_values.setdefault(item, item) if len(item) <= MAX_VALUE_LEN else item) if type(item) is str
                else shared_keys(item) if type(item) in (dict, list) else item for item in value]
    return value


def clear() -> None:
    """Forget every kept file (tests)."""

    with _lock:
        _kept.clear()


__all__ = ["MAX_FILES", "MAX_KEYS", "MAX_VALUE_LEN", "MAX_VALUES", "RACY_NS", "clear", "get", "parsed", "put", "shared_keys",
           "stamp"]
