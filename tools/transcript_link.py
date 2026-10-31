#!/usr/bin/env python3
"""A moment of a chat, as a link into an Obsidian vault of chat exports: the ``vt feedback mine`` link command (PEP 0020).

    transcript_link.py --vault <vault> [--chats "<folder in the vault>"] [--scripts "<folder in the vault>"]

stdin: one JSON line ``{session, message, at, quote, dry_run}``. stdout: ``{ref, url}``, or ``{}`` when the moment can't be
linked (the note is missing, or does not hold the words).

It reuses what the vault already has and adds no store and no scheme:

- the chat's note is the one the vault's exporter made (``<date> — <first 8 of the id> (CHAT).md``), found by that name,
  never built; a note frozen before this message was said is re-exported first (``export-transcript.py <id> --force``,
  which keeps every block id already there);
- the anchor is a block id at the quoted paragraph, the vault's own citation form (Zach, 2026-10-30, /rate bad: "use the
  nomral block link syntax"), written through ``obsidian-edit.py`` only when a row is really being filed, so it is never
  added ahead of a link;
- ``ref`` is that block link as ``link-for`` prints it. ``url`` is the same place as an ``obsidian://open`` address, for a
  web page, which can't follow a ``[[link]]``.

``--dry-run`` (the line's ``dry_run``) writes nothing: it says where the link would land, or ``{}``.

A moment from a note (``session`` ``notes:<path>``, ``vt-adapter-notes``) is a link to the note's heading, ``[[note#heading]]``.
Nothing is written, dry or not: a person's own notes get no block ids from a machine, and there is nothing to export.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote as percent

BLOCK = re.compile(r" \^([A-Za-z0-9-]+)\s*$")
HEADING = re.compile(r"^#{1,6}\s+(.*?)\s*#*\s*$")
LINK_SYNTAX = re.compile(r"[#|^:%\[\]\\]+")


def note_of(chats: Path, native: str) -> Path | None:
    hits = sorted(chats.glob(f"* — {native[:8]} (CHAT).md"))
    return hits[-1] if hits else None


def line_of(text: str, quote: str) -> int | None:
    """The index of the line where the quote starts: its first 60 characters, or its first line when that is shorter."""

    head = quote.strip().splitlines()[0][:60].strip() if quote.strip() else ""
    if not head:
        return None
    lines = text.split("\n")
    in_body = False
    for index, line in enumerate(lines):
        if line.strip() == "---" and index > 0:
            in_body = True
        if in_body and head in line:
            return index
    return None


def paragraph_end(lines: list[str], index: int) -> int:
    """The last line of the paragraph holding ``index``: where Obsidian reads a block id."""

    while index + 1 < len(lines) and lines[index + 1].strip() and not re.match(r"^\s*([-*+] |\d+[.)] |#|>|---)", lines[index + 1]):
        index += 1
    return index


def block_id(message: str, quote: str) -> str:
    return "vt-" + hashlib.sha256(f"{message}\x1f{quote}".encode("utf-8")).hexdigest()[:8]


def heading_above(lines: list[str], index: int | None) -> str:
    """The heading over line ``index`` as a link holds it (the characters a link can't hold become a space), or ''."""

    for line in reversed(lines[:index or 0]):
        found = HEADING.match(line)
        if found:
            return " ".join(LINK_SYNTAX.sub(" ", found.group(1)).split())
    return ""


def note_link(vault: Path, relative: str, quote: str) -> dict[str, str]:
    """``{ref, url}`` for a paragraph of a note, reading the note and never writing it; ``{}`` when the note is gone."""

    try:
        lines = (vault / f"{relative}.md").read_text(encoding="utf-8").split("\n")
    except OSError:
        return {}
    head = quote.strip().splitlines()[0][:60].strip() if quote.strip() else ""
    heading = heading_above(lines, next((i for i, line in enumerate(lines) if head and head in line), None))
    target = f"{relative}#{heading}" if heading else relative
    return {"ref": f"[[{target}]]", "url": f"obsidian://open?vault={percent(vault.name, safe='')}&file={percent(target, safe='')}"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--vault", type=Path, required=True)
    parser.add_argument("--chats", default="Sources/Chats/Claude Code")
    parser.add_argument("--scripts", default="Settings/Scripts")
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--link-for", default="link-for")
    args = parser.parse_args(argv)
    ask = json.loads(sys.stdin.readline() or "{}")
    native = str(ask.get("session") or "").split(":", 1)[-1].split("/")[0]
    quote, message, dry = str(ask.get("quote") or ""), str(ask.get("message") or ""), bool(ask.get("dry_run"))
    vault = args.vault.expanduser().resolve()
    if str(ask.get("session") or "").startswith("notes:"):
        print(json.dumps(note_link(vault, str(ask["session"]).split(":", 1)[1], quote), ensure_ascii=False))
        return 0
    chats = vault / args.chats
    note = note_of(chats, native) if native else None
    text = note.read_text(encoding="utf-8") if note else ""
    if line_of(text, quote) is None and not dry:
        subprocess.run([args.python, str(vault / args.scripts / "export-transcript.py"), native, "--force"],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60, check=False)
        note = note_of(chats, native)
        text = note.read_text(encoding="utf-8") if note else ""
    index = line_of(text, quote) if note else None
    if note is None or index is None:
        print("{}")
        return 0
    lines = text.split("\n")
    end = paragraph_end(lines, index)
    present = BLOCK.search(lines[end])
    anchor = present.group(1) if present else block_id(message, quote)
    relative = note.relative_to(vault)
    if not present and not dry:
        marker = f"^{anchor}"
        done = subprocess.run([args.python, str(vault / args.scripts / "obsidian-edit.py"), "replace", "--path", relative.as_posix(),
                               "--find", lines[end], "--replace", f"{lines[end].rstrip()} {marker}", "--once-marker", marker],
                              capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60, check=False)
        if done.returncode != 0:
            print("{}")
            return 0
    ref = subprocess.run([args.link_for, str(note), "--surface", "obsidian", "--fragment", f"^{anchor}"], capture_output=True,
                         text=True, stdin=subprocess.DEVNULL, timeout=30, check=False).stdout.strip()
    target = percent(relative.with_suffix("").as_posix() + f"#^{anchor}", safe="")
    url = f"obsidian://open?vault={percent(vault.name, safe='')}&file={target}"
    print(json.dumps({"ref": ref or f"[[{relative.with_suffix('').as_posix()}#^{anchor}]]", "url": url}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
