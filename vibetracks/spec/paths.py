"""Paths in what the spec runner writes, made portable: relative to the checkout, or a basename "(outside the repo)".

    portable_text(text, root)    a traceback or a message: every path inside ``root`` relative to it, every other
                                 host path its basename plus " (outside the repo)"
    portable_path(value, root)   one value that is a path as a whole (a check's ``file``, a bug report's ``source``,
                                 which may hold spaces); anything else is read as text
    portable(value, root)        the same over every string in a JSON value (an item row, the feature tree)

WHY (P-04): items and the tree travel. A space syncs to every machine of the owner, and an export copies items at
evidence ``media``; a ``/home/<user>/…`` path there names a machine and a person, and the export's leak scan
(vibetracks/core/export.py ``ABSOLUTE``) refuses the whole share for one. The checkout's own paths become relative,
which says more on every machine; a path outside it keeps only its file name. Old items stay as written (append-only).

What counts as a host path, so a URL route such as ``/spec/doc`` or ``/health`` in a message is left alone:

- whatever the leak scan refuses: ``/home/<x>``, ``/Users/<x>``, ``/root/<x>``, ``~/…``, a drive letter, ``file://``;
- a path under a system root (``/tmp``, ``/usr``, ``/opt``, ``/var``, …);
- any other path whose first two segments are a folder on this machine.

A path starts where the leak scan's does (the start of the text, or after a space, quote, bracket, ``=``, ``,``, ``:``
…), so ``vibetracks/home/static`` and ``https://host/a/b`` are never touched.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

OUTSIDE = " (outside the repo)"
#: Where a path may start: the leak scan's own PATH_START (vibetracks/core/export.py).
PATH_START = r"(?:(?<=[\s\"'(\[{=,<>`|:;])|^)"
#: Characters a path token stops at in free text: whitespace, quotes, brackets and the separators around paths in
#: tracebacks and messages (``file.py:12:``, ``"…", line 3``). A path with a space is cut at it, so only its head is
#: rewritten; nothing of a host prefix survives.
_STOP = r"\s\"'<>|,;:()\[\]{}`"
TOKEN = re.compile(PATH_START + r"(?P<scheme>file://)?(?P<path>~[/\\][^" + _STOP + r"]*|[A-Za-z]:[/\\][^" + _STOP
                   + r"]*|/[^" + _STOP + r"]+)", re.M)
WHOLE = re.compile(r"^(?:file://|~[/\\]|[A-Za-z]:[/\\]|/)")
USER_ROOTS = {"home", "Users", "root"}
SYSTEM_ROOTS = {"tmp", "var", "private", "opt", "usr", "etc", "mnt", "media", "srv", "nix", "snap", "proc", "run",
                "dev", "bin", "sbin", "lib", "lib64", "Volumes", "Library", "System", "Applications"}


def _roots(root: Path) -> list[str]:
    """The checkout's spellings, longest first: as given and its realpath (a symlinked folder prints either)."""

    forms = {str(root).rstrip("/"), os.path.realpath(root).rstrip("/")}
    return sorted((f for f in forms if f and f != "/"), key=len, reverse=True)


def is_host_path(path: str) -> bool:
    """Whether ``path`` (absolute, as a whole) names a place on some machine rather than a URL route."""

    if path.startswith(("~/", "~\\")) or re.match(r"^[A-Za-z]:[/\\]", path):
        return True
    if not path.startswith("/") or path.startswith("//"):
        return False
    parts = path.split("/")[1:]
    if not parts or not parts[0]:
        return False
    if parts[0] in USER_ROOTS:
        return len(parts) >= 2 and bool(parts[1])
    if len(parts) < 2 or not parts[1]:
        return False
    if parts[0] in SYSTEM_ROOTS:
        return True
    return os.path.isdir("/" + parts[0] + "/" + parts[1])


def basename(path: str) -> str:
    name = next((part for part in reversed(re.split(r"[/\\]", path)) if part), "")
    return name or path


def _relative(value: str, root: Path) -> str | None:
    """``value`` relative to the checkout when it is inside it (``.`` for the checkout itself), else None."""

    for form in _roots(root):
        if value == form:
            return "."
        if value.startswith(form + "/"):
            return value[len(form) + 1:] or "."
    return None


def portable_path(value: str, root: Path) -> str:
    """One whole path value made portable; a value that is not a host path is read as text."""

    text = value.strip()
    path = text[len("file://"):] if text.startswith("file://") else text
    inside = _relative(path, root)
    if inside is not None:
        return inside
    if text.startswith("file://") or is_host_path(path):
        return basename(path) + OUTSIDE
    return portable_text(value, root)


def portable_text(text: str, root: Path) -> str:
    """Every path in ``text`` made portable: the checkout's relative, any other host path its basename."""

    if not text or not isinstance(text, str):
        return text
    for form in _roots(root):
        # the checkout's paths, then itself: "File \"<root>/tests/a.py\"" -> "File \"tests/a.py\"", "<root>" -> "."
        text = re.sub(PATH_START + re.escape(form) + r"(/|(?=[" + _STOP + r"]|$))",
                      lambda match: "" if match.group(1) else ".", text, flags=re.M)

    def swap(match: re.Match) -> str:
        path = match.group("path")
        if match.group("scheme") or is_host_path(path):
            return basename(path) + OUTSIDE
        return match.group(0)

    return TOKEN.sub(swap, text)


def portable(value: Any, root: Path) -> Any:
    """``value`` with every string made portable (a string that is a path as a whole by ``portable_path``)."""

    if isinstance(value, str):
        if "\n" not in value and WHOLE.match(value.strip()):
            return portable_path(value, root)
        return portable_text(value, root)
    if isinstance(value, dict):
        return {key: portable(item, root) for key, item in value.items()}
    if isinstance(value, list):
        return [portable(item, root) for item in value]
    return value


__all__ = ["OUTSIDE", "basename", "is_host_path", "portable", "portable_path", "portable_text"]
