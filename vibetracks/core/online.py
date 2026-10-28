"""The owner's own view online (PEP 0011b, "The owner's view online", 2026-10-27).

    <vt home>/bundle/    the owner bundle vt serve shows (vt state writes it)
          |  build(): copied as it is; bundle.json told where it is shown; the owner-audience scan
          v
    <vt home>/online/    the folder-sync project vibetracks -> users/<account id>/vibetracks/hosts/<this machine>/
      bundle/            the copy, so the page reads users/<id>/vibetracks/hosts/<host>/bundle/bundle.json

Zach, Oct 27: "I want it to be user friendly and I should be able to like login to vibetracks.dev into my account and
see what I see locally". So a person's own tracks go online with no share and no setup: the machine that writes their
home space puts the owner bundle it computes into their own prefix on its sync pass (core/sync.py, at most once a
minute), and vibetracks.dev shows it to them, signed in, and to nobody else: its page reads the copy through the one
account's own API, ``/fs/v1/folders/vibetracks/files/<host>/bundle/<path>`` (folder-sync PEP 0003 §3.3; worker/site/
account.js), never with a key of Vibe Tracks' own.

WHY the project ``vibetracks``: one identity across Zach's apps (PEP 0003, 2026-10-27), and in it each app is the
folder-sync project named after it in the accounts Worker's registry (apps.json: vibetracks -> project vibetracks), as
Robot Parts is ``robotparts``. WHY under ``bundle/``: the project's root stays free for anything else Vibe Tracks keeps
there later (a web host's files, PEP 0003 §3.4). A space named ``vibetracks`` is refused (config.RESERVED_SPACES), so a
space never shadows it.

**What the copy is.** ``state.json`` and ``tracks/<id>.json`` byte for byte, and ``bundle.json`` with two changes that
say where it is shown: ``capabilities: {}`` (display only, P6: nothing online writes, so no control is drawn) and
``online: {host, name}`` (the machine it came from, which the page names: "as of 22:45, from desktop", "on desktop
only"). Refs stay the owner bundle's: the page maps ``f/<space>/<self|host>/<path>`` to the person's own synced space
files (``/fs/v1/folders/<space>/files/<host>/<path>``) and never asks for ``f/local/...`` (a {local} or {repo, path} file
stays on its machine).

**The owner-audience scan**, before the first write (WHY before, as vt export's: folder-sync keeps every replaced file
30 days in its locked ``_trash/``). It refuses the whole copy for:

- a file that is not one of the bundle's own (bundle.json, state.json, tracks/<id>.json);
- a document the strict schemas refuse (vt-bundle-1, vt-state-1, vt-state-track-1), or a bundle.json that is not an
  owner bundle of this machine. WHY the schemas are the guard against prompts and transcripts: adapters emit metadata
  only (PEP 0011 §2.3), no field of these schemas holds a prompt, a reply or a tool's input or output, and every free
  string is bounded, so a document they accept carries neither (tests/test_online.py replays a transcript full of
  canaries through the adapter, ingest and vt state, and finds none in the copy);
- this machine's own secret, the session token in account.json, anywhere.

What stays, because only the owner reads it: absolute paths, machine names and ids, the owner's emails. Shares to
other people keep vt export's strict scan (core/export.py).

**Who pushes.** The pinned writer of the home space only: one copy per person, the canonical view (it reads every
space's notes from their writer and every machine's events). A second copy appears only when the writer moves (``vt
space set-writer``) or two machines each pin themselves; vibetracks.dev then shows the newest and names the others in
the freshness line. WHY not every machine: each copy is about 1.7 MB that changes by ~0.3 MB a minute (measured on
Zach's bundle, 2026-10-27), and folder-sync fetches every other machine's copy too.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any

from . import config as cfg
from . import schema

#: The folder-sync project the copy syncs as: Vibe Tracks' own under the one account (PEP 0003's apps.json). A space of
#: this name is refused (config.RESERVED_SPACES), so a machine joining the account's spaces never joins it as one.
PROJECT = "vibetracks"
#: The project's folder, in <vt home> (local, never a space), and the copy's place in it.
FOLDER = "online"
BUNDLE = "bundle"
#: At most one new copy a minute. WHY: folder-sync re-uploads every changed file and keeps the replaced one 30 days in
#: _trash/; the owner bundle rewrites bundle.json and state.json every 10 s pass (the same cadence an export keeps).
EVERY = timedelta(seconds=60)
TRACK_FILE = re.compile(r"^tracks/[a-z0-9][a-z0-9-]{0,62}\.json$")
SCHEMAS = {"bundle.json": "vt-bundle-1", "state.json": "vt-state-1"}


def folder() -> Path:
    """The folder-sync project folder (``.folder-sync.toml`` and its peers' ``hosts/`` live here)."""

    return cfg.local_dir() / FOLDER


def copy_dir() -> Path:
    """Where the copy itself is written: ``<vt home>/online/bundle/``."""

    return folder() / BUNDLE


def bundle_dir(config: cfg.Config) -> Path:
    """The owner bundle this machine's tick writes (core/state.py ``tick``'s default)."""

    return config.path.parent / "bundle"


def home_space(config: cfg.Config) -> cfg.SpaceEntry | None:
    """The home space, else (no home named) the first space by name."""

    spaces = config.spaces
    if config.home:
        return spaces.get(config.home)
    return spaces[sorted(spaces)[0]] if spaces else None


def pushes(config: cfg.Config, host: str | None) -> bool:
    """Whether this machine puts the person's view online: it is the pinned writer of the home space."""

    home = home_space(config)
    return bool(host and home is not None and home.writer == host)


@dataclass
class Copy:
    """The online copy, in memory: every file it holds, and what the scan found (empty: it may be written)."""

    files: dict[str, bytes] = field(default_factory=dict)
    findings: list[dict[str, str]] = field(default_factory=list)


def allowed(path: str) -> bool:
    return path in SCHEMAS or bool(TRACK_FILE.match(path))


def _read(bundle: Path) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    for path in sorted(bundle.rglob("*")):
        rel = path.relative_to(bundle).as_posix()
        if path.is_file() and not any(part.startswith(".") for part in rel.split("/")):
            files[rel] = path.read_bytes()
    return files


def read_bundle(bundle: Path) -> dict[str, bytes]:
    """The owner bundle's files, read whole. WHY bundle.json read again at the end: vt state may be writing the bundle
    (vt serve's tick and the sync thread run side by side); a pass that changed it while it was read is read again
    once, so the copy's files come from one pass."""

    for _ in range(2):
        files = _read(bundle)
        try:
            after = (bundle / "bundle.json").read_bytes()
        except OSError:
            after = None
        if after is not None and after == files.get("bundle.json"):
            break
    return files


def as_shown_online(raw: bytes, host: str, name: str) -> bytes:
    """The owner bundle.json as the online copy carries it: no capability, and the machine it came from."""

    doc = json.loads(raw.decode("utf-8"))
    if not isinstance(doc, dict):
        raise ValueError("bundle.json is not a JSON object")
    doc["capabilities"] = {}            # WHY: display only online (P6); nothing on vibetracks.dev writes
    doc["online"] = {"host": host, "name": name}
    return (json.dumps(doc, indent=1, ensure_ascii=False) + "\n").encode("utf-8")


def scan(files: dict[str, bytes], host: str, token: str | None) -> list[dict[str, str]]:
    """Every reason this copy may not go online (the module's docstring lists them); empty when it may."""

    findings: list[dict[str, str]] = []

    def add(path: str, kind: str, what: str) -> None:
        findings.append({"file": path, "kind": kind, "what": what})

    if "bundle.json" not in files or "state.json" not in files:
        add("bundle.json", "no bundle", "the owner bundle has no bundle.json or state.json yet (vt state writes them)")
    for path, data in sorted(files.items()):
        if not allowed(path):
            add(path, "not a bundle file", "only bundle.json, state.json and tracks/<id>.json go online")
            continue
        try:
            text = data.decode("utf-8")
            doc = json.loads(text)
        except (UnicodeDecodeError, ValueError) as error:
            add(path, "not JSON", str(error)[:120])
            continue
        for error in schema.validator(SCHEMAS.get(path, "vt-state-track-1"), "strict").errors(doc)[:8]:
            add(path, "refused by the strict schema", str(error)[:200])
        if path == "bundle.json" and isinstance(doc, dict):
            if (doc.get("audience") or {}).get("kind") != "owner":
                add(path, "not an owner bundle", "only the owner's own bundle goes to the owner's prefix")
            if doc.get("capabilities") != {}:
                add(path, "a capability online", "the online copy is display only (capabilities {})")
            if (doc.get("online") or {}).get("host") != host:
                add(path, "another machine's copy", "online.host must be this machine")
        if token and token in text:
            add(path, "this machine's session token", "account.json's token must never leave account.json")
    return findings


def build(bundle: Path, host: str, name: str, token: str | None = None) -> Copy:
    """The online copy of the owner bundle in ``bundle``, scanned: ``copy.findings`` empty means it may be written."""

    copy = Copy(read_bundle(bundle) if bundle.is_dir() else {})
    if "bundle.json" in copy.files:
        try:
            copy.files["bundle.json"] = as_shown_online(copy.files["bundle.json"], host, name)
        except (UnicodeDecodeError, ValueError) as error:
            copy.findings.append({"file": "bundle.json", "kind": "not JSON", "what": str(error)[:120]})
            return copy
    copy.findings = scan(copy.files, host, token)
    return copy


def write(copy: Copy, out: Path) -> dict[str, list[str]]:
    """Writes ``copy`` into ``out``: changed files only, atomically, bundle.json last; a file it no longer holds is
    removed. Never called with findings."""

    assert not copy.findings, "an online copy with findings is never written"
    out.mkdir(parents=True, exist_ok=True)
    written, kept = [], []
    held = [p.relative_to(out).as_posix() for p in sorted(out.rglob("*")) if p.is_file()]
    # WHY only the bundle's own names: folder-sync keeps .folder-sync.toml here and its peers' copies under hosts/
    removed = [rel for rel in held if allowed(rel) and rel not in copy.files]
    for rel, data in sorted(copy.files.items(), key=lambda pair: pair[0] == "bundle.json"):
        path = out / rel
        if path.is_file() and path.read_bytes() == data:
            kept.append(rel)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        written.append(rel)
    for rel in removed:
        (out / rel).unlink()
    return {"written": written, "removed": removed, "kept": kept}


def say(findings: list[dict[str, Any]]) -> str:
    """One line for sync.json and ``vt sync``: why the copy was not put online."""

    first = findings[0]
    more = f" (and {len(findings) - 1} more)" if len(findings) > 1 else ""
    return f"not put online: {first['file']}: {first['kind']}: {first['what']}{more}"


__all__ = ["BUNDLE", "EVERY", "FOLDER", "PROJECT", "Copy", "allowed", "build", "bundle_dir", "copy_dir", "folder",
           "home_space", "pushes", "say", "scan", "write"]
