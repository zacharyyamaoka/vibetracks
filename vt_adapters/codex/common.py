"""Small shared pieces: ids, times, paths, the machine id, atomic writes and repo ids. Stdlib only."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import NAME

UTC = timezone.utc
HOST_ID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
SID = re.compile(r"^[a-z0-9][a-z0-9-]*:.+$")
_TS = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d{1,9}))?(Z|[+-]\d{2}:\d{2})$")
REPO_ID = re.compile(r"^([a-z0-9-]+([.][a-z0-9-]+)+/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+|local/[A-Za-z0-9_.-]+)$")


def eid(*parts: str) -> str:
    """A stable id from the agent's own key (PEP 0011 §2.3), so a re-run or a backfill changes nothing. The same
    recipe as ``fixtures/make_spaces.py``: the first 16 hex of sha256 over the parts joined by U+001F."""

    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()[:16]


def parse_ts(value: Any) -> datetime | None:
    """An RFC 3339 time with an offset (``Z`` or ``±hh:mm``, up to 9 fractional digits) as an aware UTC datetime.
    WHY our own: Codex writes nanoseconds in session_index.jsonl, which Python 3.11's fromisoformat refuses."""

    if not isinstance(value, str):
        return None
    match = _TS.match(value)
    if not match:
        return None
    base, frac, zone = match.groups()
    text = base + (("." + (frac + "000000")[:6]) if frac else "") + ("+00:00" if zone == "Z" else zone)
    try:
        return datetime.fromisoformat(text).astimezone(UTC)
    except ValueError:
        return None


def fmt_ts(when: datetime) -> str:
    """UTC, second precision, ``Z``: the one form vt writes (``vibetracks.core.rules.fmt_ts``)."""

    return when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def floor_minute(when: datetime) -> datetime:
    return when.replace(second=0, microsecond=0)


def vt_home() -> Path:
    """``$VT_HOME``, else ``~/.vibetracks`` (also on Windows: ``%USERPROFILE%\\.vibetracks``, never AppData)."""

    override = os.environ.get("VT_HOME")
    return Path(override) if override else Path.home() / ".vibetracks"


def state_dir() -> Path:
    """This adapter's own state: the poll cursor and the hooks' pid and ask records. Never synced."""

    return vt_home() / "cursors" / NAME


def spool_dir() -> Path:
    """Where hooks drop their one file each: ``$VT_SPOOL`` (a sandboxed session's writable folder) or the home's."""

    override = os.environ.get("VT_SPOOL")
    return Path(override) if override else vt_home() / "spool"


def codex_homes() -> list[Path]:
    """``$VT_CODEX_HOMES`` (os.pathsep-separated; the older ``$VIBETRACKS_CODEX_HOMES`` is still accepted, and the
    ``VT_`` one wins), else ``$CODEX_HOME``, else ``~/.codex``."""

    override = os.environ.get("VT_CODEX_HOMES") or os.environ.get("VIBETRACKS_CODEX_HOMES")
    if override:
        return [Path(p) for p in override.split(os.pathsep) if p]
    return [Path(os.environ.get("CODEX_HOME") or (Path.home() / ".codex"))]


def account_of(home: Path) -> str | None:
    """A label for a Codex home that isn't the default one: ``~/.codex-work`` -> ``work``. None for ``~/.codex``.
    WHY a label and never the login: the event schema refuses an email, and an account id is not metadata we keep."""

    name = home.name.lstrip(".")
    if not name.startswith(("codex-", "codex_")):
        return None   # ~/.codex, or a home named some other way (a fixture, $CODEX_HOME=/srv/x): the default account
    label = re.sub(r"[^A-Za-z0-9._-]", "-", name[len("codex-"):])[:40]
    return label or None


def machine_id(explicit: str | None = None) -> tuple[str | None, str | None]:
    """(host id, why not) from ``--host`` or folder-sync's ``~/.folder-sync/host.json`` (``folder-sync-host/1``), the
    one machine id vt and folder-sync share (PEP 0011 §3). The adapter only reads it; ``vt init`` writes it."""

    if explicit:
        return (explicit, None) if HOST_ID.match(explicit) else (None, f"--host {explicit!r} is not a host id")
    path = Path.home() / ".folder-sync" / "host.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError:
        return None, "no machine id yet (~/.folder-sync/host.json): run vt init"
    except ValueError:
        return None, "~/.folder-sync/host.json is not JSON"
    host = data.get("id") if isinstance(data, dict) else None
    if isinstance(host, str) and HOST_ID.match(host):
        return host, None
    return None, "~/.folder-sync/host.json holds no host id"


def write_atomic(path: Path, text: str) -> None:
    """A temp file beside ``path`` (dot-named, so a reader listing the folder skips it), then a rename."""

    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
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


# ---------------------------------------------------------------- repo ids (PEP 0011 §2.1 "Repo ids")


def repo_from_origin(url: Any) -> str | None:
    """The normalised origin: ``https://github.com/o/n.git`` and ``git@github.com:o/n`` -> ``github.com/o/n``.
    Credentials and ports are dropped; an origin that isn't host/owner/name gives None (the schema allows no other)."""

    if not isinstance(url, str) or not url.strip():
        return None
    text = url.strip()
    scp = re.match(r"^(?:[^@/]+@)?([^:/]+):(?!//)(.+)$", text)
    if "://" in text:
        parts = urlsplit(text)
        host, path = (parts.hostname or ""), parts.path
    elif scp:
        host, path = scp.group(1), scp.group(2)
    else:
        return None
    path = path.strip("/")
    path = path[:-4] if path.endswith(".git") else path
    candidate = f"{host.lower()}/{path}"
    return candidate if REPO_ID.match(candidate) else None


def _git_dirs(cwd: str) -> tuple[Path, Path] | None:
    """(the worktree's top folder, the repo's common git dir) for a cwd on this host, read from files only (no git
    process). A linked worktree's ``.git`` is a file naming its gitdir, whose ``commondir`` names the shared one."""

    try:
        here = Path(cwd)
        if not here.is_absolute():
            return None
        for top in (here, *here.parents):
            dot = top / ".git"
            if dot.is_dir():
                return top, dot.resolve()
            if dot.is_file():
                text = dot.read_text(encoding="utf-8", errors="replace").strip()
                if not text.startswith("gitdir:"):
                    return None
                gitdir = Path(text[len("gitdir:"):].strip())
                gitdir = gitdir if gitdir.is_absolute() else (top / gitdir)
                common = gitdir
                if (gitdir / "commondir").is_file():
                    rel = (gitdir / "commondir").read_text(encoding="utf-8", errors="replace").strip()
                    common = Path(rel) if Path(rel).is_absolute() else gitdir / rel
                return top, common.resolve()
    except OSError:
        return None
    return None


def repo_of(cwd: Any, origin: Any) -> dict | None:
    """``{id, worktree}`` for a session: the id from the origin Codex recorded, else ``local/<main checkout folder>``
    from the realpath of git's common dir (WHY realpath: a symlinked folder or an outside worktree must give the same
    id). ``worktree`` is the linked worktree's top folder when the cwd is in one, else null."""

    found = _git_dirs(cwd) if isinstance(cwd, str) else None
    repo_id = repo_from_origin(origin)
    worktree = None
    if found is not None:
        top, common = found
        main = common.parent if common.name == ".git" else common
        if top.resolve() != main.resolve():
            worktree = str(top)
        if repo_id is None:
            name = re.sub(r"[^A-Za-z0-9_.-]", "-", main.name)
            repo_id = f"local/{name}" if name else None
    if repo_id is None or not REPO_ID.match(repo_id):
        return None
    return {"id": repo_id, "worktree": worktree}
