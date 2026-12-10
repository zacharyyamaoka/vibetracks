"""A space's view files (PEP 0021): the plain ``.base`` text behind a page, one file a person, an agent and the page all edit.

    <space>/views/feedback.base      the views of every track's Feedback tab: their columns, widths, order, filters, groups
    <space>/views/releases.base      the views of Home's Releases tab and a track's (PEP 0034)

Zach, 2026-10-30: "The core underlying model on all of these things in like aunderlying dataset, and then views on that dataset. The
classic view is jtue the unfiltered table. We represent all of thoose with essentially a .base file". So a drag on the page
rewrites this file (``act/base``), and a hand edit shows on the page within a tick: the file is in the space, the watcher sees it
(views/live.py), ``vt state`` carries its text in the bundle, and the push does the rest. This is Principle #1 with no verb in
between: the file IS the agent's half.

WHY in the bundle and not a route of its own: a page reads bundles (PEP 0011, P6), and a served bundle with no tick still shows the
views as they were computed. WHY a default in the package: every space starts from the same sheet, written once; after that the
file is the person's and vt never rewrites it (it is the page that writes, and only when asked). Each machine keeps its own, as it
keeps its own raw files (PEP 0020): the views are how this desk looks at the data, never the data.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path
from typing import Any, Mapping

import yaml

#: The view files a space has, by name. A new one is a line here and its default in home/static/.
NAMES = ("feedback", "releases")
FOLDER = "views"
MAX_BYTES = 64 * 1024
STATIC = Path(__file__).resolve().parents[1] / "home" / "static"
#: The sha256 of every default vt has shipped before the current one. A file that still is one of these was never touched, so it is vt's
#: own and follows the default; any other text is the person's and stays. Add the old file's hash when a default changes.
SHIPPED = {"feedback": frozenset({
    "f3168f4b9898bc37973b6c52c77dfc13656f7b34c0a519b71446ed78f29c4724",
    "ebcf690c5596c39b7ff1e59dec75bf416ee88def0862d0f1e6ae5a301b27ee1c",
    "ab2227d7569d85c0c7e955bf163670d7ec29991fff44ef7cede5aa6988f6d680",
    "c73071eb7209329bf07e9b198ecb5b2b71e412e3e87daa662270af942738429d",
})}


class Refused(ValueError):
    """A view file vt will not write, in words a page can show."""


def path_of(root: Path, name: str) -> Path:
    return Path(root) / FOLDER / f"{name}.base"


def default_text(name: str) -> str:
    return (STATIC / f"{name}.base").read_text(encoding="utf-8")


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # WHY a dot name: the watcher skips it (views/live.py), so a write wakes the tick once, with the whole file in place
    handle, temp = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as out:
            out.write(text)
        os.replace(temp, path)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def seed(root: Path) -> int:
    """Write each view file a space does not have yet, and bring one nobody touched up to the default; an edited one stays as it is."""

    written = 0
    for name in NAMES:
        path = path_of(root, name)
        if not path.exists() or _unedited(path, name):
            _write(path, default_text(name))
            written += 1
    return written


def _unedited(path: Path, name: str) -> bool:
    """Whether the file is, to the byte, a default vt shipped earlier."""

    try:
        held = path.read_bytes()
    except OSError:
        return False
    return hashlib.sha256(held).hexdigest() in SHIPPED.get(name, ())


def check(text: Any) -> None:
    """Refuse what could not be a view file. The page parses it again; a hand edit can be anything and is shown as a problem."""

    if not isinstance(text, str) or not text.strip():
        raise Refused("a view file is text")
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise Refused(f"a view file is at most {MAX_BYTES // 1024} KB")
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise Refused(f"not a .base file: {error}") from error
    if not isinstance(doc, dict) or not isinstance(doc.get("views"), list) or not doc["views"]:
        raise Refused("a .base file lists its views: under views:")


def write(root: Path, name: str, text: str) -> Path:
    """The page's write. Only a known name, so the path is never the page's to choose."""

    if name not in NAMES:
        raise Refused(f"no view file {name!r}")
    check(text)
    path = path_of(root, name)
    _write(path, text)
    return path


def report(roots: Mapping[str, Path]) -> dict[str, Any]:
    """{space: {name: {path, text}}} for what is on this machine; {} when nothing is, so such a bundle stays what it was."""

    out: dict[str, Any] = {}
    for space, root in sorted(roots.items()):
        for name in NAMES:
            path = path_of(root, name)
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            out.setdefault(space, {})[name] = {"path": str(path), "text": text}
    return out


__all__ = ["FOLDER", "MAX_BYTES", "NAMES", "Refused", "SHIPPED", "check", "default_text", "path_of", "report", "seed", "write"]
