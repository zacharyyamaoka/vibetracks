"""Read-only git snapshot for the local Blackbox Files and Skills tabs."""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

INDEX = "/data/repo-files.json"
FILE = "/data/repo-file.json"
OVERVIEW = ("AGENT.md", "AGENTS.md", "CLAUDE.md")
# WHY one row per skill: a portable copy takes precedence over tool-specific legacy copies.
SKILL_ROOTS = ("skills/", ".agents/skills/", ".cl" "aude/skills/")
COMMIT = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
PREVIEW_LIMIT = 2 * 1024 * 1024


class WorkspaceFilesError(Exception):
    """The repository could not be read."""


class WorkspaceFileNotFound(WorkspaceFilesError):
    """A request did not identify a tracked file at the snapshot."""


@dataclass(frozen=True)
class Entry:
    path: str
    kind: str
    blob: str
    size: int | None


def _git(box: Path, *args: str) -> bytes:
    try:
        result = subprocess.run(["git", "--no-replace-objects", "--literal-pathspecs", "-C", str(box), *args],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=15)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise WorkspaceFilesError("The Git snapshot could not be read.") from error
    if result.returncode:
        raise WorkspaceFilesError("The Git snapshot could not be read.")
    return result.stdout


def _entries(box: Path, ref: str, path: str | None = None) -> list[Entry]:
    if not isinstance(ref, str) or not COMMIT.fullmatch(ref):
        raise WorkspaceFileNotFound("A full Git revision is required.")
    # WHY NUL/literal: spaces, tabs, glob characters and colons are authored filenames.
    # WHY sizes only for a selected path: asking about every packed blob delays opening a large tree.
    args = ("ls-tree", "-rz" if path is None else "-rlz", "--full-tree", ref)
    if path is not None:
        args += ("--", path)
    found = []
    for line in _git(box, *args).split(b"\0"):
        if not line:
            continue
        head, raw_path = line.split(b"\t", 1)
        name = raw_path.decode("utf-8", errors="replace")
        # Invalid UTF-8 cannot round-trip through a browser URL. Keep its row visible as a filename only.
        if name.encode("utf-8") != raw_path:
            found.append(Entry(name, "unavailable", "", 0))
            continue
        mode, object_type, sha, *metadata = head.decode("ascii").split()
        size = metadata[0] if metadata else None
        kind = "symlink" if mode == "120000" else "submodule" if object_type == "commit" else "file"
        found.append(Entry(name, kind, sha, int(size) if size and size.isdigit() else None))
    return found


def overview_paths(paths: Iterable[str], nav: object = None) -> list[str]:
    # WHY explicit guide: host bootstrap files may only link to the instructions readers need.
    present = set(paths)
    landing = nav.get("landing") if isinstance(nav, dict) else None
    selected = landing.get("agent_guide") if isinstance(landing, dict) else None
    explicit = (selected,) if isinstance(selected, str) and selected.lower().endswith(".md") else ()
    return list(dict.fromkeys(path for path in (*explicit, *OVERVIEW) if path in present))


def _text(box: Path, entry: Entry) -> str | None:
    if entry.kind != "file":
        return None
    size = entry.size if entry.size is not None else int(_git(box, "cat-file", "-s", entry.blob))
    if size > PREVIEW_LIMIT:
        return None
    data = _git(box, "cat-file", "blob", entry.blob)
    if b"\0" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _skill_metadata(text: str) -> dict[str, str]:
    """Names and descriptions only. The Markdown preview keeps the complete file."""
    match = re.match(r"\A\ufeff?---[ \t]*\r?\n(.*?)^(?:---|\.\.\.)[ \t]*\r?$", text, re.MULTILINE | re.DOTALL)
    if not match:
        return {}
    fields = {}
    for entry in re.finditer(r"^(name|description):[ \t]*([^\r\n]*)(?:\r?\n((?:[ \t]+[^\r\n]*\r?\n?)*))?",
                             match[1], re.MULTILINE):
        value = entry[2].strip()
        if value in ("|", "|-", "|+", ">", ">-", ">+"):
            value = " ".join(line.strip() for line in (entry[3] or "").splitlines() if line.strip())
        elif len(value) >= 2 and value[0] in "\"'" and value[-1] == value[0]:
            value = value[1:-1]
        fields[entry[1]] = value
    return fields


def manifest(box: Path, ref: str) -> dict:
    entries = _entries(box, ref)
    files = {entry.path: entry for entry in entries if entry.kind == "file"}
    nav_entry = files.get("site/nav.json")
    try:
        nav = json.loads((_text(box, nav_entry) if nav_entry else None) or "null")
    except ValueError:
        nav = None
    overview = next(iter(overview_paths(files, nav)), None)
    skills = {}
    for prefix in SKILL_ROOTS:
        for path, entry in files.items():
            tail = path.removeprefix(prefix).split("/")
            if not path.startswith(prefix) or len(tail) != 2 or tail[-1] != "SKILL.md":
                continue
            slug = tail[0]
            identity = slug.casefold()
            if identity not in skills:
                fields = _skill_metadata(_text(box, entry) or "")
                skills[identity] = {"id": slug, "path": path, "name": fields.get("name") or slug,
                                    "description": fields.get("description") or ""}
    return {"ref": ref, "files": [{"path": entry.path, "kind": entry.kind} for entry in entries],
            "overview": overview, "skills": sorted(skills.values(), key=lambda row: row["name"].casefold())}


def preview(box: Path, ref: str, path: str) -> dict:
    if (not isinstance(path, str) or any(part in ("", ".", "..", ".git") for part in path.split("/"))
            or "\0" in path):
        raise WorkspaceFileNotFound("Select a committed repository file.")
    try:
        os.fsencode(path)
    except UnicodeError as error:
        raise WorkspaceFileNotFound("The filename could not be read.") from error
    entry = next((entry for entry in _entries(box, ref, path) if entry.path == path), None)
    if entry is None or entry.kind == "unavailable":
        raise WorkspaceFileNotFound("The file is not in this Git revision.")
    result = {"ref": ref, "path": path, "kind": entry.kind}
    if entry.kind == "file":
        if entry.size is not None and entry.size > PREVIEW_LIMIT:
            result["kind"] = "large"
        else:
            text = _text(box, entry)
            result["kind"] = "binary" if text is None else "text"
            if text is not None:
                result["text"] = text
    return result
