"""A vault's property types (``<vault>/.obsidian/types.json``), the write behind the note panel's "Property type" menu (PEP 0023).

    vt property-type <key> <type|auto> [--vault DIR]

The same write is the page's ``act/property``: ``{key, type}``, ``type`` being a name from :data:`TYPES` or ``"auto"`` (Obsidian's
Automatic: the key leaves the file). Everything else in the file stays, in its order, in the 2-space JSON Obsidian writes, and the
file is replaced atomically, so Obsidian never reads half of it.

A running Obsidian keeps its own copy of the types in memory and may write that over this file later. That loses a type set here;
it corrupts nothing, and setting the type again (here or in Obsidian) restores it.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from . import feedback_notes as fn

#: What Obsidian stores in ``types``: ``aliases`` and ``tags`` are the two keys that have a type of their own.
TYPES = ("text", "multitext", "number", "checkbox", "date", "datetime", "aliases", "tags")
AUTO = "auto"
KEY_MAX = 200


class PropertyError(ValueError):
    """A refusal that says why: the page shows it, the CLI prints it."""


def path_of(root: Path) -> Path:
    return Path(root) / ".obsidian" / "types.json"


def load(root: Path) -> dict[str, Any]:
    """The whole file as Obsidian holds it, ``{"types": {}}`` when there is none. A file that is not that is refused, never replaced."""

    path = path_of(root)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"types": {}}
    except (OSError, ValueError) as error:
        raise PropertyError(f"{path} could not be read: {error}") from error
    if not isinstance(data, dict) or not isinstance(data.get("types", {}), dict):
        raise PropertyError(f"{path} is not Obsidian's types file (an object holding \"types\")")
    data.setdefault("types", {})
    return data


def types_of(root: Path) -> dict[str, str]:
    """``types`` for a reader: a missing or unreadable file is no types, never an error."""

    try:
        return {str(k): v for k, v in load(root)["types"].items() if isinstance(v, str)}
    except PropertyError:
        return {}


def set_type(root: Path, key: str, type_: str | None) -> dict[str, str]:
    """Set ``key``'s type, or with ``None``/``"auto"`` remove it; the new ``types``. WHY a refusal on an unknown type: Obsidian reads
    the name back and a name it does not know would show on its Properties panel as nothing."""

    if not (Path(root) / ".obsidian").is_dir():
        raise PropertyError(f"{root} is not an Obsidian vault (no .obsidian folder)")
    if not isinstance(key, str) or not key.strip() or len(key) > KEY_MAX or any(ord(c) < 32 for c in key):
        raise PropertyError(f"a property name is one line of 1-{KEY_MAX} characters, not {key!r}")
    auto = type_ is None or type_ == AUTO
    if not auto and type_ not in TYPES:
        raise PropertyError(f"the type must be one of {', '.join(TYPES)} or {AUTO}, not {type_!r}")
    data = load(root)
    if auto:
        data["types"].pop(key, None)
    else:
        data["types"][key] = type_
    fn.write_atomic(path_of(root), json.dumps(data, indent=2, ensure_ascii=False))
    return dict(data["types"])


def vault_root(explicit: str | None = None) -> Path:
    """``--vault``, else the Obsidian vault the feedback folder lies in (``[feedback] folder`` in config.toml)."""

    from . import config as cfg  # noqa: PLC0415

    if explicit:
        return Path(explicit).expanduser()
    config = cfg.read_config()
    where = fn.vault_of(fn.home_folder(config), config)
    if not where:
        raise PropertyError("no Obsidian vault here: the feedback folder lies in none; name one with --vault DIR")
    return Path(where["root"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vt property-type", description="Set a property's type in the vault's .obsidian/types.json, "
                                     "the write behind the note panel's Property type menu; `auto` is Obsidian's Automatic.")
    parser.add_argument("key", help="The property's name, as written in a note's front matter")
    parser.add_argument("type", help=f"{', '.join(TYPES)}, or {AUTO}")
    parser.add_argument("--vault", help="The vault's folder (default: the one the feedback folder lies in)")
    parser.add_argument("--json", action="store_true", help="Print the vault's types afterwards")
    args = parser.parse_args(argv)
    try:
        types = set_type(vault_root(args.vault), args.key, args.type)
    except PropertyError as error:
        print(f"vt property-type: {error}", file=sys.stderr)
        return 1
    print(json.dumps(types, indent=2, ensure_ascii=False) if args.json else f"{args.key} → {types.get(args.key, AUTO)}")
    return 0


__all__ = ["AUTO", "TYPES", "PropertyError", "load", "main", "path_of", "set_type", "types_of", "vault_root"]
