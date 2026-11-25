"""Open a file by a canonical path without following a symlink at ANY component.

    fd = open_no_symlinks("/home/bam/repo/reports/run.html")   # -> an fd on a regular file, or UnsafePath

WHY walk the path one component at a time with ``dir_fd`` (audit 2026-10-05, finding 2): ``O_NOFOLLOW`` guards only
the LAST component. A served file is checked by its canonical path (``os.path.realpath``) and then opened; if a parent
directory is swapped for a symlink between the check and the open, a plain ``os.open(path, O_NOFOLLOW)`` follows that
parent link and streams a file nobody listed, with the listed file's content type (``/proc/self/root/...`` is the
same thing standing still: ``self`` is a symlink). Opening each directory with ``O_NOFOLLOW | O_DIRECTORY`` relative to
the one before closes that gap: every component is checked by the kernel at the moment it is traversed.

WHY refusing every symlink is correct, not over-strict: callers pass the target they recorded as ``realpath`` when
they built their allowlist, so a legitimate canonical path holds no symlink at all; one seen at open time is a
substitution. Linux ``openat2(RESOLVE_NO_SYMLINKS)`` does the same in one call, but the stdlib has no binding for it.

Windows (no ``dir_fd``, ``O_NOFOLLOW`` or ``O_DIRECTORY``) gets the same guarantee another way: open the canonical
path, then ask the kernel which file the handle is (``GetFinalPathNameByHandleW``, every symlink and junction resolved)
and refuse it unless that is the path asked for. WHY after the open and on the handle: the handle is what will be
read, so a link swapped in at any component before the open shows in its final path, and one swapped after cannot
change what it reads. (A check of the path itself, before or after, is the race this module exists to close.)

Stdlib only. A path that is not already canonical (relative, ``.``/``..``/empty components, a trailing separator) is
refused rather than normalised: the caller must open exactly what it recorded.
"""

from __future__ import annotations

import errno
import ntpath
import os
import stat

__all__ = ["UnsafePath", "open_no_symlinks"]


class UnsafePath(OSError):
    """The path is not a canonical path to a regular file reachable without a symlink (``errno`` says which way)."""


# WHY only off Windows: these flags do not exist there, and reading them at import broke vt serve on Windows (CI
# windows); Windows opens by path and checks the handle instead (``_open_nt``).
if os.name != "nt":
    _DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    #: WHY O_NONBLOCK on the final open: a FIFO swapped in for the file would otherwise block the open forever, before
    #: the fstat below can refuse it. It is cleared again once the fd is known to be a regular file.
    _FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK | getattr(os, "O_NOCTTY", 0)


def _components(canonical_path: str) -> list[str]:
    if not isinstance(canonical_path, str) or not canonical_path.startswith("/"):
        raise UnsafePath(errno.EINVAL, "not an absolute path", canonical_path)
    if "\x00" in canonical_path:
        raise UnsafePath(errno.EINVAL, "path holds a NUL byte", canonical_path)
    parts = canonical_path[1:].split("/")
    if not parts or any(part in ("", ".", "..") for part in parts):
        raise UnsafePath(errno.EINVAL, "not a canonical path (empty, '.' or '..' component)", canonical_path)
    return parts


def open_no_symlinks(canonical_path: str) -> int:
    """An fd (``O_RDONLY``, close-on-exec) on the regular file at ``canonical_path``, or ``UnsafePath``.

    Every directory on the way is opened with ``O_NOFOLLOW | O_DIRECTORY`` relative to its parent's fd, and the file
    with ``O_NOFOLLOW``: a symlink at any component fails with ``ELOOP`` (or ``ENOTDIR``) and becomes ``UnsafePath``.
    The opened file must be a regular file (``fstat``: ``S_ISREG``). The caller owns the returned fd. On Windows, see
    the module's docstring: the handle's final path must be ``canonical_path``.
    """
    if os.name == "nt":
        return _open_nt(canonical_path)
    parts = _components(canonical_path)
    parent = os.open("/", _DIR_FLAGS)
    try:
        for name in parts[:-1]:
            try:
                child = os.open(name, _DIR_FLAGS, dir_fd=parent)
            except OSError as error:
                _refuse_substitution(error, canonical_path, name)
                raise
            os.close(parent)
            parent = child
        try:
            fd = os.open(parts[-1], _FILE_FLAGS, dir_fd=parent)
        except OSError as error:
            _refuse_substitution(error, canonical_path, parts[-1])
            raise
    finally:
        os.close(parent)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise UnsafePath(errno.EINVAL, "not a regular file", canonical_path)
        os.set_blocking(fd, True)  # clears O_NONBLOCK (F_GETFL/F_SETFL), without importing the POSIX-only fcntl
    except BaseException:
        os.close(fd)
        raise
    return fd


def _refuse_substitution(error: OSError, path: str, component: str) -> None:
    """Raise ``UnsafePath`` when ``error`` means a symlink sat at ``component``; otherwise return, and the caller
    re-raises the plain error (ENOENT, EACCES, ...) so "gone" stays distinguishable from "substituted"."""
    if error.errno in (errno.ELOOP, errno.ENOTDIR, errno.EMLINK):
        raise UnsafePath(error.errno, f"a symlink (or non-directory) at component {component!r}", path) from error


# ------------------------------------------------------------------------------------------------ Windows


def _nt_components(canonical_path: str) -> tuple[str, list[str]]:
    """``(drive, names)`` of a canonical Windows path (``C:\\a\\b.md``, ``\\\\server\\share\\b.md``, or either behind the
    ``\\\\?\\`` prefix ``realpath`` keeps on a path too long for the old limit), or ``UnsafePath``.

    WHY backslashes only and no ``\\\\.\\`` device path: ``os.path.realpath`` on Windows writes neither, and a device path
    can name a pipe or a raw disk."""

    if not isinstance(canonical_path, str) or "\x00" in canonical_path:
        raise UnsafePath(errno.EINVAL, "not a path, or it holds a NUL byte", canonical_path)
    plain = _nt_plain(canonical_path)
    if "/" in plain or plain.startswith("\\\\.\\") or plain.startswith("\\\\?\\"):
        raise UnsafePath(errno.EINVAL, "not a canonical path (a '/' or a device path)", canonical_path)
    drive, rest = ntpath.splitdrive(plain)
    if not drive or not rest.startswith("\\"):
        raise UnsafePath(errno.EINVAL, "not an absolute path", canonical_path)
    names = rest[1:].split("\\")
    if any(name in ("", ".", "..") for name in names):
        raise UnsafePath(errno.EINVAL, "not a canonical path (empty, '.' or '..' component)", canonical_path)
    return drive, names


def _nt_plain(path: str) -> str:
    """A path without the ``\\\\?\\`` prefix, as ``realpath`` writes it when it can: ``\\\\?\\C:\\x`` -> ``C:\\x``,
    ``\\\\?\\UNC\\server\\share\\x`` -> ``\\\\server\\share\\x``. ``GetFinalPathNameByHandleW`` always answers with it."""

    if path.startswith("\\\\?\\UNC\\"):
        return "\\\\" + path[len("\\\\?\\UNC\\"):]
    if path.startswith("\\\\?\\"):
        return path[len("\\\\?\\"):]
    return path


def _nt_final_path(fd: int) -> str:
    """The path of the file an fd is open on, every symlink and junction resolved (Windows only)."""

    import ctypes  # noqa: PLC0415 - Windows only
    import msvcrt  # noqa: PLC0415
    from ctypes import wintypes  # noqa: PLC0415

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    final_path = kernel32.GetFinalPathNameByHandleW
    final_path.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
    final_path.restype = wintypes.DWORD
    size = 512
    while True:
        buffer = ctypes.create_unicode_buffer(size)
        n = final_path(msvcrt.get_osfhandle(fd), buffer, size, 0)  # FILE_NAME_NORMALIZED | VOLUME_NAME_DOS
        if n == 0:
            raise ctypes.WinError(ctypes.get_last_error())
        if n < size:
            return buffer.value
        size = n + 1


def _open_nt(canonical_path: str) -> int:
    _nt_components(canonical_path)
    try:
        fd = os.open(canonical_path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOINHERIT", 0))
    except PermissionError as error:
        # WHY: Windows refuses to open a directory as a file (EACCES) where POSIX opens it and fstat refuses it
        if os.path.isdir(canonical_path):
            raise UnsafePath(errno.EINVAL, "not a regular file", canonical_path) from error
        raise
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise UnsafePath(errno.EINVAL, "not a regular file", canonical_path)
        final = _nt_plain(_nt_final_path(fd))
        # WHY normcase: NTFS names are case-insensitive, so a different case is the same file, never a substitution
        if ntpath.normcase(final) != ntpath.normcase(_nt_plain(canonical_path)):
            raise UnsafePath(errno.ELOOP, f"a symlink or junction on the way: it opens {final!r}", canonical_path)
    except BaseException:
        os.close(fd)
        raise
    return fd
