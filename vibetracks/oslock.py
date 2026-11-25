"""One exclusive OS lock on an open file, on every platform vt runs on: ``flock`` on POSIX, ``msvcrt.locking`` on Windows.

    with open(path, "a+b") as handle:
        if not oslock.try_lock(handle):     # False: another process holds it
            ...
        oslock.lock(handle)                 # waits until it is free
        oslock.unlock(handle)               # or close the file: the kernel lets go when the process dies, too

WHY one helper: each lock site had its own ``import fcntl``, and the ones written without a Windows branch broke
``vt serve`` on Windows at import (CI windows, red since its first run). A site that needs a lock calls this; none
imports ``fcntl`` itself.

WHY Windows locks one byte at offset ``_NT_OFFSET``: ``msvcrt.locking`` locks a byte range from the file's position,
so every caller must lock the same one for it to be one lock, and the range is mandatory on Windows (a locked byte
cannot be read by another process). A byte far past any content (locking past the end is allowed) keeps the file's
text, such as a holder line, readable while it is held, as it is under ``flock``.

WHY ``lock`` polls ``LK_NBLCK`` on Windows rather than ``LK_LOCK``: ``LK_LOCK`` tries ten times a second apart and then
raises, so a second waiter on a build that takes minutes would go ahead without the lock.
"""

from __future__ import annotations

import errno
import os
import time
from typing import IO, Any

if os.name == "nt":
    import msvcrt

    fcntl: Any = None
else:
    import fcntl

    msvcrt: Any = None

__all__ = ["lock", "try_lock", "unlock"]

#: The byte Windows locks: past any lock file's content, inside what ``_locking``'s 32-bit position can reach.
_NT_OFFSET = 0x7FFF0000
#: Windows: how often ``lock`` asks again while another process holds the lock.
_NT_POLL_S = 0.05
#: Windows: how long ``try_lock`` keeps asking before it reports the lock held, and how often (see ``try_lock``).
_NT_GRACE_S = 2.0
_NT_GRACE_STEP_S = 0.025
#: What ``msvcrt.locking`` raises when the byte is held by another process (``EACCES``; ``EDEADLOCK`` after LK_LOCK's
#: retries).
_NT_BUSY = {errno.EACCES, getattr(errno, "EDEADLOCK", errno.EDEADLK), errno.EDEADLK}


def _nt(handle: IO[Any], mode: int) -> None:
    fd = handle.fileno()
    if hasattr(handle, "flush"):
        handle.flush()
    where = os.lseek(fd, 0, os.SEEK_CUR)
    os.lseek(fd, _NT_OFFSET, os.SEEK_SET)
    try:
        msvcrt.locking(fd, mode, 1)
    finally:
        os.lseek(fd, where, os.SEEK_SET)


def _try_nt(handle: IO[Any]) -> bool:
    """One non-blocking ask on Windows: True when taken, False when held."""

    try:
        _nt(handle, msvcrt.LK_NBLCK)
    except OSError as error:
        if error.errno in _NT_BUSY:
            return False
        raise
    return True


def try_lock(handle: IO[Any]) -> bool:
    """Take the lock without waiting: True when held now, False when another process holds it. Any other error
    (a closed file, a file system without locks) is raised.

    WHY Windows asks again for up to ``_NT_GRACE_S`` before saying False: the LockFileEx documentation says a
    process's locks are released when it terminates, but that "the time it takes the operating system to unlock
    these locks depends upon available system resources", so a try right after a holder exited can still see the
    lock held (CI windows: ``test_a_stale_lock_file_never_blocks_and_a_live_holder_does`` raised Busy straight after
    its holder was killed). A live holder is still reported busy, after the grace; ``flock`` (POSIX) releases
    synchronously, so there nothing waits."""

    if os.name == "nt":
        deadline = time.monotonic() + _NT_GRACE_S
        while not _try_nt(handle):
            if time.monotonic() >= deadline:
                return False
            time.sleep(_NT_GRACE_STEP_S)
        return True
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def lock(handle: IO[Any]) -> None:
    """Take the lock, waiting for as long as another process holds it."""

    if os.name == "nt":
        while not _try_nt(handle):
            time.sleep(_NT_POLL_S)
        return
    fcntl.flock(handle, fcntl.LOCK_EX)


def unlock(handle: IO[Any]) -> None:
    """Let go of the lock this process holds on ``handle``."""

    if os.name == "nt":
        _nt(handle, msvcrt.LK_UNLCK)
        return
    fcntl.flock(handle, fcntl.LOCK_UN)
