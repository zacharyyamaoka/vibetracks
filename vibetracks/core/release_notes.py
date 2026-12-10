"""The release register (PEP 0034): one flat folder of Markdown notes, one note per release of a stable sub-assembly.

Zach, 2026-12-10 (Daily Note): "Add release register to vibe tracks — Do it 1 note per release, so we can view in obsidian base as
backdoor." The pattern is PEP 0023's, made smaller: the notes ARE the rows, ``vt state`` reads them, Obsidian's ``releases.base`` is the
back door, and vt writes only a new note.

    ---
    id: rel-pendulum-can11-tracking-v0-1     stable, so a rename in Obsidian loses nothing
    subassembly: Pendulum CAN 11 (tracking)
    version: v0.1
    released: 2026-11-30                      ISO date, the form Obsidian's date property writes
    gate: worst stop < 0.5 mm, …              the bar it passed
    result: worst stop 0.149 mm, …            what was measured against it
    evidence: /path/to/the/results.md          where the proof is
    config: board kp 800 / kd 12              what was frozen
    rerun: the CAN 11 ladder v2 runner        the command that re-runs the gate
    next: v1.0 = …                            what the next version needs
    tracks: [rig]
    filed_by: claude-code
    ---
    free Markdown

**A passed release is never edited** (Zach's process ratchet v1, ``MOC - Freezing and Stable Subassemblies (Thinking Trace)``: "raising
the bar is a new version"). So :func:`add` refuses a sub-assembly and version that already has a note, and names the next version; there
is no edit verb. A person can still change a note in Obsidian: the file is theirs, and the rule is a rule for vt's writes.

**Computed values never land in a note.** ``latest`` (the newest release of each sub-assembly) is the bundle's.

**Which folder.** ``[releases] folder`` in ``config.toml`` names it (Zach's: the vault's ``vibetracks/releases``) and new notes land there.
With none, each space's own ``releases/`` holds them, as feedback does. Both are read. Tests name a temp folder: nothing here knows a vault.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from . import feedback_notes as fn
from . import filecache

FOLDER = "releases"
PROPERTIES = ("id", "subassembly", "version", "released", "gate", "result", "evidence", "config", "rerun", "next", "tracks", "filed_by")
#: What a release must say. WHY these five: a release is the gate it passed, the proof, and how to re-run it ("before going down a
#: layer, re-run its test"); result, config and next are worth having and not worth refusing a release over.
REQUIRED = ("subassembly", "version", "gate", "evidence", "rerun")
#: The body keys act/release takes, each one property; the CLI's flag for each is ``--<key>``.
FIELDS = ("subassembly", "version", "released", "gate", "result", "evidence", "config", "rerun", "next", "tracks")
TEXT_MAX = 2000
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class Refused(ValueError):
    """A release vt will not write, in words a page or a terminal can show."""


# ---------------------------------------------------------------- reading


@dataclass
class Release:
    path: Path
    data: dict[str, Any]
    problems: list[str] = field(default_factory=list)

    @property
    def subassembly(self) -> str:
        return text_of(self.data.get("subassembly"))

    @property
    def version(self) -> str:
        return text_of(self.data.get("version"))

    @property
    def key(self) -> tuple[str, str]:
        return identity(self.subassembly, self.version)


def text_of(value: Any) -> str:
    """A property as text: a date YAML read as one goes back to its ISO form, a list to its items joined, nothing to ''."""

    if value is None:
        return ""
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, list):
        return ", ".join(text_of(item) for item in value)
    return str(value).strip()


def identity(subassembly: str, version: str) -> tuple[str, str]:
    """What makes two releases the same release: the sub-assembly and version, case and spacing aside."""

    squash = lambda s: re.sub(r"\s+", " ", unicodedata.normalize("NFC", s or "")).strip().casefold()  # noqa: E731
    return squash(subassembly), squash(version).lstrip("v")


def _parts(raw: bytes) -> tuple[dict[str, Any], str | None]:
    front, _sections, problem = fn.split(raw.decode("utf-8"))
    return front, problem


def read(path: Path) -> Release | None:
    """The release at ``path``, or None when it can't be read. Parsed once per change of the file (filecache), as feedback notes are."""

    try:
        front, problem = filecache.parsed(path, _parts)
    except (OSError, UnicodeDecodeError):
        return None
    release = Release(Path(path), dict(front), [problem] if problem else [])
    for key in REQUIRED:
        if not text_of(release.data.get(key)):
            release.problems.append(f"it says no {key}")
    return release


def folders(configured: Path | None, spaces: Mapping[str, Path]) -> list[Path]:
    """The configured folder first, then each space's own ``releases/``."""

    out = [Path(configured)] if configured is not None else []
    for root in spaces.values():
        if Path(root) / FOLDER not in out:
            out.append(Path(root) / FOLDER)
    return out


def read_all(where: Iterable[Path]) -> list[Release]:
    """Every release of each flat folder, by name; a dot file or a README is no release. A second note for one release says so."""

    out: list[Release] = []
    seen: dict[tuple[str, str], Path] = {}
    for folder in where:
        try:
            names = sorted(p for p in Path(folder).iterdir() if p.suffix == ".md" and not p.name.startswith(".") and p.name != "README.md")
        except OSError:
            continue
        for path in names:
            release = read(path)
            if release is None:
                continue
            if release.subassembly and release.version:
                if release.key in seen:
                    release.problems.append(f"a second note for {release.subassembly} {release.version} (the first: {seen[release.key].name})")
                else:
                    seen[release.key] = path
            out.append(release)
    return out


def version_rank(version: str) -> tuple:
    """``v1.10`` after ``v1.9``: the numbers in a version, compared as numbers."""

    return tuple(int(n) for n in re.findall(r"\d+", version or "")) or (-1,)


def rows(releases: Iterable[Release], vault: Mapping[str, str] | None, ref: Callable[[Path], str]) -> list[dict[str, Any]]:
    """One row per release, newest first, each with ``latest``: whether it is its sub-assembly's newest. Words as written."""

    out: list[dict[str, Any]] = []
    for release in releases:
        d = release.data
        row: dict[str, Any] = {"id": text_of(d.get("id")) or f"rel-{slug(release.subassembly)}-{slug(release.version)}",
                               "title": release.path.stem}
        for key in PROPERTIES[1:]:
            if key == "tracks":
                row[key] = fn.listed(d.get(key))
            else:
                row[key] = text_of(d.get(key)) or None
        row["note"] = fn.view_of(release, vault, ref)    # type: ignore[arg-type] - view_of reads .path only
        if release.problems:
            row["problems"] = list(release.problems)
        out.append(row)
    newest: dict[tuple[str, str], dict[str, Any]] = {}
    for row in out:
        name = identity(row["subassembly"] or row["title"], "")[0]
        held = newest.get(name)
        if held is None or _order(row) > _order(held):
            newest[name] = row
    for row in out:
        row["latest"] = any(row is held for held in newest.values())
    return sorted(out, key=_order, reverse=True)


def _order(row: Mapping[str, Any]) -> tuple:
    return (row.get("released") or "", version_rank(row.get("version") or ""), row.get("subassembly") or "", row.get("id") or "")


def report(where: Iterable[Path], vault: Mapping[str, str] | None, ref: Callable[[Path], str]) -> dict[str, Any]:
    """The bundle's ``releases`` block: ``{items}``, empty items when there is none."""

    return {"items": rows(read_all(where), vault, ref)}


def patch_bundle(bundle: Path, block: Mapping[str, Any]) -> bool:
    """``block`` as state.json's ``releases``, at once. WHY: a full ``vt state`` takes seconds on a real machine, and a release added on the
    page should show when the answer comes back; nothing in a release is computed from anything but the folder, so this is what the next pass
    writes. True when state.json changed."""

    path = Path(bundle) / "state.json"
    try:
        raw = path.read_text(encoding="utf-8")
        state = json.loads(raw)
    except (OSError, ValueError):
        return False
    if state.get("releases") == block or (not block.get("items") and "releases" not in state):
        return False
    if block.get("items"):
        state["releases"] = dict(block)
    else:
        state.pop("releases", None)
    fn.write_atomic(path, json.dumps(state, ensure_ascii=False, indent=1) + ("\n" if raw.endswith("\n") else ""))
    return True


# ---------------------------------------------------------------- writing


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()).strip("-") or "x"


def file_name(subassembly: str, version: str) -> str:
    """``<subassembly> <version>.md``, with the characters a Windows path cannot hold turned into their fullwidth forms, as feedback's are."""

    name = f"{subassembly} {version}"
    name = "".join(c for c in unicodedata.normalize("NFC", name) if c.isprintable())
    name = name.replace("?", "？").replace(":", "：").replace('"', "”").replace("/", "／").replace("\\", "＼")
    name = re.sub(r"[*<>|#^\[\]`]+", " ", name)
    return re.sub(r"\s+", " ", name).strip(" .") + ".md"


def next_version(version: str) -> str:
    """The version after this one, for the refusal: its last number plus one (``v0.1`` -> ``v0.2``), else ``<version>.1``."""

    found = list(re.finditer(r"\d+", version or ""))
    if not found:
        return f"{version}.1"
    last = found[-1]
    return f"{version[:last.start()]}{int(last.group()) + 1}{version[last.end():]}"


def _value(value: Any) -> str:
    if isinstance(value, list):
        return "[" + ", ".join(fn.yaml_value(item) for item in value) + "]"
    return fn.yaml_value(value)


def compose(fields: Mapping[str, Any], body: str = "") -> str:
    """A new note's text: its properties in the register's order. ``released`` stays unquoted so Obsidian shows its date control."""

    lines = []
    for key in PROPERTIES:
        value = fields.get(key)
        if value is None or value == "" or value == []:
            continue
        lines.append(f"{key}: {value}" if key == "released" else f"{key}: {_value(value)}")
    return "---\n" + "\n".join(lines) + "\n---\n" + (f"\n{body.rstrip()}\n" if body.strip() else "")


def clean(fields: Mapping[str, Any], today: date) -> dict[str, Any]:
    """The fields of a new release, checked; Refused names what is wrong. ``tracks`` is a list or comma-separated text."""

    unknown = sorted(set(fields) - set(FIELDS))
    if unknown:
        raise Refused(f"unknown field {unknown[0]!r}: a release says {', '.join(FIELDS)}")
    out: dict[str, Any] = {}
    for key in FIELDS:
        value = fields.get(key)
        if key == "tracks":
            items = value if isinstance(value, list) else str(value).split(",") if isinstance(value, str) else [] if value is None else None
            if items is None or not all(isinstance(item, str) for item in items):
                raise Refused("tracks is a list of track ids")
            out[key] = [item.strip() for item in items if item.strip()]
            continue
        if value is not None and not isinstance(value, str):
            raise Refused(f"{key} is text")
        text = (value or "").strip()
        if "\n" in text and key != "next":
            raise Refused(f"{key} is one line")
        if len(text) > TEXT_MAX:
            raise Refused(f"{key} is at most {TEXT_MAX} characters")
        out[key] = text
    missing = [key for key in REQUIRED if not out.get(key)]
    if missing:
        raise Refused(f"a release says its {', '.join(missing)}: what passed, the proof and how to re-run it")
    if out["released"] and not DAY.match(out["released"]):
        raise Refused("released is a date, YYYY-MM-DD")
    out["released"] = out["released"] or today.isoformat()
    return out


def add(folder: Path, where: Iterable[Path], fields: Mapping[str, Any], filed_by: str, today: date) -> Release:
    """A new release note in ``folder``, written atomically, never over a file. Refused when the sub-assembly already has that version in any
    folder read (``where``): a passed release is never edited, raising the bar is a new version."""

    said = clean(fields, today)
    key = identity(said["subassembly"], said["version"])
    known = read_all([*where, folder])
    # WHY the newest version of the sub-assembly, not the one asked for: with v0.1 and v0.2 out, a second v0.1 should hear v0.3
    newest = max((r.version for r in known if r.key[0] == key[0]), key=version_rank, default=said["version"])
    for release in known:
        if release.key == key:
            raise Refused(f"{release.subassembly} {release.version} is already released ({release.path.name}). A passed release is never "
                          f"edited: raising the bar is a new version, --version {next_version(newest)}")
    path = Path(folder) / file_name(said["subassembly"], said["version"])
    text = compose({"id": f"rel-{slug(said['subassembly'])}-{slug(said['version'])}", **said, "filed_by": filed_by})
    Path(folder).mkdir(parents=True, exist_ok=True)
    # WHY a temp file and a hard link, not os.replace: the link fails if the name exists, so two writers can never both win, and Obsidian
    # never sees half a note. WHY a dot name: the watcher and Obsidian skip it
    handle, temp = tempfile.mkstemp(prefix=f".{path.name}.", dir=folder)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as out:
            out.write(text)
        os.chmod(temp, 0o644)
        try:
            os.link(temp, path)
        except FileExistsError as error:
            raise Refused(f"{path.name} already exists in {folder}: a passed release is never edited; raising the bar is a new version, "
                          f"--version {next_version(newest)}") from error
    finally:
        Path(temp).unlink(missing_ok=True)
    release = read(path)
    assert release is not None
    return release


# ---------------------------------------------------------------- where, for a config


def configured_folder(config: Any) -> Path | None:
    named = config.section("releases").get("folder") if hasattr(config, "section") else None
    return Path(str(named)).expanduser() if isinstance(named, str) and named else None


def home_folder(config: Any) -> Path:
    """Where a new release lands: the configured folder, else the home space's ``releases/``."""

    configured = configured_folder(config)
    if configured is not None:
        return configured
    home = config.home_space() if hasattr(config, "home_space") else None
    if home is None:
        spaces = list(getattr(config, "spaces", {}).values())
        if not spaces:
            raise Refused("no [releases] folder in config.toml and no space to hold one: `vt init` first")
        home = spaces[0]
    return Path(home.path) / FOLDER


def vault_for(folder: Path | None, known: Mapping[str, str] | None) -> dict[str, str] | None:
    """The vault a releases folder lies in: the feedback notes' vault (it carries Obsidian's name for it) when it holds the folder, else the
    nearest ``.obsidian`` above it."""

    if folder is None:
        return None
    if known and Path(known["root"]) in Path(folder).parents:
        return dict(known)
    return fn.vault_of(folder)


# ---------------------------------------------------------------- the CLI: vt release add | list | check


CLI_VERB = "release"


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="vt release", description="The release register (PEP 0034): one note per release of a stable "
                                "sub-assembly. A passed release is never edited; raising the bar is a new version.")
    sub = p.add_subparsers(dest="action", required=True)
    add_p = sub.add_parser("add", help="file a new release: a new note, refused if that sub-assembly already has that version")
    add_p.add_argument("--subassembly", required=True, help="what was frozen, e.g. 'Pendulum CAN 11 (tracking)'")
    add_p.add_argument("--version", required=True, help="its version, e.g. v0.2")
    add_p.add_argument("--gate", required=True, help="the bar it passed")
    add_p.add_argument("--evidence", required=True, help="where the proof is: a file, a commit, a report")
    add_p.add_argument("--rerun", required=True, help="the command that re-runs the gate")
    add_p.add_argument("--result", help="what was measured against the gate")
    add_p.add_argument("--config", help="what was frozen with it: gains, a model, a commit")
    add_p.add_argument("--next", help="what the next version needs")
    add_p.add_argument("--tracks", help="track ids, comma separated")
    add_p.add_argument("--released", help="YYYY-MM-DD (default: today)")
    add_p.add_argument("--json", action="store_true", help="print the new row as JSON")
    list_p = sub.add_parser("list", help="every release, newest first; * marks each sub-assembly's latest")
    list_p.add_argument("--json", action="store_true", help="print the rows as JSON")
    check_p = sub.add_parser("check", help="is the register still true? every note reads, says its re-run line, names a commit and a tag "
                             "its repo still has, and no --repo has a release tag without a note; exit 1 on any finding; writes nothing",
                             description="Check the release register (core/release_check.py; docs/how-to/release-a-package.md). Read-only.")
    check_p.add_argument("--repo", action="append", default=[], metavar="PATH", help="a repo to look through for release-looking tags "
                         "(v0.2, pkg-v0.2) that have no note; repeat it")
    check_p.add_argument("--root", action="append", default=None, metavar="DIR", help="where a repo a note names is looked for, as "
                         "<DIR>/<name> (default: your home folder); repeat it")
    check_p.add_argument("--folder", action="append", default=None, metavar="DIR", help="a folder of release notes to check instead of the "
                         "configured ones; repeat it")
    check_p.add_argument("--all-tags", action="store_true", help="also ask for a note for tags older than a repo's first registered release")
    check_p.add_argument("--json", action="store_true", help="print the findings as JSON")
    return p


def _where(config: Any) -> list[Path]:
    return folders(configured_folder(config), {name: entry.path for name, entry in config.spaces.items()})


def main(argv: list[str] | None = None) -> int:
    from . import config as cfg, records  # noqa: PLC0415

    args = parser().parse_args(argv)
    if args.action == "check":
        from . import release_check  # noqa: PLC0415

        # WHY --folder skips the config: the checker must run on a copy or a fixture, on a machine with no `vt init`
        checked = [Path(f).expanduser() for f in args.folder] if args.folder else _where(cfg.read_config())
        roots = [Path(r) for r in args.root] if args.root is not None else [Path.home()]
        return release_check.run(checked, [Path(r) for r in args.repo], roots, args.all_tags, args.json)
    config = cfg.read_config()
    where = _where(config)
    vault = vault_for(configured_folder(config), None)
    if args.action == "list":
        found = rows(read_all(where), vault, lambda path: str(path))
        if args.json:
            print(json.dumps(found, ensure_ascii=False, indent=1))
            return 0
        if not found:
            print(f"no releases yet in {', '.join(str(f) for f in where)}")
        for row in found:
            mark = "*" if row["latest"] else " "
            print(f"{mark} {row['released'] or '?':10}  {row['subassembly'] or row['title']} {row['version'] or ''}  ·  {row['gate'] or ''}")
        return 0
    fields = {key: getattr(args, key) for key in FIELDS if getattr(args, key) is not None}
    try:
        by = records.Ctx.load().by()
        release = add(home_folder(config), where, fields, records.filer_of(by), date.today())
    except Refused as error:
        print(f"vt {CLI_VERB}: refused: {error}", file=sys.stderr)
        return 2
    except records.VerbError as error:
        print(f"vt {CLI_VERB}: {error}", file=sys.stderr)
        return 2
    row = rows([release], vault, lambda path: str(path))[0]
    print(json.dumps(row, ensure_ascii=False, indent=1) if args.json else f"released {release.subassembly} {release.version}: {release.path}")
    return 0


__all__ = ["FIELDS", "FOLDER", "PROPERTIES", "REQUIRED", "Refused", "Release", "add", "clean", "compose", "file_name", "folders",
           "home_folder", "identity", "main", "next_version", "patch_bundle", "read", "read_all", "report", "rows", "vault_for"]
