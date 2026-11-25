"""Spaces on disk: which copy to read, the writer pin, and the line logs (PEP 0011 §1, §3, §7).

    vt space list                                   each space, its path and its writer (this machine or a peer)
    vt space join <path> --writer <machine>         pin a space on this machine, once
    vt space set-writer <machine> [--space NAME]    move the writer; on the new writer, adopt the old one's files

A space is one folder-sync project: this machine's files at its root, each peer's read-only copy under
``hosts/<peer>/`` (folder-sync's ``peers_dir``, never published). The rules this module keeps:

- **Notes, space.yaml and shares come from the pinned writer host's folder only**: this root when this machine is the
  writer, else ``hosts/<writer>/``. A copy anywhere else is ignored (``vt check`` reports it).
- **Events, live files, records and producer folders come from this root and every ``hosts/*/``.** :func:`read_log`
  reads ``<kind>/<host>/<YYYY-MM-DD>[.N].jsonl`` from both: a line's ``host`` must equal its folder, ``(host, id)`` is
  deduped with the first line kept, a last line with no newline is skipped and counted (a write in progress), and a bad
  line is a counted problem, never fatal. Unknown types are skipped and counted "newer than me" (read mode).
- **Time is read from inside lines.** File names carry the UTC day and are used only to skip days, with a day of slack;
  modification times are never read.
- **The writer pin is local** (``config.toml``). WHY: a new machine can't learn the writer from ``space.yaml`` without
  already knowing which copy of it to trust. Moving the writer copies (never moves) the old writer's notes,
  ``space.yaml`` and shares into the new writer's own folder; nothing is ever deleted.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

import yaml

from . import config as cfg
from . import rules, schema

DAY_FILE = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:\.(\d+))?\.jsonl$")
KINDS = {"events": "vt-event/1", "records": "vt-record/1"}
#: What a new writer adopts from the old writer's copy (PEP 0011 §7, "The writer host").
WRITER_FILES = ("space.yaml", "tracks", "shares")


# ------------------------------------------------------------------------------------------------ spaces


@dataclass(frozen=True)
class Space:
    name: str
    root: Path
    writer: str | None

    def writer_root(self, host: str | None) -> Path:
        """Where this space's notes, space.yaml and shares are read: this root on the writer, else its copy."""

        if self.writer is None or self.writer == host:
            return self.root
        return self.root / "hosts" / self.writer

    def note(self, track: str, host: str | None) -> Path | None:
        path = self.writer_root(host) / "tracks" / f"{track}.md"
        return path if path.is_file() else None


def spaces(config: cfg.Config | None = None) -> list[Space]:
    """The spaces config.toml pins on this machine, home first."""

    config = config or cfg.read_config()
    out = [Space(entry.name, entry.path, entry.writer) for entry in config.spaces.values()]
    out.sort(key=lambda space: (space.name != config.home, space.name))
    return out


def space_named(name_or_path: str | Path, config: cfg.Config | None = None) -> Space:
    """A configured space by name or by path (a path config.toml doesn't pin has no writer)."""

    config = config or cfg.read_config()
    text = str(name_or_path)
    for space in spaces(config):
        if space.name == text:
            return space
    path = Path(text).expanduser().resolve()
    for space in spaces(config):
        if space.root.expanduser().resolve() == path:
            return space
    return Space(path.name, path, None)


def find_track(track: str, config: cfg.Config | None = None, host: str | None = None,
               only: Iterable[Space] | None = None) -> tuple[Space, Path] | None:
    """The space whose writer copy holds ``tracks/<track>.md``, and that note (the first space, home first)."""

    config = config or cfg.read_config()
    host = host if host is not None else cfg.this_host_or_none()
    for space in (list(only) if only is not None else spaces(config)):
        note = space.note(track, host)
        if note is not None:
            return space, note
    return None


def space_root_of(path: Path) -> Path | None:
    """The space a file sits in: the nearest folder with space.yaml or .folder-sync.toml, skipping peers' copies
    (``<space>/hosts/<peer>/space.yaml`` is a copy; its space is ``<space>``)."""

    start = path if path.is_dir() else path.parent
    for candidate in (start, *start.parents):
        if (candidate / "space.yaml").is_file() or (candidate / ".folder-sync.toml").is_file():
            outer = candidate.parent.parent
            if candidate.parent.name == "hosts" and ((outer / "space.yaml").is_file()
                                                     or (outer / ".folder-sync.toml").is_file()
                                                     or cfg.HOST_ID.match(candidate.name)):
                return outer
            return candidate
    return None


# ------------------------------------------------------------------------------------------------ the line logs


@dataclass
class LogRead:
    """What :func:`read_log` found: the lines, deduped, in read order, and every line it skipped, by why."""

    lines: list[dict] = field(default_factory=list)
    files: int = 0
    torn: int = 0
    bad: int = 0
    newer: int = 0
    refused: int = 0
    dup: int = 0
    wrong_host: int = 0
    problems: list[str] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        return {"lines": len(self.lines), "files": self.files, "torn": self.torn, "bad": self.bad,
                "newer": self.newer, "refused": self.refused, "dup": self.dup, "wrong_host": self.wrong_host}

    def note(self, text: str) -> None:
        if len(self.problems) < 20:
            self.problems.append(text)


def day_files(folder: Path) -> list[Path]:
    """``<YYYY-MM-DD>[.N].jsonl`` in ``folder``, by day then roll index (the order they were written)."""

    found = []
    try:
        entries = list(folder.iterdir())
    except OSError:
        return []
    for path in entries:
        match = DAY_FILE.match(path.name)
        if match and path.is_file():
            found.append((match.group(1), int(match.group(2) or 0), path))
    return [path for _, _, path in sorted(found)]


def log_folders(root: Path, kind: str) -> list[tuple[str, Path, str | None]]:
    """``(host, folder, peer)`` for ``<root>/<kind>/<host>/`` and each ``<root>/hosts/<peer>/<kind>/<host>/``.

    This root first, then peers by id. A peer's copy holding another machine's folder is listed with its peer, so the
    reader can refuse it (each machine writes only its own folder)."""

    out: list[tuple[str, Path, str | None]] = []

    def scan(base: Path, peer: str | None) -> None:
        try:
            hosts = sorted(p for p in (base / kind).iterdir() if p.is_dir())
        except OSError:
            return
        for folder in hosts:
            out.append((folder.name, folder, peer))

    scan(root, None)
    try:
        peers = sorted(p for p in (root / "hosts").iterdir() if p.is_dir())
    except OSError:
        peers = []
    for peer in peers:
        scan(peer, peer.name)
    return out


def _day_ok(name: str, since: datetime | None, until: datetime | None) -> bool:
    match = DAY_FILE.match(name)
    if not match:
        return False
    day = date.fromisoformat(match.group(1))
    slack = timedelta(days=1)   # file names are only for skipping, with a day of slack (PEP 0011 §1, "Time")
    if since is not None and day < (since.astimezone(timezone.utc).date() - slack):
        return False
    if until is not None and day > (until.astimezone(timezone.utc).date() + slack):
        return False
    return True


def parse_lines(raw: bytes, result: LogRead, where: str, expect: str, folder_host: str | None,
                seen: set[tuple[str, str]], since: datetime | None = None,
                until: datetime | None = None) -> Iterable[dict]:
    """The usable lines of one JSONL file (read mode). Everything skipped is counted in ``result``."""

    name = schema.CONTRACTS[expect]
    validator = schema.validator(name, "read")
    known = schema.known_types(name)
    text = raw.decode("utf-8", errors="replace")
    chunks = text.split("\n")
    if chunks and chunks[-1] != "":
        if chunks[-1].strip():
            result.torn += 1
            result.note(f"{where}: last line has no newline (a write in progress?): skipped")
        chunks = chunks[:-1]
    for number, body in enumerate(chunks, start=1):
        if not body.strip():
            continue
        try:
            line = json.loads(body)
        except ValueError:
            result.bad += 1
            result.note(f"{where}:{number}: not JSON")
            continue
        if not isinstance(line, dict):
            result.bad += 1
            continue
        if line.get("schema") != expect:
            got, why = schema.contract_for(line.get("schema"))
            result.refused += 1
            result.note(f"{where}:{number}: {why or 'expected ' + expect}")
            continue
        if line.get("type") not in known:
            result.newer += 1     # a newer peer's type: skipped and counted, never fatal (PEP 0011 §2)
            continue
        errors = validator.errors(line)
        if errors:
            result.bad += 1
            result.note(f"{where}:{number}: {errors[0]}")
            continue
        if folder_host is not None and line.get("host") != folder_host:
            result.wrong_host += 1
            result.note(f"{where}:{number}: host {line.get('host')} is not its folder {folder_host}")
            continue
        key = (line["host"], line["id"])
        if key in seen:
            result.dup += 1
            continue
        if since is not None or until is not None:
            when = rules.parse_ts(line["ts"])
            if (since is not None and when < since) or (until is not None and when > until):
                continue
        seen.add(key)
        yield line


def read_log(root: Path, kind: str = "events", since: datetime | None = None, until: datetime | None = None,
             extra: Iterable[tuple[str, Path]] = ()) -> LogRead:
    """Every ``vt-event/1`` (or ``vt-record/1``) line of a space, from this root and every peer copy, deduped.

    ``extra`` adds ``(host, file)`` pairs read after the day files: this host's ``pending.jsonl`` (its events not yet
    flushed into the space), so local views are never behind the minute-long flush."""

    expect = KINDS[kind]
    result = LogRead()
    seen: set[tuple[str, str]] = set()
    for host, folder, peer in log_folders(root, kind):
        if not cfg.HOST_ID.match(host):
            result.note(f"{folder}: not a machine id; skipped")
            continue
        if peer is not None and host != peer:
            result.note(f"{folder}: peer {peer}'s copy holds {host}'s {kind}; ignored (one writer per folder)")
            continue
        for path in day_files(folder):
            if not _day_ok(path.name, since, until):
                continue
            try:
                raw = path.read_bytes()
            except OSError as exc:
                result.note(f"{path}: {exc}")
                continue
            result.files += 1
            result.lines.extend(parse_lines(raw, result, str(path), expect, host, seen, since, until))
    for host, path in extra:
        try:
            raw = path.read_bytes()
        except OSError:
            continue
        result.files += 1
        result.lines.extend(parse_lines(raw, result, str(path), expect, host, seen, since, until))
    return result


# ------------------------------------------------------------------------------------------------ the writer pin


def known_machines(root: Path) -> dict[str, str]:
    """``{host id: name}`` this machine can see for a space: itself, and each peer's synced live file."""

    out: dict[str, str] = {}
    try:
        me = cfg.load_host()
        out[me["id"]] = me["name"]
    except cfg.ConfigError:
        pass
    try:
        peers = sorted(p for p in (root / "hosts").iterdir() if p.is_dir())
    except OSError:
        peers = []
    for peer in peers:
        try:
            live = json.loads((peer / "events" / peer.name / "live.json").read_text(encoding="utf-8"))
            out.setdefault(peer.name, str(live.get("host_name") or ""))
        except (OSError, ValueError, AttributeError):
            out.setdefault(peer.name, "")
    return out


def resolve_machine(machine: str, root: Path) -> str:
    """A machine id from ``self`` / ``this``, a machine id, or a machine's name as its synced live file gives it."""

    if machine in ("self", "this", "me"):
        return cfg.this_host()
    if cfg.HOST_ID.match(machine):
        return machine
    known = known_machines(root)
    hits = [host for host, name in known.items() if name and name.lower() == machine.lower()]
    if len(hits) == 1:
        return hits[0]
    listed = ", ".join(f"{name or '?'} ({host})" for host, name in known.items()) or "none yet"
    if hits:
        raise cfg.ConfigError(f"{machine!r} names {len(hits)} machines; pass the id. Known: {listed}")
    raise cfg.ConfigError(f"no machine named {machine!r} here; pass its id (the uuid in its ~/.folder-sync/host.json). "
                          f"Known: {listed}")


def _space_yaml(path: Path) -> dict | None:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return None
    return data if isinstance(data, dict) else None


def join(path: str | Path, writer: str, name: str | None = None, config: cfg.Config | None = None,
         force: bool = False) -> dict[str, Any]:
    """``vt space join``: pin the space at ``path`` on this machine, with its writer host. Idempotent."""

    config = config or cfg.read_config()
    if name and cfg.space_name_problem(name):
        raise cfg.ConfigError(f"{cfg.space_name_problem(name)}; pass another --name")    # before any folder is made
    root = Path(path).expanduser().resolve()
    created = not root.exists()
    root.mkdir(parents=True, exist_ok=True)
    host = resolve_machine(writer, root)
    me = cfg.this_host()
    declared = _space_yaml((root if host == me else root / "hosts" / host) / "space.yaml") or {}
    name = name or (declared.get("name") if isinstance(declared.get("name"), str) else None) or root.name.lower()
    if cfg.space_name_problem(name):
        raise cfg.ConfigError(f"{cfg.space_name_problem(name)}; pass --name")
    current = config.spaces.get(name)
    if current is not None and current.path.expanduser().resolve() != root and not force:
        raise cfg.ConfigError(f"space {name!r} is already pinned at {current.path}; pass --name for another name, or "
                              "--force to repoint it")
    for other in config.spaces.values():
        if other.name != name and other.path.expanduser().resolve() == root:
            raise cfg.ConfigError(f"{root} is already pinned as space {other.name!r}")
    config.set_space(name, root, host)
    home_set = False
    if not config.home:
        config.data["home"] = name
        home_set = True
    changed = cfg.write_config(config)
    return {"space": name, "path": str(root), "writer": host, "writer_is_me": host == me, "created_folder": created,
            "home_set": home_set, "config_changed": changed, "config": str(config.path),
            "space_yaml_seen": bool(declared)}


def _adopt(root: Path, old: str, force: bool) -> tuple[list[str], list[str]]:
    """Copy the old writer's space.yaml, tracks/ and shares/ from ``hosts/<old>/`` into this root.

    Returns ``(copied, conflicts)``; with conflicts and no ``force`` nothing is copied. Copies, never moves."""

    source = root / "hosts" / old
    pairs: list[tuple[Path, Path]] = []
    for item in WRITER_FILES:
        origin = source / item
        if origin.is_file():
            pairs.append((origin, root / item))
        elif origin.is_dir():
            for path in sorted(p for p in origin.rglob("*") if p.is_file()):
                pairs.append((path, root / item / path.relative_to(origin)))
    # WHY as_posix: these are space-relative names in a report, the same on every OS (they sync), never C:\\ style
    conflicts = [target.relative_to(root).as_posix() for origin, target in pairs
                 if target.exists() and target.read_bytes() != origin.read_bytes()]
    if conflicts and not force:
        return [], conflicts
    copied = []
    for origin, target in pairs:
        if target.exists() and target.read_bytes() == origin.read_bytes():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(origin, target)
        copied.append(target.relative_to(root).as_posix())
    return copied, conflicts


def _add_owner_host(path: Path, host: str) -> bool:
    """Add ``host`` to space.yaml's ``owner_hosts`` (the new writer applies edits only from listed machines)."""

    data = _space_yaml(path)
    if data is None:
        return False
    hosts = data.get("owner_hosts")
    if isinstance(hosts, list) and host in hosts:
        return False
    data["owner_hosts"] = (list(hosts) if isinstance(hosts, list) else []) + [host]
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True, default_flow_style=None, width=1000),
                    encoding="utf-8")
    return True


def set_writer(machine: str, names: Iterable[str] = (), config: cfg.Config | None = None, adopt: bool = True,
               force: bool = False) -> list[dict[str, Any]]:
    """``vt space set-writer``: pin a new writer for each named space (default: every space).

    On the new writer, the old writer's ``space.yaml``, ``tracks/`` and ``shares/`` are copied from its synced copy into
    this machine's own folder first, and this machine is added to ``owner_hosts``. On the old writer, its own copies
    stay where they are (vt never deletes) and are ignored from now on; the result says so."""

    config = config or cfg.read_config()
    me = cfg.this_host()
    wanted = list(names) or list(config.spaces)
    unknown = [name for name in wanted if name not in config.spaces]
    if unknown:
        raise cfg.ConfigError(f"no space {', '.join(unknown)} in {config.path}; pinned: {', '.join(config.spaces) or 'none'}")
    results = []
    for name in wanted:
        entry = config.spaces[name]
        root = entry.path
        new = resolve_machine(machine, root)
        old = entry.writer
        result: dict[str, Any] = {"space": name, "from": old, "to": new, "copied": [], "conflicts": [], "changed": False}
        if old == new:
            results.append({**result, "note": "already the writer"})
            continue
        if new == me and old and adopt:
            if not (root / "hosts" / old).is_dir():
                results.append({**result, "error": f"hosts/{old}/ is not here yet: let folder-sync pull the old "
                                                   "writer's copy first, or pass --no-adopt to start from this "
                                                   "machine's own files"})
                continue
            copied, conflicts = _adopt(root, old, force)
            result.update(copied=copied, conflicts=conflicts)
            if conflicts and not force:
                results.append({**result, "error": "this machine's own copies differ from the old writer's: "
                                f"{', '.join(conflicts[:5])}{' …' if len(conflicts) > 5 else ''}; move them aside, or "
                                "pass --force to take the old writer's"})
                continue
            if _add_owner_host(root / "space.yaml", me):
                result["copied"].append("space.yaml (owner_hosts + this machine)")
        if old == me and new != me:
            result["note"] = ("this machine's own space.yaml, tracks/ and shares/ are now ignored copies; move them out "
                              "of the space once the new writer has adopted them (vt never deletes them)")
        config.set_space(name, root, new)
        result["changed"] = True
        results.append(result)
    cfg.write_config(config)
    return results


# ------------------------------------------------------------------------------------------------ the command


def _machine_label(host: str | None, me: str | None, root: Path) -> str:
    if host is None:
        return "unpinned"
    if host == me:
        return f"this machine ({host})"
    name = known_machines(root).get(host) or "?"
    return f"{name} ({host})"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vt space", description="This machine's spaces and their writer pins.")
    verbs = parser.add_subparsers(dest="verb", required=True)
    listing = verbs.add_parser("list", help="each space, its path and its writer")
    listing.add_argument("--json", action="store_true")
    joining = verbs.add_parser("join", help="pin a space on this machine (once per machine)")
    joining.add_argument("path")
    joining.add_argument("--writer", required=True, help="the writer host: a machine id, its name, or self")
    joining.add_argument("--name", help="the space's name (default: its space.yaml's name, else the folder's)")
    joining.add_argument("--force", action="store_true", help="repoint a space already pinned at another path")
    joining.add_argument("--json", action="store_true")
    moving = verbs.add_parser("set-writer", help="move the writer host; run it on each machine")
    moving.add_argument("machine", help="the new writer: a machine id, its name, or self")
    moving.add_argument("--space", action="append", default=[], help="a space name (repeatable; default: every space)")
    moving.add_argument("--no-adopt", action="store_true", help="on the new writer, don't copy the old writer's files")
    moving.add_argument("--force", action="store_true", help="overwrite this machine's differing copies when adopting")
    moving.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.verb == "list":
            config = cfg.read_config()
            me = cfg.this_host_or_none()
            rows = [{"space": s.name, "path": str(s.root), "home": s.name == config.home, "writer": s.writer,
                     "writer_is_me": s.writer == me, "exists": s.root.is_dir(),
                     "notes": len(list((s.writer_root(me) / "tracks").glob("*.md"))) if s.root.is_dir() else 0}
                    for s in spaces(config)]
            if args.json:
                print(json.dumps(rows, indent=1))
            else:
                if not rows:
                    print(f"no spaces pinned in {config.path}: run `vt init`, or `vt space join <path> --writer <machine>`")
                for row, space in zip(rows, spaces(config)):
                    print(f"{row['space']}{' (home)' if row['home'] else ''}: {row['path']} · writer "
                          f"{_machine_label(space.writer, me, space.root)} · {row['notes']} notes"
                          + ("" if row["exists"] else " · folder missing"))
            return 0
        if args.verb == "join":
            result = join(args.path, args.writer, args.name, force=args.force)
            if args.json:
                print(json.dumps(result, indent=1))
            else:
                print(f"space {result['space']}: {result['path']} · writer "
                      + ("this machine" if result["writer_is_me"] else result["writer"])
                      + (" · created the folder" if result["created_folder"] else "")
                      + (" · now the home space" if result["home_set"] else ""))
                if not result["space_yaml_seen"]:
                    print("  no space.yaml from the writer here yet: folder-sync brings it on its next pull")
            return 0
        results = set_writer(args.machine, args.space, adopt=not args.no_adopt, force=args.force)
        if args.json:
            print(json.dumps(results, indent=1))
        else:
            for result in results:
                head = f"space {result['space']}: writer {result['from'] or 'unpinned'} -> {result['to']}"
                if result.get("error"):
                    print(f"{head}: not changed: {result['error']}")
                    continue
                print(head + ("" if result["changed"] else f" ({result.get('note')})"))
                if result["copied"]:
                    print(f"  adopted {len(result['copied'])} file(s): {', '.join(result['copied'][:6])}"
                          + (" …" if len(result["copied"]) > 6 else ""))
                if result.get("note") and result["changed"]:
                    print(f"  {result['note']}")
        return 1 if any(r.get("error") for r in results) else 0
    except cfg.ConfigError as exc:
        print(f"vt space: {exc}", file=sys.stderr)
        return 1


__all__ = ["DAY_FILE", "LogRead", "Space", "day_files", "find_track", "join", "known_machines", "log_folders",
           "main", "parse_lines", "read_log", "resolve_machine", "set_writer", "space_named", "space_root_of",
           "spaces"]
