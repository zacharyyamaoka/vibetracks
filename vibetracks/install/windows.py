"""Is this process inside a packaged (MSIX/APPX) app? Windows only; ``None`` everywhere else (PEP 0011 §8).

WHY the installer asks: a packaged app, Claude Desktop's for one, virtualizes AppData and the registry for every
process it starts, its terminal included. Tools installed from there, the PATH change and the logon task would be
invisible to Task Scheduler and to a new terminal, so the install would look done and nothing would run.
``GetCurrentPackageFullName`` answers APPMODEL_ERROR_NO_PACKAGE for an ordinary process.
"""

from __future__ import annotations

import sys
from typing import Callable

APPMODEL_ERROR_NO_PACKAGE = 15700
ERROR_INSUFFICIENT_BUFFER = 122
ERROR_SUCCESS = 0


def _probe_kernel32() -> tuple[int, str | None]:
    """(return code, package full name) from kernel32.GetCurrentPackageFullName; (NO_PACKAGE, None) where it is absent
    (before Windows 8 there were no packaged apps)."""

    import ctypes  # noqa: PLC0415 - Windows only, and only when asked
    from ctypes import wintypes  # noqa: PLC0415

    try:
        kernel32 = ctypes.WinDLL("kernel32")  # type: ignore[attr-defined]
        function = kernel32.GetCurrentPackageFullName
    except (AttributeError, OSError):
        return APPMODEL_ERROR_NO_PACKAGE, None
    function.argtypes = [ctypes.POINTER(wintypes.UINT), wintypes.LPWSTR]
    function.restype = wintypes.LONG
    length = wintypes.UINT(0)
    code = function(ctypes.byref(length), None)
    if code != ERROR_INSUFFICIENT_BUFFER or not length.value:
        return code, None
    # the first call's answer is the verdict; this second one only fetches the name for the message
    buffer = ctypes.create_unicode_buffer(length.value)
    named = function(ctypes.byref(length), buffer) == ERROR_SUCCESS
    return ERROR_INSUFFICIENT_BUFFER, (buffer.value or None) if named else None


def packaged_app(probe: Callable[[], tuple[int, str | None]] | None = None, platform: str | None = None) -> str | None:
    """The package this process runs inside, by name (``"a packaged app"`` when it has none), or None when it runs on
    its own. Only Windows has packages; ``probe`` and ``platform`` stand in for kernel32 and ``sys.platform`` in tests."""

    if (platform or sys.platform) != "win32":
        return None
    code, name = (probe or _probe_kernel32)()
    if code == APPMODEL_ERROR_NO_PACKAGE:
        return None
    if code == ERROR_INSUFFICIENT_BUFFER:
        return name or "a packaged app"
    # WHY an unknown answer lets the install go on: refusing on a code we can't read would block every install on a
    # Windows build that answers differently; the packaged case answers with the two codes above.
    return None


__all__ = ["APPMODEL_ERROR_NO_PACKAGE", "ERROR_INSUFFICIENT_BUFFER", "packaged_app"]
