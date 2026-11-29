"""Boxes are the tracks (PEP 0024): Vibe Tracks' own tree file over the black-box agent repos on this machine.

    <vt home>/tree.json    vt-tree/1: which box sits under which, in what order, which are pinned, the named sections and
                           which box is in one, which are archived, and a box's search aliases. This machine only.

    vt add <folder | git url> [--parent <track>] [--dir <folder>] [--json]
    vt new "<title>" [--parent <track>] [--dir <folder>] [--from <track>] [--publish [--public]] [--json]   (PEP 0026)
    vt tree list [--json] | move | pin | unpin | aliases | archive | unarchive | section-add | section-remove | section
            | remove                                                            (``vt tree <verb> --help`` says what each takes)
    vt tree discover [--add] [--json]       (PEP 0032: the boxes on this machine the tree does not list; --add lists them)
    vt pause <track> [--why "<text>"] | vt resume <track> [--why "<text>"]     (PEP 0027: the track's ``status`` list)

A box is a folder in the blackbox_agent format (README.md, OBJECTIVES.md, AGENTS.md, ledger.jsonl, status.json, then
specs/, feedback/, site/ …). It knows nothing of Vibe Tracks: Vibe Tracks reads a box (its README's title, status.json's
state, its built site/) and never writes one. Every verb here writes the tree file, and only it.

WHY a flat list with parent ids rather than a nested document: a hand edit that moves a box under another is one value
(``"parent"``), and a diff of a drag is one line; siblings keep the order their entries have in the list.
WHY one ``apply`` behind ``vt tree``, ``vt add`` and ``POST act/tree``: Principle #1 (PEP 0020) is the same code for a
person on the page and an agent in a shell, and ``core/parity.py``'s TREE_WRITES holds the three halves together.
"""

from __future__ import annotations

import argparse
import copy
import fnmatch
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .. import oslock
from . import agent_note

SCHEMA = "vt-tree/1"
FILE = "tree.json"
#: The files every box on this machine has (blackbox_agent's README format table). WHY not specs/ and feedback/: a box
#: may have no requirement or feedback note yet, and git keeps no empty folder.
REQUIRED = ("README.md", "OBJECTIVES.md", "AGENTS.md", "ledger.jsonl", "status.json")
#: A track's id is its box folder's basename (the name the CLI takes, ``--parent kestrel_grasp_agent``).
ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,127}$")
ENTRY_KEYS = ("id", "path", "parent", "label", "aliases", "section", "archived", "status", "onboarding")
ONBOARDING_REPORT_VERSION = 7
#: Every op ``apply`` takes; each is a ``vt tree`` verb (``add`` is ``vt add``, ``new`` is ``vt new``, PEP 0026;
#: ``pause`` / ``resume`` are ``vt pause`` / ``vt resume``, PEP 0027) and an ``act/tree`` op (PEP 0024 §4). In the tree,
#: ``new`` is an ``add`` of the box it has just made.
OPS = ("add", "new", "move", "pin", "unpin", "rename", "archive", "unarchive", "section-add", "section-remove",
       "section", "remove", "pause", "resume", "discover")
#: The ops that are a verb of ``vt`` itself rather than of ``vt tree`` (PEP 0027: ``vt pause``, the name his ask used).
TOP_VERBS = ("add", "new", "pause", "resume")
#: The CLI verbs that write the tree (``core/parity.py`` TREE_WRITES names one per op).
CLI_VERBS = TOP_VERBS + tuple(f"tree {op}" for op in OPS if op not in TOP_VERBS) + ("tree aliases",)
#: act/tree's body keys (``title``, ``from``, ``publish`` and ``public`` are ``new``'s: PEP 0026; ``why`` is a pause's,
#: PEP 0027). WHY no ``by``: a pause's record is signed by vt (vt serve stamps the page's), never the caller.
ACT_KEYS = ("op", "id", "parent", "before", "after", "index", "label", "aliases", "name", "source", "path", "dir", "title", "from",
            "publish", "public", "why", "section", "pinned")
#: A track's ``status`` record (vibetracks_agent PEP 0002): ``paused`` or ``active``; the latest wins, none is active.
STATUS_WORDS = ("paused", "active")
WHY_MAX = 4000
URL = re.compile(r"^(https?://|ssh://|git://|file://|git@[^:/\s]+:)")
LABEL_MAX = 200
#: PEP 0032: where discovery looks when ``<vt home>/config.toml``'s ``[boxes] roots`` says nothing: every folder directly
#: in HOME, where Zach's boxes live (``~/<name>_agent``). A root is a glob of folders; ``roots = []`` turns discovery off.
DISCOVER_ROOTS = ("~/*",)
#: How often a vt serve that ticks looks (PEP 0032; views/boxwatch.py TreeView). WHY 30 s: a box made with ``blackbox new``
#: is in the sidebar within half a minute, and a look is one stat per folder (~2 ms for HOME's ~300), off the request path.
DISCOVER_EVERY_S = 30.0
#: vt serve's memory of its first look on this machine (PEP 0032 §4): ``<vt home>/discovery.json``, vt-discovery/1.
DISCOVERY_FILE = "discovery.json"
DISCOVERY_SCHEMA = "vt-discovery/1"
#: A folder discovery never lists, by any part of its path: package and build trees, caches, git's own folder, and a
#: track workflow's worktrees (``*-worktrees`` below; ``.claude/worktrees`` in ``_skipped``).
SKIP_PARTS = frozenset(("node_modules", "__pycache__", "site-packages", "dist-packages", ".git", ".cache", ".venv", "venv"))
#: The required files in the order discovery stats them: the rarest first, so a folder that is no box costs one stat
#: (OBJECTIVES.md is in no ordinary repo; README.md is in most).
_PROBE = ("OBJECTIVES.md", "ledger.jsonl", "status.json", "AGENTS.md", "README.md")


class TreeError(ValueError):
    """A verb the tree cannot take, with the reason; ``status`` is what act/tree answers."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


# ------------------------------------------------------------------------------------------------ the file


def tree_path(vt_home: Path | None = None) -> Path:
    if vt_home is None:
        from . import config  # noqa: PLC0415

        vt_home = config.local_dir()
    return Path(vt_home) / FILE


def empty() -> dict[str, Any]:
    return {"schema": SCHEMA, "pinned": [], "sections": [], "tracks": []}


def read(path: Path) -> dict[str, Any]:
    """The tree as the file holds it (an absent file is an empty tree). A file that is not a vt-tree/1 object raises
    TreeError naming it; entries are kept as written (``view`` says what a hand edit got wrong)."""

    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return empty()
    except OSError as error:
        raise TreeError(f"{path} could not be read: {error}", 500) from error
    try:
        data = json.loads(text)
    except ValueError as error:
        raise TreeError(f"{path} is not JSON ({error}); the last good tree stays on screen until it is", 500) from error
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise TreeError(f"{path} is not a {SCHEMA} file (its \"schema\" must be {SCHEMA!r})", 500)
    out = empty()
    # PEP 0032: ``removed`` (the folders a person took out, which discovery never adds back) is kept when present and
    # never written when empty, so a tree with none reads and writes exactly as before
    out.update({k: v for k, v in data.items() if k in out or k == "removed"})
    for key in ("pinned", "sections", "tracks"):
        if not isinstance(out[key], list):
            raise TreeError(f"{path}: {key!r} must be a list", 500)
    out["tracks"] = [t for t in out["tracks"] if isinstance(t, dict)]
    return out


def write(path: Path, tree: dict[str, Any]) -> None:
    """The whole file, through a temporary file and a rename: a reader (vt serve, a person's editor) never sees half."""

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(tree, indent=2, ensure_ascii=False) + "\n"
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


@contextmanager
def locked(path: Path) -> Iterator[None]:
    """One writer at a time (a drag on the page and a ``vt tree`` in a shell): an OS lock on ``tree.json.lock``."""

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_name(path.name + ".lock"), "a+b") as handle:
        try:
            oslock.lock(handle)
        except OSError:
            pass                        # best effort: the write itself is still whole (a rename)
        yield


def update(path: Path, op: str, args: dict[str, Any]) -> dict[str, Any]:
    """Read, apply one op, write (only when it changed something), under the lock. Returns what ``apply`` said."""

    with locked(path):
        before = read(path)
        after, said = apply(before, op, args)
        if after != before:
            write(path, after)
        return said


def short_path(folder: Path) -> str:
    """``~/<rel>`` for a folder under HOME (readable, and what a person would type), else the absolute path."""

    folder = Path(folder)
    try:
        return "~/" + folder.relative_to(Path.home()).as_posix()
    except ValueError:
        return str(folder)


def full_path(written: str) -> Path:
    return Path(os.path.expanduser(str(written)))


def typed(raw: str) -> Path:
    """A folder as a person typed it (``vt add``, ``vt new --dir``, the page's Add box and New track's Folder): ``~``
    expanded, a relative one taken from where vt was started (``config.launch_cwd``). WHY not the working directory: vt
    serve leaves the folder it was started in (views/serve.py ``main``), so a folder typed into its page would otherwise
    be read from vt serve's package folder."""

    from .config import launch_cwd  # noqa: PLC0415

    return Path(os.path.normpath(os.path.join(launch_cwd(), os.path.expanduser(str(raw)))))


# ------------------------------------------------------------------------------------------------ a box


def missing(folder: Path) -> list[str]:
    """What the folder lacks to be a box, in REQUIRED's order; [] for a box."""

    folder = Path(folder)
    if not folder.is_dir():
        return ["the folder itself"]
    return [name for name in REQUIRED if not (folder / name).is_file()]


def _title(folder: Path) -> str | None:
    try:
        lines = (folder / "README.md").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    if lines and lines[0].strip() == "---":
        end = next((i for i, line in enumerate(lines[1:], 1) if line.strip() == "---"), None)
        lines = lines[end + 1:] if end is not None else lines
    for line in lines:
        if line.startswith("# "):
            return line[2:].strip() or None
    return None


def _json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _iso(seconds: Any) -> str | None:
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        return None
    try:
        return datetime.fromtimestamp(float(seconds), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (OverflowError, OSError, ValueError):
        return None


def _agents_working(folder: Path) -> int:
    """The format's agents/<name>.md with ``status: working`` in their front matter."""

    count = 0
    try:
        notes = sorted((folder / "agents").glob("*.md"))
    except OSError:
        return 0
    for note in notes:
        try:
            head = note.read_text(encoding="utf-8", errors="replace").split("\n---", 1)[0]
        except OSError:
            continue
        if re.search(r"^status:\s*working\s*$", head, re.M):
            count += 1
    return count


def _signature(folder: Path, sites: Path | None = None) -> tuple:
    from . import box_sites, rollups  # noqa: PLC0415 - rollups imports this module for its write

    out = []
    for rel in ("README.md", "status.json", "site/index.html", "site/dashboard/index.html", "site/data/state.json", "agents",
                "ideas.md", "feedback"):
        try:
            info = (folder / rel).stat()
            out.append((rel, info.st_size, info.st_mtime_ns))
        except OSError:
            out.append((rel, None, None))
    # PEP 0025: an agent note's status or a feedback note edited in place moves neither its folder's size nor its time
    # PEP 0028: how the box builds its site, its HEAD and its build in the cache
    return tuple(out) + (rollups.dir_signature(folder / "agents"), rollups.dir_signature(folder / "feedback"),
                         box_sites.signature(folder, sites or box_sites.root()))


def _objective(status: dict[str, Any]) -> dict[str, Any] | None:
    """status.json's ``kpi`` (ai-team-status/1): the box's objective and its value, as the box wrote them."""

    kpi = status.get("kpi")
    if not isinstance(kpi, dict) or not isinstance(kpi.get("name"), str):
        return None
    return {k: kpi.get(k) for k in ("name", "value", "unit", "direction", "target")}


_FACTS: dict[str, tuple[tuple, dict[str, Any]]] = {}


def invalidate_facts(folder: str) -> None:
    """An exact publication can change what a box serves while its ordinary fingerprint stays the same."""
    _FACTS.pop(folder, None)


def facts(folder: Path, sites: Path | None = None, trust: bool = False) -> dict[str, Any]:
    """What a box says about itself, read from its own files (never from a Vibe Tracks file): its README's first
    heading, status.json's state and time, its site (PEP 0028: as it builds it; ``sites`` is the build cache,
    ``<vt home>/cache/box-sites``). Kept per folder until one of them changes. ``trust``: the caller knows none of them
    changed since they were last read (vt serve's box watch, PEP 0028 §10), so the kept facts are the answer without a
    look at the files."""

    from . import box_sites, box_states, rollups  # noqa: PLC0415

    folder = Path(folder)
    key = str(folder)
    hit = _FACTS.get(key)
    if trust and hit:
        return dict(hit[1])
    sites = Path(sites) if sites is not None else box_sites.root()
    sig = _signature(folder, sites)
    if hit and hit[0] == sig:
        return dict(hit[1])
    lack = missing(folder)
    status = _json(folder / "status.json")
    status = status if isinstance(status, dict) else {}
    raw = status.get("status") if isinstance(status.get("status"), str) else None
    word = box_states.word(raw)
    blocked = status.get("blocked_on") if isinstance(status.get("blocked_on"), str) else None
    why = f"status.json says {raw}" + (f": blocked on {blocked}" if blocked else "") if raw else "no state in status.json"
    # PEP 0028: a package box's version identifies the build being served (a failed first build has its own, so
    # the open frame moves from "building" to the README that says why); a files box's, its index's time
    build = box_sites.state(folder, sites)
    site_version: Any = None
    overview = None
    if build["kind"] == "package":
        site_version = build.get("cache_key") or (f"failed {build.get('head')}" if build.get("phase") == "failed" else None)
        if not site_version and build.get("phase") == "building":
            overview = box_sites.opening_overview(folder, sites)
            if overview is not None:
                site_version = overview.token
    elif build["kind"] == "files":
        try:
            site_version = (folder / "site" / "index.html").stat().st_mtime_ns
        except OSError:
            site_version = None
    out = {
        "title": _title(folder) or folder.name,
        "state": {"word": word, "why": why},
        "updated": _iso(status.get("updated_t")),
        "site": bool(build.get("built")) if build["kind"] == "package" else site_version is not None,
        "site_version": site_version,
        "site_build": build,
        # PEP 0028 §8: the page its track opens on, the dashboard when its site has one
        "site_default": box_sites.DASHBOARD if overview else box_sites.default_page(folder, sites),
        **({"site_overview": overview.token} if overview else {}),
        "agents_working": _agents_working(folder),
        # PEP 0025: the length of the very list Review draws for this box, so the two never disagree
        "waits": len(rollups.needs_of(folder)),
        "raw_state": raw,
        "objective": _objective(status),
        "feedback_open": rollups.feedback_open(folder),
        "problem": None if not lack else (f"{folder} is gone" if lack == ["the folder itself"]
                                          else f"not a box any more: it has no {', '.join(lack)}"),
    }
    _FACTS[key] = (sig, dict(out))
    return out


_CREATED: dict[str, str] = {}
_CREATED_MISS: dict[str, float] = {}
_REPO: dict[str, tuple[Any, str | None]] = {}
_OPENERS: list[str] | None = None
#: Open in ›'s editors (PEP 0027 §2): the URL scheme each answers to, and the command that says it is installed here.
EDITORS = (("vscode", "code"), ("cursor", "cursor"))
GITHUB = re.compile(r"^(?:https?://|ssh://git@|git@)github\.com[:/]([^/\s]+)/([^/\s]+?)(?:\.git)?/?$")


def created(folder: Path, trust: bool = False) -> str | None:
    """When the box began, in its own words: the first row of its ledger.jsonl (``t``), else its first commit. Kept
    once known (neither changes); None when the box says neither, never a guess. ``trust`` (vt serve's box watch: its
    ledger.jsonl and git files are as when last asked): a box that said neither is not asked again."""

    key = str(folder)
    if key in _CREATED:
        return _CREATED[key]
    if trust and key in _CREATED_MISS:
        return None                     # WHY: no git process on a read that nothing moved (the watch says when to ask)
    if time.monotonic() - _CREATED_MISS.get(key, -60.0) < 60:
        return None                     # WHY: a box with neither is asked again in a minute, not on every 1 s read
    when = None
    try:
        with open(Path(folder) / "ledger.jsonl", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if line.strip():
                    row = json.loads(line)
                    when = row.get("t") if isinstance(row, dict) and isinstance(row.get("t"), str) else None
                    break
    except (OSError, ValueError):
        when = None
    if when is None and (Path(folder) / ".git").exists():
        out = subprocess.run(["git", "-C", str(folder), "log", "--max-parents=0", "--format=%cI", "HEAD"],
                             capture_output=True, text=True)
        stamps = sorted(line.strip() for line in out.stdout.splitlines() if line.strip()) if out.returncode == 0 else []
        if stamps:
            try:
                when = datetime.fromisoformat(stamps[0]).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            except ValueError:
                when = None
    if when is not None:
        _CREATED[key] = when
    else:
        _CREATED_MISS[key] = time.monotonic()
    return when


def repo_url(folder: Path, trust: bool = False) -> str | None:
    """The box's GitHub repo, from its own ``origin`` remote (``.git/config``, read, never run): ``https://github.com/
    <owner>/<repo>``, or None when it has none or another host (Open in › GitHub shows only for one). ``trust``: its
    .git/config is as when last read (vt serve's box watch), so the kept answer is the answer."""

    hit = _REPO.get(str(folder))
    if trust and hit:
        return hit[1]
    config = Path(folder) / ".git" / "config"
    try:
        info = config.stat()
        sig: Any = (info.st_size, info.st_mtime_ns)
    except OSError:
        _REPO[str(folder)] = (None, None)
        return None
    hit = _REPO.get(str(folder))
    if hit and hit[0] == sig:
        return hit[1]
    url, inside = None, False
    try:
        lines = config.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lines = []
    for line in lines:
        text = line.strip()
        if text.startswith("["):
            inside = re.fullmatch(r'\[remote\s+"origin"\]', text) is not None
        elif inside and re.match(r"url\s*=", text):
            found = GITHUB.match(text.split("=", 1)[1].strip())
            url = f"https://github.com/{found.group(1)}/{found.group(2)}" if found else None
    _REPO[str(folder)] = (sig, url)
    return url


def openers(which: Any = None) -> list[str]:
    """The editors Open in › offers (``vscode``, ``cursor``): those whose command this machine has. Asked once per
    process unless ``which`` is given (the tests')."""

    global _OPENERS
    if which is None and _OPENERS is not None:
        return list(_OPENERS)
    found = [scheme for scheme, command in EDITORS if (which or shutil.which)(command)]
    if which is None:
        _OPENERS = found
    return list(found)


# ------------------------------------------------------------------------------------------------ the verbs


def _by_id(tree: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for entry in tree["tracks"]:
        if isinstance(entry.get("id"), str) and entry["id"] not in out:
            out[entry["id"]] = entry
    return out


def children(tree: dict[str, Any], parent: str | None) -> list[str]:
    """The ids directly under ``parent`` (None: the top level), in the order their entries have."""

    return [t["id"] for t in tree["tracks"] if isinstance(t.get("id"), str) and t.get("parent") == parent]


def _subtree(tree: dict[str, Any], root: str) -> set[str]:
    out, todo = {root}, [root]
    while todo:
        at = todo.pop()
        for kid in children(tree, at):
            if kid not in out:
                out.add(kid)
                todo.append(kid)
    return out


def _need(tree: dict[str, Any], track: Any) -> dict[str, Any]:
    if not isinstance(track, str) or not track:
        raise TreeError("name a track: its id, the box folder's name (`vt tree list` shows them)")
    entry = _by_id(tree).get(track)
    if entry is None:
        raise TreeError(f"no track {track!r} in the tree (`vt tree list` shows them)", 404)
    return entry


def _one_line(value: Any, what: str, limit: int) -> str:
    if not isinstance(value, str):
        raise TreeError(f"{what} must be text")
    if "\n" in value or "\r" in value or len(value) > limit:
        raise TreeError(f"{what} is one line of at most {limit} characters")
    return value


def _aliases(values: list[Any]) -> list[str]:
    aliases = {}
    for value in values:
        if isinstance(value, str) and (name := value.strip()) and "\n" not in name and "\r" not in name:
            aliases.setdefault(name.casefold(), name)
    return list(aliases.values())


def _block_end(tree: dict[str, Any], track: str) -> int:
    """The list index just past ``track``'s entry and every entry of its subtree that follows it."""

    tracks = tree["tracks"]
    inside = _subtree(tree, track)
    at = next(i for i, t in enumerate(tracks) if t.get("id") == track)
    end = at + 1
    for i in range(at + 1, len(tracks)):
        if tracks[i].get("id") in inside:
            end = i + 1
    return end


def _place(tree: dict[str, Any], block: list[dict[str, Any]], parent: str | None, before: str | None = None,
           after: str | None = None, index: Any = None) -> None:
    """Put ``block`` (an entry and its subtree's entries, already out of the list) among ``parent``'s children: before
    or after a sibling, at an index, or last. WHY a block: the file then reads like the tree, each box followed by what
    sits under it, so a hand reader sees the outline (siblings' order is what counts either way)."""

    tracks = tree["tracks"]
    ids = children(tree, parent)
    first = lambda track: next(i for i, t in enumerate(tracks) if t.get("id") == track)  # noqa: E731
    if before is not None or after is not None:
        anchor = before if before is not None else after
        if anchor not in ids:
            raise TreeError(f"{anchor!r} is not a track under {parent or 'the top level'}")
        at = first(anchor) if before is not None else _block_end(tree, anchor)
    elif index is not None:
        if isinstance(index, bool) or not isinstance(index, int) or index < 0:
            raise TreeError("index is a whole number from 0")
        at = first(ids[index]) if index < len(ids) else (_block_end(tree, ids[-1]) if ids else None)
    else:
        at = _block_end(tree, ids[-1]) if ids else None
    if at is None:
        # no sibling yet: right after the parent's own entry (the top level: at the end)
        at = first(parent) + 1 if parent is not None else len(tracks)
    tracks[at:at] = block


def _set(entry: dict[str, Any], key: str, value: Any) -> None:
    if value in (None, "", False):
        entry.pop(key, None)
    else:
        entry[key] = value
    # keys in the contract's order, so a hand reader sees id and path first
    ordered = {k: entry[k] for k in ENTRY_KEYS if k in entry}
    ordered.update({k: v for k, v in entry.items() if k not in ordered})
    entry.clear()
    entry.update(ordered)


def _sidebar_position(ids: list[str], args: dict[str, Any]) -> int:
    """A drop next to a named-section or pinned row, checked against the current tree."""
    before, after, index = (args.get(key) for key in ("before", "after", "index"))
    if before is not None or after is not None:
        anchor = before if before is not None else after
        if anchor not in ids:
            raise TreeError(f"{anchor!r} is no longer in the destination list")
        return ids.index(anchor) + (before is None)
    if index is not None and (isinstance(index, bool) or not isinstance(index, int) or index < 0):
        raise TreeError("index is a whole number from 0")
    return len(ids) if index is None else min(index, len(ids))


def _move_in_section(tree: dict[str, Any], entry: dict[str, Any], name: str, args: dict[str, Any]) -> None:
    # WHY keep parent: a named section is a sidebar placement. Removing the placement returns a track to its parent.
    rows = [row for row in tree["tracks"] if row is not entry and row.get("section") == name
            and isinstance(row.get("id"), str) and row["id"] not in tree["pinned"]]
    at = _sidebar_position([row["id"] for row in rows], args)
    _set(entry, "section", name)
    if rows:
        tree["tracks"].remove(entry)
        anchor = rows[min(at, len(rows) - 1)]
        tree["tracks"].insert(tree["tracks"].index(anchor) + (at == len(rows)), entry)


def latest_status(entry: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """(the track's latest status record, or None for active), and what is wrong with a hand edit of the list, if
    anything (then it reads as active: a list that does not say paused never holds a track still)."""

    raw = entry.get("status")
    if raw is None or raw == []:
        return None, None
    if not isinstance(raw, list):
        return None, f"{entry.get('id')}'s status is not a list of records: it is drawn as active"
    last = raw[-1]
    if not isinstance(last, dict) or last.get("status") not in STATUS_WORDS:
        return None, f"{entry.get('id')}'s latest status record is not {{at, status: paused | active, by}}: it is drawn as active"
    return (last if last["status"] == "paused" else None), None


def _status(tree: dict[str, Any], entry: dict[str, Any], word: str, args: dict[str, Any]) -> tuple[dict, dict]:
    """Pause / Resume (PEP 0027 §3): one record appended to the entry's ``status`` list. ``by`` is vt's stamp, passed in
    by the CLI or vt serve, never read from a caller's body; ``why`` is kept byte for byte. A pause of a paused track
    (a resume of an active one) changes nothing: the record is a change of state, and a second pause by an agent would
    otherwise bury a person's (the Agent Activity Agent reads the latest)."""

    track, by, why = entry["id"], args.get("by"), args.get("why")
    if not isinstance(by, dict) or not isinstance(by.get("person"), str) or not by.get("person") \
            or by.get("via") not in ("page", "cli"):
        raise TreeError("a pause or resume is signed by vt (its person, and via page or cli); this call had no stamp")
    if why is not None and (not isinstance(why, str) or len(why) > WHY_MAX):
        raise TreeError(f"why is text of at most {WHY_MAX} characters")
    if "status" in entry and not isinstance(entry["status"], list):
        raise TreeError(f"{track}'s status in the tree file is not a list (a hand edit?): nothing is written over it", 409)
    paused, _problem = latest_status(entry)
    if (word == "paused") == (paused is not None):
        state = "paused" if paused is not None else "not paused"
        return tree, {"id": track, "already": True, "said": f"{track} is {state} already: nothing written"}
    record: dict[str, Any] = {"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "status": word,
                              "by": dict(by)}
    if why is not None:
        record["why"] = why
    _set(entry, "status", [*(entry.get("status") or []), record])
    return tree, {"id": track, "status": word, "said": f"{'paused' if word == 'paused' else 'resumed'} {track}"}


def apply(tree: dict[str, Any], op: str, args: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """One tree verb on a copy of ``tree``: (the new tree, what to say). Raises TreeError for a verb it cannot take.
    Never reads or writes a box beyond ``missing`` (a box is checked before it is listed)."""

    tree = copy.deepcopy(tree)
    args = dict(args or {})
    if op not in OPS:
        raise TreeError(f"op must be one of {', '.join(OPS)}, not {op!r}")
    if op in ("add", "new"):
        raw = args.get("path")
        if not isinstance(raw, str) or not raw:
            raise TreeError("name the box's folder")
        folder = typed(raw)
        lack = missing(folder)
        if lack:
            if lack == ["the folder itself"]:
                raise TreeError(f"{folder} is not a folder", 404)
            raise TreeError(f"{folder} is not a black-box agent repo: it has no {', '.join(lack)} (a box holds "
                            f"{', '.join(REQUIRED)}); nothing was listed")
        parent = args.get("parent") or None
        if parent is not None:
            _need(tree, parent)
        # PEP 0032: listing a box by hand takes it off the removed list, so discovery sees it as listed again
        _unremove(tree, folder)
        return _add(tree, folder, parent)
    if op == "discover":
        return _discovered(tree, args.get("paths"))
    if op in ("section-add", "section-remove"):
        name = _one_line(args.get("name"), "a section's name", 80).strip()
        if not name:
            raise TreeError("a section needs a name")
        if op == "section-add":
            if name in tree["sections"]:
                raise TreeError(f"there is a section {name!r} already", 409)
            tree["sections"].append(name)
            return tree, {"name": name, "said": f"made the section {name}"}
        if name not in tree["sections"]:
            raise TreeError(f"no section {name!r}", 404)
        tree["sections"].remove(name)
        for entry in tree["tracks"]:
            if entry.get("section") == name:
                _set(entry, "section", None)
        return tree, {"name": name, "said": f"removed the section {name}; its tracks are back in the tree"}
    entry = _need(tree, args.get("id"))
    track = entry["id"]
    if op == "move":
        if "pinned" in args:
            if not isinstance(args["pinned"], bool):
                raise TreeError("pinned is true or false")
            pins = [p for p in tree["pinned"] if p != track]
            if args["pinned"]:
                pins.insert(_sidebar_position(pins, args), track)
                tree["pinned"] = pins
                return tree, {"id": track, "said": f"placed {track} in Pinned"}
            tree["pinned"] = pins
        if "section" in args:
            raw_name = args["section"]
            name = "" if raw_name is None else _one_line(raw_name, "a section's name", 80).strip()
            if name:
                if name not in tree["sections"]:
                    raise TreeError(f"no section {name!r}", 404)
                _move_in_section(tree, entry, name, args)
                return tree, {"id": track, "said": f"placed {track} in {name}"}
            _set(entry, "section", None)
        parent = args.get("parent") or None
        if parent is not None:
            _need(tree, parent)
            if parent in _subtree(tree, track):
                raise TreeError(f"{track} cannot go under {parent}: that is its own subtree")
        inside = _subtree(tree, track)
        block = [t for t in tree["tracks"] if t.get("id") in inside and isinstance(t.get("id"), str)]
        block = [entry] + [t for t in block if t is not entry]
        tree["tracks"] = [t for t in tree["tracks"] if not any(t is b for b in block)]
        _set(entry, "parent", parent)
        if args.get("before") == track or args.get("after") == track:
            raise TreeError(f"{track} cannot go before or after itself")
        _place(tree, block, parent, before=args.get("before"), after=args.get("after"), index=args.get("index"))
        return tree, {"id": track, "said": f"moved {track} under {parent or 'the top level'}"}
    if op == "pin":
        if track not in tree["pinned"]:
            tree["pinned"].append(track)
        return tree, {"id": track, "said": f"pinned {track}"}
    if op == "unpin":
        tree["pinned"] = [p for p in tree["pinned"] if p != track]
        return tree, {"id": track, "said": f"unpinned {track}"}
    if op == "rename":
        if "aliases" in args:
            values = args["aliases"]
            if not isinstance(values, list) or "label" in args:
                raise TreeError("send a list of aliases")
            aliases = _aliases([_one_line(value, "an alias", LABEL_MAX) for value in values])
            _set(entry, "aliases", aliases or None)
            _set(entry, "label", None)
            return tree, {"id": track, "said": f"Saved aliases for {track}"}
        label = args.get("label")
        label = "" if label is None else _one_line(label, "a label", LABEL_MAX)
        _set(entry, "label", label if label.strip() else None)
        return tree, {"id": track, "said": f"Saved {label!r} as a search alias for {track}" if label.strip()
                      else f"Cleared the legacy alias for {track}"}
    if op in ("archive", "unarchive"):
        _set(entry, "archived", op == "archive")
        return tree, {"id": track, "said": f"{op}d {track}"}
    if op in ("pause", "resume"):
        return _status(tree, entry, "paused" if op == "pause" else "active", args)
    if op == "section":
        name = args.get("name")
        name = "" if name is None else _one_line(name, "a section's name", 80).strip()
        if name and name not in tree["sections"]:
            raise TreeError(f"no section {name!r} (`vt tree section-add {name}` makes it)", 404)
        _set(entry, "section", name or None)
        return tree, {"id": track, "said": f"{track} is in {name}" if name else f"{track} is back in the tree"}
    # remove: the track leaves Vibe Tracks; its children take its place under its parent; its folder stays
    removed = tree.get("removed")
    if removed is not None and not isinstance(removed, list):
        raise TreeError("the tree file's \"removed\" is not a list of folders (a hand edit?): nothing is written over it", 409)
    tracks = tree["tracks"]
    at = tracks.index(entry)
    kids = [t for t in tracks if t.get("parent") == track]
    for kid in kids:
        tracks.remove(kid)
        _set(kid, "parent", entry.get("parent"))
    tracks.remove(entry)
    at = min(at, len(tracks))
    tracks[at:at] = kids
    tree["pinned"] = [p for p in tree["pinned"] if p != track]
    # PEP 0032: the folder goes on the removed list, so discovery never lists it again; `vt add` takes it off
    path = entry.get("path")
    if isinstance(path, str) and path and _key(path) not in {_key(p) for p in removed or [] if isinstance(p, str)}:
        tree["removed"] = [*(removed or []), path]
    return tree, {"id": track, "said": f"removed {track} from Vibe Tracks; its folder {entry.get('path')} is untouched "
                                       f"(discovery leaves it out; `vt add {entry.get('path')}` lists it again)"}


def _key(path: str | Path) -> str:
    """A folder as discovery and the removed list compare it: absolute, ``~`` expanded, links not followed (no syscall).
    WHY a relative path is taken from HOME, never the working directory: vt serve leaves the folder it was started in
    (views/serve.py ``main``), so the working directory says nothing about where a box is."""

    path = os.path.expanduser(str(path))
    return os.path.normpath(path if os.path.isabs(path) else os.path.join(str(Path.home()), path))


def _unremove(tree: dict[str, Any], folder: Path) -> None:
    """Take ``folder`` off the removed list (PEP 0032), by its own spelling or the folder it resolves to; an emptied
    list leaves the file. A ``removed`` that is not a list (a hand edit) is left as it is."""

    removed = tree.get("removed")
    if not isinstance(removed, list):
        return
    keys = {_key(folder)}
    try:
        keys.add(str(Path(folder).resolve()))
    except (OSError, RuntimeError):
        pass
    kept = []
    for written in removed:
        if isinstance(written, str):
            try:
                real = str(full_path(written).resolve())
            except (OSError, RuntimeError):
                real = None
            if _key(written) in keys or real in keys:
                continue
        kept.append(written)
    if kept:
        tree["removed"] = kept
    else:
        tree.pop("removed", None)


def _add(tree: dict[str, Any], folder: Path, parent: str | None) -> tuple[dict[str, Any], dict[str, Any]]:
    """List ``folder`` (a box, checked by the caller) under ``parent``: last among its siblings, its id its folder's name
    (``-2`` when that is taken). A box listed already changes nothing and says where it is."""

    for entry in tree["tracks"]:
        try:
            same = full_path(entry.get("path", "")).resolve() == folder.resolve()
        except (OSError, RuntimeError):
            same = False
        if same:
            where = entry.get("parent")
            note = "" if where == parent else f" (under {where or 'the top level'}; `vt tree move` moves it)"
            return tree, {"id": entry["id"], "already": True, "said": f"{entry['id']} is listed already{note}"}
    base = folder.name if ID.match(folder.name) else re.sub(r"[^A-Za-z0-9._+-]+", "-", folder.name).strip("-") or "box"
    taken, track, n = set(_by_id(tree)), base, 1
    while track in taken:
        n += 1
        track = f"{base}-{n}"
    entry = {"id": track, "path": short_path(folder)}
    if parent:
        entry["parent"] = parent
    _place(tree, [entry], parent)
    return tree, {"id": track, "already": False, "said": f"added {track}" + (f" under {parent}" if parent else "")}


def _discovered(tree: dict[str, Any], paths: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """``discover``'s write (PEP 0032): each folder discovery found, listed at the top level, unless it is no box (any
    more), is listed already, or is on the removed list (a person took it out). ``paths`` comes from ``discover``, never
    from a caller's body: act/tree's ``discover`` looks for itself."""

    if not isinstance(paths, list) or not all(isinstance(p, str) and p for p in paths):
        raise TreeError("discover takes the folders discovery found (vt tree discover --add looks for them)")
    removed = {_key(p) for p in tree.get("removed") or [] if isinstance(p, str)} \
        if isinstance(tree.get("removed"), list) else set()
    added = []
    for raw in paths:
        folder = Path(_key(raw))
        if missing(folder) or _key(folder) in removed:
            continue
        tree, said = _add(tree, folder, None)
        if not said["already"]:
            added.append(said["id"])
    said = f"added {', '.join(added)} at the top level" if added else "nothing new: every box found is listed"
    return tree, {"added": added, "said": said}


# ------------------------------------------------------------------------------------------------ what the page reads


def view(tree: dict[str, Any], sites: Path | None = None, trusted: set[str] | None = None,
         found: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """``GET /tree.json``: the tree with what each box says about itself, a hand edit's mistakes drawn as absent and
    named in ``problems``, and a ``version`` that changes with any of it. ``sites``: the box-site cache (PEP 0028).
    ``trusted``: the box folders whose files the caller knows are as when last read (vt serve's box watch, PEP 0028
    §10); their facts are taken as kept, without a look. ``found``: what vt serve's discovery last found (PEP 0032),
    drawn as ``found`` less what the tree lists or removed since."""

    trusted = trusted or set()

    problems: list[str] = []
    seen: set[str] = set()
    entries = []
    for raw in tree["tracks"]:
        track = raw.get("id")
        if not isinstance(track, str) or not ID.match(track):
            problems.append(f"an entry with no usable id: {json.dumps(raw)[:120]}")
            continue
        if track in seen:
            problems.append(f"{track} is listed twice: the second entry is left out")
            continue
        if not isinstance(raw.get("path"), str) or not raw.get("path"):
            problems.append(f"{track} names no folder")
            continue
        seen.add(track)
        entries.append(raw)
    parent_of = {}
    for raw in entries:
        parent = raw.get("parent")
        if parent is not None and (not isinstance(parent, str) or parent not in seen or parent == raw["id"]):
            problems.append(f"{raw['id']}'s parent {parent!r} is not a track here: it is drawn at the top level")
            parent = None
        parent_of[raw["id"]] = parent
    for track in list(parent_of):            # break a cycle at the entry that closes it
        walk, at = [], track
        while at is not None and at not in walk:
            walk.append(at)
            at = parent_of.get(at)
        if at is not None:
            problems.append(f"{at} sits under its own subtree: it is drawn at the top level")
            parent_of[at] = None
    sections = [s for s in tree["sections"] if isinstance(s, str) and s]
    pinned = []
    for track in tree["pinned"]:
        if track in seen and track not in pinned:
            pinned.append(track)
        else:
            problems.append(f"pinned {track!r} is not a track here")
    out_tracks = []
    for raw in entries:
        folder = full_path(raw["path"])
        section = raw.get("section")
        if section is not None and section not in sections:
            problems.append(f"{raw['id']}'s section {section!r} is not one of the sections")
            section = None
        saved = raw.get("aliases")
        # WHY carry the old label forward as an alias: old search terms still work when every view uses the README title.
        aliases = _aliases([*(saved if isinstance(saved, list) else []), raw.get("label")])
        paused, bad = latest_status(raw)
        if bad:
            problems.append(bad)
        out_tracks.append({"id": raw["id"], "path": raw["path"], "folder": str(folder), "parent": parent_of[raw["id"]],
                           "aliases": aliases, "section": section, "archived": raw.get("archived") is True,
                           "pinned": raw["id"] in pinned, **facts(folder, sites, trust=str(folder) in trusted),
                           "paused": paused, "created": created(folder, trust=str(folder) in trusted),
                           "repo_url": repo_url(folder, trust=str(folder) in trusted)})
    from . import rollups  # noqa: PLC0415

    # PEP 0025: each track's subtree (agents working, how many below, the worst of them when worse), and the sidebar
    # Feedback row's count, computed here once so the page draws and never counts (P6)
    rollups.roll_up(out_tracks)
    feedback_open = sum(t["feedback_open"] for t in out_tracks if not t["archived"])
    out = {"schema": SCHEMA, "pinned": pinned, "sections": sections, "tracks": out_tracks, "problems": problems,
           "feedback_open": feedback_open, "openers": openers()}
    if found is not None:
        # PEP 0032: a box listed or removed since discovery last looked leaves the line at once (an Add all, a Delete)
        removed = tree.get("removed") if isinstance(tree.get("removed"), list) else []
        gone = {_key(t["path"]) for t in out_tracks} | {_key(p) for p in removed if isinstance(p, str)}
        out["found"] = [dict(f) for f in found if _key(f["folder"]) not in gone]
    out["version"] = hashlib.sha256(json.dumps(out, sort_keys=True).encode("utf-8")).hexdigest()[:16]
    return out


def find(tree: dict[str, Any], track: str) -> Path | None:
    """The folder of the track named ``track``, or None."""

    entry = _by_id(tree).get(track)
    return full_path(entry["path"]) if entry and isinstance(entry.get("path"), str) else None


# ------------------------------------------------------------------------------------------------ discovery (PEP 0032)
# Zach, 2026-11-25: "So one thing is making the blackbox agents another is adding them to vibe tracks." Every box was made
# with `blackbox new`, which knows nothing of Vibe Tracks (PEP 0024 C1), and listing it was a second step each builder
# had to remember; two were missed. Vibe Tracks owns the tree, so Vibe Tracks looks.


def discover_roots(vt_home: Path | None = None) -> list[str]:
    """Where discovery looks: ``<vt home>/config.toml``'s ``[boxes] roots`` (globs of folders; a relative one is under
    HOME, never the working directory), else DISCOVER_ROOTS.
    An empty list turns discovery off; a value that is not a list of text, or a config that does not parse, reads as the
    default (vt serve says what is wrong with a config elsewhere)."""

    from . import config  # noqa: PLC0415

    path = Path(vt_home if vt_home is not None else config.local_dir()) / config.CONFIG_NAME
    try:
        roots = config.read_config(path).section("boxes").get("roots")
    except config.ConfigError:
        return list(DISCOVER_ROOTS)
    if not isinstance(roots, list) or not all(isinstance(r, str) for r in roots):
        return list(DISCOVER_ROOTS)
    return [r for r in roots if r.strip()]


def _folders(root: str) -> Iterator[str]:
    """The folders a root names (``~/*``: every folder directly in HOME), from one ``scandir`` of its parent: a folder's
    type comes from the listing (no stat), and a dotted name only when the pattern starts with a dot (glob's rule)."""

    pattern = _key(root)                    # a relative root is under HOME, as ``~/…`` is
    parent, last = os.path.split(pattern)
    parents = sorted(glob.glob(parent)) if re.search(r"[*?[]", parent) else [parent]
    for base in parents:
        try:
            with os.scandir(base) as entries:
                for entry in entries:
                    if entry.name.startswith(".") and not last.startswith("."):
                        continue
                    if not fnmatch.fnmatchcase(entry.name, last):
                        continue
                    try:
                        if entry.is_dir():
                            yield entry.path
                    except OSError:
                        continue
        except OSError:
            continue


def _has_box_files(folder: str) -> bool:
    """``missing(folder) == []`` for a folder known to exist, the rarest file first (one stat for most folders)."""

    return all(os.path.isfile(os.path.join(folder, name)) for name in _PROBE)


def _skipped(folder: str) -> bool:
    """A folder discovery never lists by where it is: under a cache, a package tree or git's own folder, or a track
    workflow's worktrees (``*-worktrees``, ``.claude/worktrees``)."""

    parts = Path(folder).parts
    for i, part in enumerate(parts):
        if part in SKIP_PARTS or part.endswith("-worktrees") or (part == "worktrees" and i and parts[i - 1] == ".claude"):
            return True
    return False


def discover(tree: dict[str, Any], roots: list[str] | None = None, vt_home: Path | None = None) -> list[dict[str, Any]]:
    """PEP 0032: every box on this machine the tree does not list, by folder name: each folder a root names that holds
    the files every box has (``missing(folder) == []``), except

    - one the tree lists (by its own path or the folder it resolves to) or a person removed (tree.json ``removed``);
    - a git worktree (its ``.git`` is a file: the box it checks out lives elsewhere) and a track workflow's worktrees;
    - one inside another box (``blackbox_agent_agent/outputs/boxes/*``), inside vt home (its build cache), or under a
      cache or package tree (``node_modules`` …).

    Stat-level work only, and no process: one ``scandir`` per root and one stat per folder that is no box (~2 ms for
    Zach's ~300 folders in HOME). Returns ``[{folder, path, title}]``, by path."""

    roots = discover_roots(vt_home) if roots is None else roots
    from . import config  # noqa: PLC0415

    home = os.path.realpath(vt_home if vt_home is not None else config.local_dir())
    listed: set[str] = set()
    for entry in tree.get("tracks") or []:
        if isinstance(entry, dict) and isinstance(entry.get("path"), str) and entry["path"]:
            listed |= {_key(entry["path"]), os.path.realpath(_key(entry["path"]))}
    removed: set[str] = set()
    if isinstance(tree.get("removed"), list):
        for written in tree["removed"]:
            if isinstance(written, str) and written:
                removed |= {_key(written), os.path.realpath(_key(written))}
    is_box: dict[str, bool] = {}

    def inside_a_box(real: str) -> bool:
        at = os.path.dirname(real)
        while True:
            if at not in is_box:
                is_box[at] = _has_box_files(at)
            if is_box[at]:
                return True
            up = os.path.dirname(at)
            if up == at:
                return False
            at = up

    out, seen = [], set()
    for root in roots:
        for folder in _folders(root):
            if not _has_box_files(folder) or _key(folder) in listed or _key(folder) in removed or _skipped(folder):
                continue
            if os.path.isfile(os.path.join(folder, ".git")):
                continue                        # a git worktree: the box it checks out is listed (or found) elsewhere
            real = os.path.realpath(folder)
            if real in seen or real in listed or real in removed or _skipped(real):
                continue
            if real == home or real.startswith(home + os.sep) or inside_a_box(real):
                continue
            seen.add(real)
            out.append({"folder": _key(folder), "path": short_path(Path(_key(folder))),
                        "title": _title(Path(folder)) or os.path.basename(folder)})
    return sorted(out, key=lambda f: f["folder"])


def _new_since_first_look(vt_home: Path | None, found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What vt serve's own look may list unasked (PEP 0032 §4): the boxes found that were not lying there, unlisted, at
    its first look on this machine. That first look writes ``<vt home>/discovery.json`` (vt-discovery/1: when, and what
    it offered) and lists nothing; a later look lists every box found that it did not offer. An offered box stays on
    Home's line until a person adds it (Add all, ``vt add``); one that is listed, removed or gone leaves the record.

    WHY a first look that only offers: boxes already on disk and unlisted when discovery first runs were left out by
    someone, or are waiting for a parent (the vibetracks_agent ruler hands its tree over with ``vt add --parent`` while
    ``vt serve`` runs); listing them at the top level unasked would take that choice away. A box that appears after it
    (``blackbox new``, a clone) is the one that used to be forgotten. A record that is absent or unreadable is a new
    first look: the boxes found are offered, never lost."""

    from . import config  # noqa: PLC0415

    file = Path(vt_home if vt_home is not None else config.local_dir()) / DISCOVERY_FILE
    record = _json(file)
    if not (isinstance(record, dict) and record.get("schema") == DISCOVERY_SCHEMA
            and isinstance(record.get("offered"), list)):
        write(file, {"schema": DISCOVERY_SCHEMA, "since": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                     "offered": [f["path"] for f in found]})
        return []
    offered = [p for p in record["offered"] if isinstance(p, str)]
    keys = {_key(p) for p in offered}
    still = [p for p in offered if _key(p) in {_key(f["folder"]) for f in found}]
    if still != record["offered"]:
        write(file, {**record, "offered": still})
    return [f for f in found if _key(f["folder"]) not in keys]


def adopt(vt_home: Path | None = None, roots: list[str] | None = None, setup: bool = False,
          new_only: bool = False) -> dict[str, Any]:
    """Discover and list what was found, at the top level (``vt tree discover --add``, act/tree ``discover``, and vt
    serve's own look every DISCOVER_EVERY_S, PEP 0032). One read, one write under the tree's lock; nothing written when
    nothing was found. ``setup``: set the machine up first when this is its first write (as ``vt add``). ``new_only``
    (vt serve's own look): only the boxes that appeared since its first look (``_new_since_first_look``); a person's
    Add all lists every one."""

    path = tree_path(vt_home)
    with locked(path) if path.parent.is_dir() else _nolock():
        before = read(path)
        found = discover(before, roots, vt_home)
        adding = _new_since_first_look(vt_home, found) if new_only else found
        after, said = apply(before, "discover", {"paths": [f["folder"] for f in adding]})
        if after != before:
            if setup:
                done_setup = _ensure_machine()
                if done_setup:
                    print(done_setup, file=sys.stderr)
            write(path, after)
    return {**said, "found": found}


# ------------------------------------------------------------------------------------------------ adding from a URL


def is_url(source: str) -> bool:
    return bool(URL.match(source or ""))


def fetch(source: str, dest: str | None = None) -> tuple[Path, bool]:
    """The folder a source names: itself, or for a git URL a fresh clone (``dest``, else ``~/<repo name>``).
    Returns (folder, cloned). A clone that is not a box is removed again: it is the one folder this made."""

    if not is_url(source):
        return typed(source), False
    name = re.sub(r"\.git$", "", source.rstrip("/").rsplit("/", 1)[-1].rsplit(":", 1)[-1]) or "box"
    folder = typed(dest) if dest else Path.home() / name
    if folder.exists():
        if (folder / ".git").exists() and not missing(folder):
            return folder, False         # cloned before: list what is there
        raise TreeError(f"{folder} exists already and is not that box: pass --dir for the clone", 409)
    folder.parent.mkdir(parents=True, exist_ok=True)
    out = subprocess.run(["git", "clone", "--quiet", source, str(folder)], capture_output=True, text=True)
    if out.returncode != 0:
        raise TreeError(f"git clone {source} failed: {(out.stderr or out.stdout).strip()[-400:]}", 502)
    lack = missing(folder)
    if lack:
        shutil.rmtree(folder, ignore_errors=True)
        raise TreeError(f"{source} is not a black-box agent repo: it has no {', '.join(lack)} (a box holds "
                        f"{', '.join(REQUIRED)}); the clone was removed and nothing was listed")
    return folder, True


# ------------------------------------------------------------------------------------------------ a new box (PEP 0026)
#: blackbox_agent's ``blackbox new``, vendored whole and pinned (tools/vendor_blackbox.py; VENDOR.json holds the commit
#: and a sha256 per file). WHY vendored: ``vt new`` must work offline, and the acceptance stage has no network and no
#: ``blackbox`` on PATH, so ``uvx --from git+…@v0 blackbox new`` cannot run there (PEP 0026 §2).
VENDOR = Path(__file__).resolve().parents[1] / "vendor"
TITLE_MAX = 200


def slug(title: str) -> str:
    """A title as the box's folder name, the way Zach's boxes are named (``vibetracks_agent``): lower case, ASCII
    letters and digits, ``_`` between words. WHY ASCII: the folder name is also the GitHub repo's name and the track's id."""

    out = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")[:64].strip("_")
    return out or "box"


def _version(text: str) -> tuple[int, ...] | None:
    found = re.search(r"(\d+(?:\.\d+)+)", text or "")
    return tuple(int(part) for part in found.group(1).split(".")) if found else None


def starter_version() -> str:
    return json.loads((VENDOR / "blackbox_agent" / "VENDOR.json").read_text(encoding="utf-8"))["version"]


def starter() -> dict[str, Any]:
    """Which ``blackbox new`` makes the box: an installed ``blackbox`` when it is newer than the vendored copy (the newest
    at use time, so a blackbox_agent release reaches ``vt new`` without a Vibe Tracks change), else the vendored copy,
    run isolated (``-I``: no user site, no PYTHONPATH) and writing no bytecode into the package (``-B``)."""

    record = json.loads((VENDOR / "blackbox_agent" / "VENDOR.json").read_text(encoding="utf-8"))
    vendored = {"argv": [sys.executable, "-I", "-B", "-c",
                         f"import sys; sys.path.insert(0, {str(VENDOR)!r}); sys.argv[0] = 'blackbox'; "
                         "from blackbox_agent.cli import main; sys.exit(main())"],
                "version": record["version"], "where": f"vendored @ {record['commit'][:7]}"}
    installed = shutil.which("blackbox")
    if installed:
        try:
            said = subprocess.run([installed, "--version"], capture_output=True, text=True, timeout=30,
                                  stdin=subprocess.DEVNULL)
            seen = _version(said.stdout + said.stderr) if said.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired):
            seen = None
        if seen and seen > (_version(record["version"]) or ()):
            return {"argv": [installed], "version": ".".join(map(str, seen)), "where": f"installed at {installed}"}
    return vendored


def _gh(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    exe = shutil.which("gh")
    if not exe:
        raise TreeError("publishing needs GitHub's CLI: install gh (https://cli.github.com), run `gh auth login`, then the "
                        "same command again; nothing was made", 412)
    try:
        return subprocess.run([exe, *args], capture_output=True, text=True, timeout=300, cwd=str(cwd) if cwd else None,
                              stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise TreeError(f"gh {' '.join(args[:2])} did not run: {error}", 502) from error


def _git(folder: Path, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, input=stdin)


def _copy_box(source: Path, dest: Path, title: str) -> None:
    """``--from``: the source box's own files (what git tracks; every file when it is no repo), never its history, its
    README's first heading the new title, then one first commit."""

    listed = _git(source, "ls-files", "-z", "--cached")
    if listed.returncode == 0:
        names = [n for n in listed.stdout.split("\0") if n]
    else:
        names = [p.relative_to(source).as_posix() for p in sorted(source.rglob("*"))
                 if (p.is_file() or p.is_symlink()) and ".git" not in p.relative_to(source).parts]
    copied = []
    for name in names:
        src, out = source / name, dest / name
        if src.is_symlink():
            out.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(os.readlink(src), out)
        elif src.is_file():
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(src, out)
        else:
            continue                    # deleted in the working tree, or a submodule: not a file of the box
        copied.append(name)
    readme = dest / "README.md"
    text = readme.read_text(encoding="utf-8") if readme.is_file() else ""
    lines = text.splitlines()
    at = next((i for i, line in enumerate(lines) if line.startswith("# ")), None)
    if at is None:
        lines[0:0] = [f"# {title}", ""]
        if "README.md" not in copied:
            copied.append("README.md")
    else:
        lines[at] = f"# {title}"
    readme.write_text("\n".join(lines) + "\n", encoding="utf-8")
    head = _git(source, "rev-parse", "--short", "HEAD")
    at_sha = f" at {head.stdout.strip()}" if head.returncode == 0 else ""
    for step in (("init", "-q", "-b", "main"),
                 ("add", "-f", "--pathspec-from-file=-", "--pathspec-file-nul"),
                 ("commit", "-q", "-m", f"{title}: a copy of {source.name}{at_sha}, without its history (vt new --from)")):
        done = _git(dest, *step, stdin="\0".join(copied) if step[0] == "add" else None)
        if done.returncode != 0:
            raise TreeError(f"git {step[0]} in {dest} failed: {(done.stderr or done.stdout).strip()[-400:]}"
                            + (" (set git's user.name and user.email, then run the same command again)"
                               if step[0] == "commit" else ""), 500)


def make(title: Any, parent: str | None = None, dest: str | None = None, source: str | None = None,
         publish: bool = False, public: bool = False, vt_home: Path | None = None, setup: bool = False) -> dict[str, Any]:
    """``vt new`` and act/tree's ``new`` (PEP 0026): a new box, from ``blackbox new`` (or a copy of ``source``), a git
    repo with one first commit, published only when asked, then listed in the tree under ``parent``.

    Every check that can refuse runs before anything is made (the title, the parent, the folder, ``gh auth status``), and
    a box that fails half-way is removed again, so a refusal leaves HOME and the tree as they were."""

    title = _one_line(title if title is not None else "", "a track's name", TITLE_MAX).strip()
    if not title:
        raise TreeError("give the track a name: vt new \"<title>\"")
    if public and not publish:
        raise TreeError("--public goes with --publish (a public repo is a published one)")
    path = tree_path(vt_home)
    tree = read(path)
    if parent is not None:
        _need(tree, parent)
    src_folder, src_track = None, None
    if source:
        src_folder = find(tree, source)
        src_track = source if src_folder is not None else None
        if src_folder is None:
            src_folder = typed(source)
        lack = missing(src_folder)
        if lack:
            raise TreeError(f"--from {source}: no track by that id, and {src_folder} is not a box"
                            + ("" if lack == ["the folder itself"] else f" (it has no {', '.join(lack)})"), 404)
        if parent is None and src_track is not None:
            parent = _by_id(tree)[src_track].get("parent")     # a fork sits beside its source
    folder = typed(dest) if dest else Path.home() / slug(title)
    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
        raise TreeError(f"{short_path(folder)} exists already: pass --dir <folder> for the new box", 409)
    owner = None
    if publish:
        signed = _gh(["auth", "status"])
        if signed.returncode != 0:
            raise TreeError("publishing needs gh signed in to GitHub: run `gh auth login`, then the same command again; "
                            "nothing was made", 412)
        who = _gh(["api", "user"])
        try:
            owner = json.loads(who.stdout).get("login") if who.returncode == 0 else None
        except ValueError:
            owner = None
    existed = folder.exists()
    try:
        if src_folder is not None:
            folder.mkdir(parents=True, exist_ok=True)
            _copy_box(src_folder, folder, title)
            made_by = f"as a copy of {src_track or short_path(src_folder)}, without its history"
        else:
            run = starter()
            folder.parent.mkdir(parents=True, exist_ok=True)
            argv = [*run["argv"], "new", str(folder), "--name", title] + (["--owner", owner] if owner else [])
            done = subprocess.run(argv, capture_output=True, text=True, timeout=300, cwd=str(folder.parent),
                                  stdin=subprocess.DEVNULL)
            if done.returncode != 0:
                raise TreeError(f"blackbox new failed: {(done.stderr or done.stdout).strip()[-500:]}", 500)
            made_by = f"with blackbox new (blackbox-agent {run['version']}, {run['where']})"
        first = _git(folder, "rev-parse", "--verify", "-q", "HEAD")
        if first.returncode != 0:
            maker = "the track copy" if src_folder is not None else "blackbox new"
            raise TreeError(f"{maker} made no first commit in {folder}", 500)
        onboarding = {"created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                      "initial_ref": first.stdout.strip(), "report_version": ONBOARDING_REPORT_VERSION}
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        if existed:
            folder.mkdir(exist_ok=True)         # it was an empty folder before: leave it so
        raise
    published, publish_error = None, None
    if publish:
        create = _gh(["repo", "create", folder.name, "--public" if public else "--private", "--source", str(folder),
                      "--push"], cwd=folder)
        if create.returncode == 0:
            published = next((line.strip() for line in reversed(create.stdout.splitlines()) if line.strip()), None)
        else:
            publish_error = (create.stderr or create.stdout).strip()[-400:]
    with locked(path):
        before = read(path)
        after, said = apply(before, "new", {"path": str(folder), "parent": parent})
        if src_track is not None and not said.get("already") and parent == _by_id(before).get(src_track, {}).get("parent"):
            after, _ = apply(after, "move", {"id": said["id"], "parent": parent, "after": src_track})
        # WHY stamp the creation operation, even if discovery just listed the folder: Git dates can't distinguish imports.
        _by_id(after)[said["id"]]["onboarding"] = onboarding
        # Every track gets its AGENT - <name>.md hub note in the vault, linked both ways (Zach, 2026-11-29: "when I do
        # /vibetrack it also makes sure that its create like an associated AGENT - ... .md file in my personal vault").
        # WHY never fatal: the box and its tree entry are the track; a vault that can't be written is said, not raised.
        try:
            note = agent_note.ensure(title, folder, said["id"], parent=parent,
                                     parent_folder=find(after, parent) if parent else None)
        except Exception as error:  # noqa: BLE001
            note = {"error": f"{type(error).__name__}: {error}", "said": f"no vault note ({error})"}
        if note.get("path"):
            _by_id(after)[said["id"]]["vault_note"] = note["path"]
        if after != before:
            if setup:
                done_setup = _ensure_machine()
                if done_setup:
                    print(done_setup, file=sys.stderr)
            write(path, after)
    where = f" under {parent}" if parent else ""
    said = {"id": said["id"], "path": short_path(folder), "folder": str(folder), "title": title, "parent": parent,
            "made_by": made_by, "published": published, "agent_note": note,
            "said": f"made {short_path(folder)} {made_by}: a git repo with one commit, listed as {said['id']}{where}"
                    + (f"; published {published} ({'public' if public else 'private'})" if published else "")
                    + (f"; {note['said']}" if not note.get("skipped") else "")}
    if publish_error is not None:
        raise TreeError(f"{said['said']}; but publishing failed: {publish_error}. Publish it with: gh repo create "
                        f"{folder.name} {'--public' if public else '--private'} --source {short_path(folder)} --push", 502)
    return said


def act(vt_home: Path, payload: dict[str, Any], by: dict[str, Any] | None = None) -> dict[str, Any]:
    """``POST act/tree``: the page's half of every verb above, the same ``apply``. ``by`` is vt serve's own stamp for a
    pause or resume (PEP 0027 §3); the body cannot carry one (``by`` is not an act/tree key)."""

    unknown = sorted(set(payload) - set(ACT_KEYS))
    if unknown:
        raise TreeError(f"unknown field {unknown[0]!r}: act/tree takes {', '.join(ACT_KEYS)}")
    op = payload.get("op")
    args = {k: v for k, v in payload.items() if k != "op"}
    if op in ("pause", "resume"):
        args["by"] = by
    if op == "new":
        # PEP 0026: the dialog's Create is `vt new` with the dialog's fields, the same make() (parity, PEP 0020)
        for key in ("publish", "public"):
            if not isinstance(args.get(key, False), bool):
                raise TreeError(f"{key} is true or false")
        for key in ("parent", "dir", "from"):
            if args.get(key) is not None and not isinstance(args.get(key), str):
                raise TreeError(f"{key} must be text")
        return make(args.get("title"), parent=args.get("parent") or None, dest=args.get("dir") or None,
                    source=args.get("from") or None, publish=bool(args.get("publish")), public=bool(args.get("public")),
                    vt_home=vt_home)
    if op == "add":
        source = args.pop("source", None) or args.get("path")
        if not isinstance(source, str) or not source.strip():
            raise TreeError("name the box's folder, or a git URL")
        folder, _ = fetch(source.strip(), args.pop("dir", None))
        args["path"] = str(folder)
    if op == "discover":
        # PEP 0032: Home's "Add all" is `vt tree discover --add`: vt serve looks now, with this machine's roots, and
        # lists what it finds; the body names nothing (a page never chooses which folders of the machine are read)
        if args:
            raise TreeError(f"discover takes no fields ({', '.join(sorted(args))}): vt serve looks for itself")
        return adopt(vt_home)
    return update(tree_path(vt_home), op, args)


# ------------------------------------------------------------------------------------------------ the CLI


def _print(said: dict[str, Any], as_json: bool) -> None:
    print(json.dumps(said, ensure_ascii=False) if as_json else said.get("said", ""))


def _ensure_machine() -> str | None:
    """``vt init --no-scan`` when this machine has never been set up (PEP 0024 §3); what it did, or None."""

    from . import config as cfg  # noqa: PLC0415

    try:
        cfg.load_host()
        return None
    except cfg.ConfigError:
        pass
    from .init import init  # noqa: PLC0415

    done = init(no_scan=True)
    return f"set this machine up first (vt init --no-scan): {', '.join(done.get('changes') or []) or 'nothing changed'}"


def add_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vt add", description="List a black-box agent repo that already exists as a "
                                     "track (PEP 0024). Writes Vibe Tracks' own tree file, never the box.")
    parser.add_argument("source", help="the box's folder, or a git URL to clone first")
    parser.add_argument("--parent", help="the track it sits under, by its id (its box folder's name)")
    parser.add_argument("--dir", help="where a URL is cloned (default: ~/<repo name>)")
    parser.add_argument("--json", action="store_true", help="print what was done as JSON")
    args = parser.parse_args(argv)
    path = tree_path()
    try:
        folder, cloned = fetch(args.source, args.dir)
        with locked(path) if path.parent.is_dir() else _nolock():
            tree = read(path)
            after, said = apply(tree, "add", {"path": str(folder), "parent": args.parent})
            if after != tree:
                setup = _ensure_machine()
                if setup:
                    print(setup, file=sys.stderr)
                write(path, after)
    except TreeError as error:
        print(f"vt add: {error}", file=sys.stderr)
        return 2
    except Exception as error:  # noqa: BLE001 - vt init's own refusals (a bad config) are said, never a traceback
        print(f"vt add: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    if cloned:
        said["cloned"] = str(folder)
    _print(said, args.json)
    return 0


def new_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vt new", formatter_class=argparse.RawDescriptionHelpFormatter,
        description="Make a new track: a new black-box agent repo from blackbox_agent's starter (blackbox new; a copy "
                    "of another box with --from), a git repo with one first commit, listed in Vibe Tracks' tree under "
                    "--parent (PEP 0026). Nothing leaves this machine unless --publish.",
        epilog="The note form, a track note in a space (PEP 0011), is still `vt new <space> <id> --title \"…\" "
               "[--parent <id>] [--goal …]`.\n\nexamples:\n  vt new \"Grasping\" --parent bam\n"
               "  vt new \"Grasping v2\" --from grasping\n  vt new \"Grasping\" --publish          (a private GitHub repo)")
    parser.add_argument("title", help="what the track is called: its README's first heading")
    parser.add_argument("--parent", help="the track it sits under, by its id (its box folder's name)")
    parser.add_argument("--dir", help="the box's folder (default: ~/<the title as a folder name>, e.g. ~/grasping)")
    parser.add_argument("--from", dest="source", metavar="TRACK",
                        help="copy this box's files (never its history) instead of the starter; a fork sits beside it")
    parser.add_argument("--publish", action="store_true",
                        help="also make a GitHub repo and push the first commit: private, needs `gh auth login` first")
    parser.add_argument("--public", action="store_true", help="with --publish: a public repo instead of a private one")
    parser.add_argument("--json", action="store_true", help="print what was done as JSON")
    return parser


def new_main(argv: list[str] | None = None) -> int:
    parser = new_parser()
    args, extra = parser.parse_known_args(argv)
    if extra:
        parser.error(f"unrecognized arguments: {' '.join(extra)} (a title of several words is quoted: vt new \"Two "
                     f"Words\"; a track note is vt new <space> <id> --title \"…\")")
    try:
        said = make(args.title, parent=args.parent, dest=args.dir, source=args.source, publish=args.publish,
                    public=args.public, setup=True)
    except TreeError as error:
        print(f"vt new: {error}", file=sys.stderr)
        return 1 if error.status >= 500 else 2
    except Exception as error:  # noqa: BLE001 - vt init's own refusals (a bad config) are said, never a traceback
        print(f"vt new: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    _print(said, args.json)
    return 0


@contextmanager
def _nolock() -> Iterator[None]:
    """No lock file before the first write: a refused add must leave HOME exactly as it was (S1.5)."""

    yield


def tree_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vt tree", description="Vibe Tracks' own tree over the boxes (PEP 0024): "
                                     "every verb writes <vt home>/tree.json, never a box.")
    verbs = parser.add_subparsers(dest="verb", required=True)
    listing = verbs.add_parser("list", help="the tree, each box with its own title and state")
    listing.add_argument("--json", action="store_true")
    move = verbs.add_parser("move", help="put a track under another (or at the top level), before or after a sibling")
    move.add_argument("id")
    where = move.add_mutually_exclusive_group()
    where.add_argument("--parent", help="the new parent's id")
    where.add_argument("--top", action="store_true", help="the top level")
    where.add_argument("--section", help="a named sidebar section ('' clears the placement)")
    where.add_argument("--pinned", action="store_true", help="place or reorder a track in Pinned")
    move.add_argument("--unpin", action="store_true", help="remove the pin during the move")
    at = move.add_mutually_exclusive_group()
    at.add_argument("--before", help="the sibling it goes before")
    at.add_argument("--after", help="the sibling it goes after")
    at.add_argument("--index", type=int, help="its place among the siblings, from 0 (default: last)")
    for verb, what in (("pin", "pin a track: it shows in Pinned, its place in the tree kept"), ("unpin", "unpin it"),
                       ("archive", "hide a track (its box is untouched)"), ("unarchive", "show it again"),
                       ("remove", "take a track out of Vibe Tracks; its folder and repo are never touched")):
        verbs.add_parser(verb, help=what).add_argument("id")
    rename = verbs.add_parser("rename", help="set the legacy search alias ('' clears it)")
    rename.add_argument("id")
    rename.add_argument("label")
    aliases = verbs.add_parser("aliases", help="replace a track's search aliases (omit names to clear)")
    aliases.add_argument("id")
    aliases.add_argument("aliases", nargs="*")
    for verb, what in (("section-add", "make a named section"), ("section-remove", "remove a section (its tracks stay)")):
        verbs.add_parser(verb, help=what).add_argument("name")
    section = verbs.add_parser("section", help="show a track in a named section ('' takes it out)")
    section.add_argument("id")
    section.add_argument("name")
    discovering = verbs.add_parser(
        "discover", help="the boxes on this machine the tree does not list (PEP 0032); --add lists them",
        description="Every folder under the roots (config.toml [boxes] roots, default ~/*) that holds a box's five files "
                    "and the tree does not list: never a git worktree, a box inside another box, or one you removed "
                    "(`vt tree remove`; `vt add` lists it again). While it ticks, vt serve lists a box that appears by "
                    f"itself within {int(DISCOVER_EVERY_S)} s; one already there, unlisted, at its first look on this "
                    "machine it only offers (Home: Add all).")
    discovering.add_argument("--add", action="store_true", help="list each at the top level of the tree")
    for sub in verbs.choices.values():
        if sub.prog.split()[-1] != "list":
            sub.add_argument("--json", action="store_true", help="print what was done as JSON")
    return parser


def _listing(tree_view: dict[str, Any]) -> str:
    kids: dict[str | None, list[dict]] = {}
    for t in tree_view["tracks"]:
        kids.setdefault(t["parent"], []).append(t)
    lines: list[str] = []

    def walk(parent: str | None, depth: int) -> None:
        for t in kids.get(parent, []):
            marks = [m for m, on in (("pinned", t["pinned"]), (f"in {t['section']}", t["section"]),
                                     ("archived", t["archived"]), ("paused", t.get("paused"))) if on]
            name = t["title"]
            lines.append(f"{'  ' * depth}{t['id']}  {name}  [{t['state']['word']}]{'  (' + ', '.join(marks) + ')' if marks else ''}"
                         f"{'  !' + t['problem'] if t['problem'] else ''}")
            walk(t["id"], depth + 1)

    walk(None, 0)
    lines += [f"problem: {p}" for p in tree_view["problems"]]
    return "\n".join(lines) if lines else "no box listed yet: `vt add <folder>` lists one"


def _found_listing(found: list[dict[str, Any]]) -> str:
    if not found:
        return (f"nothing to add: every box under {', '.join(discover_roots())} is listed, or was removed" if discover_roots()
                else "nothing to add: discovery is off (config.toml [boxes] roots = [])")
    width = max(len(f["path"]) for f in found)
    return "\n".join([f"{f['path']:<{width}}  {f['title']}" for f in found]
                     + [f"{len(found)} not in the tree: `vt tree discover --add` lists them at the top level"])


def tree_main(argv: list[str] | None = None) -> int:
    args = tree_parser().parse_args(argv)
    path = tree_path()
    try:
        if args.verb == "list":
            tree_view = view(read(path))
            print(json.dumps(tree_view, indent=2, ensure_ascii=False) if args.json else _listing(tree_view))
            return 0
        if args.verb == "discover":
            if args.add:
                said = adopt(setup=True)
            else:
                tree = read(path)
                found = discover(tree)
                said = {"found": found, "roots": discover_roots(), "removed": tree.get("removed") or [],
                        "said": _found_listing(found)}
            print(json.dumps(said, ensure_ascii=False) if args.json else said["said"])
            return 0
        body: dict[str, Any] = {}
        if args.verb == "move":
            body = {"id": args.id, "parent": None if args.top else args.parent, "before": args.before,
                    "after": args.after, "index": args.index}
            if not args.top and args.parent is None:
                current = _need(read(path), args.id)
                body["parent"] = current.get("parent")      # a reorder among its siblings
            if args.section is not None:
                body["section"] = args.section
            if args.pinned or args.unpin:
                body["pinned"] = args.pinned
        elif args.verb in ("section-add", "section-remove"):
            body = {"name": args.name}
        elif args.verb == "rename":
            body = {"id": args.id, "label": args.label}
        elif args.verb == "aliases":
            body = {"id": args.id, "aliases": args.aliases}
        elif args.verb == "section":
            body = {"id": args.id, "name": args.name}
        else:
            body = {"id": args.id}
        op = "rename" if args.verb == "aliases" else args.verb
        said = update(path, op, {k: v for k, v in body.items() if v is not None or k == "parent"})
    except TreeError as error:
        print(f"vt tree {args.verb}: {error}", file=sys.stderr)
        return 2
    _print(said, args.json)
    return 0


def status_main(argv: list[str] | None = None, op: str = "pause") -> int:
    """``vt pause <track> [--why "<text>"]`` / ``vt resume …`` (PEP 0027 §3): one record on the track's ``status``
    list, stamped by vt (``core/records.py`` ``stamp``): the person, and the agent and its session when an agent's
    session runs it."""

    word = "Pause" if op == "pause" else "Resume"
    parser = argparse.ArgumentParser(prog=f"vt {op}", description=f"{word} a track (PEP 0027): one record on its status "
                                     "list in Vibe Tracks' own tree file, signed by vt (you, or the agent whose session "
                                     "runs this). Never writes the box.")
    parser.add_argument("id", help="the track, by its id (its box folder's name)")
    parser.add_argument("--why", help="why, stored on the record verbatim (the Agent Activity Agent cites an answer here)")
    parser.add_argument("--json", action="store_true", help="print what was done as JSON")
    args = parser.parse_args(argv)
    path = tree_path()
    try:
        from . import config as cfg  # noqa: PLC0415
        from .records import agent_session, stamp  # noqa: PLC0415

        _need(read(path), args.id)                     # an unknown track is said before any adapter is asked
        body: dict[str, Any] = {"id": args.id, "by": stamp(cfg.read_config(), agent_session(), "cli")}
        if args.why is not None:
            body["why"] = args.why
        said = update(path, op, body)
    except TreeError as error:
        print(f"vt {op}: {error}", file=sys.stderr)
        return 2
    except Exception as error:  # noqa: BLE001 - no person in config.toml, a broken config: said, never a traceback
        print(f"vt {op}: {error}", file=sys.stderr)
        return 2
    _print(said, args.json)
    return 0


def pause_main(argv: list[str] | None = None) -> int:
    return status_main(argv, "pause")


def resume_main(argv: list[str] | None = None) -> int:
    return status_main(argv, "resume")


__all__ = ["CLI_VERBS", "DISCOVER_EVERY_S", "DISCOVER_ROOTS", "OPS", "REQUIRED", "SCHEMA", "STATUS_WORDS", "TreeError",
           "act", "add_main", "adopt", "apply", "children", "created", "discover", "discover_roots", "empty", "facts",
           "fetch", "find", "full_path", "latest_status", "make", "missing",
           "new_main", "openers", "pause_main", "read", "repo_url", "resume_main", "short_path", "slug", "starter",
           "starter_version", "tree_main", "tree_path", "update", "view", "write"]
