"""Every track has an ``AGENT - <name>.md`` hub note in Zach's vault root, linked both ways with its box.

Zach, 2026-11-29: "Update my vibetracks so when I do /vibetrack it also makes sure that its create like an associated
AGENT - ... .md file in my personal vault". ``vt new`` (and so ``vt create`` and the page's New track → Create) calls
:func:`ensure`; ``python3 -m vibetracks.core.agent_note <folder>`` does the same for a track that already exists.

- A note is found, never duplicated: an ``AGENT - *.md`` in the vault root whose ``repo:`` is the box folder, or whose
  ``track:`` / ``aliases`` name the track, is the track's note whatever it is called.
- A missing note is made from the vibetrack skill's template (``agent/claude/vibetrack/references/agent-note-template.md``)
  with a plain file write (a new note, so Obsidian has nothing open to clobber).
- An existing note is never written here. WHY: Obsidian's autosave clobbers raw writes to a note it has open; links it
  lacks are returned as ``missing`` for the caller to add through ``obsidian-edit.py`` (the skill says how).
- The vault is ``$VT_VAULT`` (empty: none, the step is skipped), else ``~/zach_brain`` when it is an Obsidian vault.
  A machine without one creates tracks as before.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

TEMPLATE = Path(__file__).resolve().parents[2] / "agent" / "claude" / "vibetrack" / "references" / "agent-note-template.md"
#: characters Obsidian (or Windows, where the vault is also checked out) refuses in a file name
UNSAFE = re.compile(r'[\\/:*?"<>|#^\[\]]')


def vault_root() -> Path | None:
    """The vault the hub notes live in, or None when this machine has none (or ``VT_VAULT=""`` turns the step off)."""

    named = os.environ.get("VT_VAULT")
    if named is not None:
        return Path(os.path.expanduser(named)) if named.strip() else None
    guess = Path.home() / "zach_brain"
    return guess if (guess / ".obsidian").is_dir() else None


def note_name(title: str) -> str:
    """``AGENT - <title>.md``, the title kept as written except for characters a file name cannot hold."""

    clean = re.sub(r"\s+", " ", UNSAFE.sub(" ", title)).strip() or "Track"
    return f"AGENT - {clean}.md"


def _front(text: str) -> dict[str, Any]:
    """The few frontmatter keys this module matches on (repo, track, aliases), read without a YAML dependency."""

    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    block = text[3:end if end != -1 else len(text)]
    out: dict[str, Any] = {"aliases": []}
    key = None
    for line in block.splitlines():
        item = re.match(r"^\s+-\s+(.*)$", line)
        if item and key == "aliases":
            out["aliases"].append(item.group(1).strip().strip("\"'"))
            continue
        pair = re.match(r"^([A-Za-z][\w -]*):\s*(.*)$", line)
        if not pair:
            continue
        key, value = pair.group(1).strip(), pair.group(2).strip()
        if key == "aliases" and value.startswith("["):
            out["aliases"] += [v.strip().strip("\"'") for v in value.strip("[]").split(",") if v.strip()]
        elif key in ("repo", "track"):
            out[key] = value.strip("\"'")
    return out


def find(vault: Path, folder: Path, track: str) -> Path | None:
    """The track's existing hub note in the vault root, by ``repo:`` first, then ``track:`` or an alias."""

    folder = Path(folder).expanduser().resolve()
    named = []
    for note in sorted(vault.glob("AGENT - *.md")):
        try:
            front = _front(note.read_text(encoding="utf-8", errors="replace")[:6000])
        except OSError:
            continue
        repo = front.get("repo") or ""
        if repo and not repo.startswith(("http://", "https://")) and Path(os.path.expanduser(repo)).resolve() == folder:
            return note
        if front.get("track") == track or track in front.get("aliases", []):
            named.append(note)
    return named[0] if named else None


def _readme_uri(folder: Path) -> str:
    """An ``obsidian://external-file`` link to the box's README, the form the existing hub notes use."""

    try:
        rel = folder.relative_to(Path.home()).as_posix()
        return f"obsidian://external-file?mount=home&path={quote(rel + '/README.md', safe='')}&view=source"
    except ValueError:
        return "file://" + quote(str(folder / "README.md"))


def ensure(title: str, folder: Path, track: str, parent: str | None = None, parent_folder: Path | None = None,
           vault: Path | None = None, now: datetime | None = None, made_by: str = "made with the track by `vt create`"
           ) -> dict[str, Any]:
    """Find or make the track's hub note. Returns ``{path, name, created, missing, said}`` or ``{skipped, said}``."""

    vault = vault if vault is not None else vault_root()
    if vault is None or not vault.is_dir():
        return {"skipped": True, "said": "no vault on this machine (VT_VAULT), so no AGENT note"}
    folder = Path(folder).expanduser().resolve()
    found = find(vault, folder, track)
    if found is None and (vault / note_name(title)).exists():
        found = vault / note_name(title)            # a note by that name already: it is the hub, never a second one
    if found is not None:
        text = found.read_text(encoding="utf-8", errors="replace")
        front = _front(text)
        # WHY only repo: it is the note's link to the box (and what find() matches first); a note found by its track id
        # or an alias still needs it
        missing = [] if front.get("repo") else [f"repo: {folder}"]
        return {"path": str(found), "name": found.stem, "created": False, "missing": missing,
                "said": f"its vault note {found.name} exists" + (f" (add {', '.join(missing)})" if missing else "")}
    template = TEMPLATE.read_text(encoding="utf-8")
    now = now or datetime.now().astimezone()
    parent_note = find(vault, parent_folder, parent) if parent and parent_folder is not None else None
    parent_label = parent_note.stem if parent_note is not None else (parent or "")
    parent_text = (f", under [[{parent_note.stem}]]" if parent_note is not None
                   else f", under the track `{parent}`" if parent else "")
    fields = {"created": now.strftime("%Y-%m-%dT%H:%M"), "date": now.strftime("%b %-d"), "title": title,
              "repo": str(folder), "track": track, "parent": parent_label, "parent_text": parent_text,
              "readme_uri": _readme_uri(folder), "made_by": made_by}
    text = template
    for key, value in fields.items():
        text = text.replace("{{" + key + "}}", value)
    if not parent:
        text = text.replace('parent: ""\n', "")
    path = vault / note_name(title)
    with open(path, "x", encoding="utf-8") as fh:   # "x": never over a note that appeared since find()
        fh.write(text)
    return {"path": str(path), "name": path.stem, "created": True, "missing": [],
            "said": f"made its vault note {path.name}"}


def link_tree(vt_home: Path | None, track: str, note: dict[str, Any]) -> None:
    """Record the note on the track's tree entry (``vault_note``), Vibe Tracks' side of the link."""

    from . import boxes  # noqa: PLC0415 - boxes imports this module

    if not note.get("path"):
        return
    path = boxes.tree_path(vt_home)
    with boxes.locked(path):
        tree = boxes.read(path)
        entry = boxes._by_id(tree).get(track)
        if entry is not None and entry.get("vault_note") != note["path"]:
            entry["vault_note"] = note["path"]
            boxes.write(path, tree)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m vibetracks.core.agent_note",
                                     description="Find or make a track's AGENT - <name>.md hub note in the vault root "
                                                 "and record it on the track's tree entry (what vt new does).")
    parser.add_argument("folder", help="the box's folder")
    parser.add_argument("--title", help="the track's name (default: the README's first heading)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    from . import boxes  # noqa: PLC0415

    folder = Path(os.path.expanduser(args.folder)).resolve()
    tree = boxes.read(boxes.tree_path())
    entry = next((e for e in tree.get("tracks", []) if boxes.full_path(e["path"]).resolve() == folder), None)
    track = entry["id"] if entry else folder.name
    title = args.title
    if not title:
        readme = folder / "README.md"
        head = next((ln for ln in readme.read_text(encoding="utf-8").splitlines() if ln.startswith("# ")), "") \
            if readme.is_file() else ""
        title = head[2:].strip() or folder.name
    parent = entry.get("parent") if entry else None
    parent_folder = boxes.find(tree, parent) if parent else None
    note = ensure(title, folder, track, parent=parent, parent_folder=parent_folder,
                  made_by="made for the existing track by `python3 -m vibetracks.core.agent_note`")
    if entry is not None:
        link_tree(None, track, note)
    print(json.dumps(note, ensure_ascii=False) if args.json else note["said"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
