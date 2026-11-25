"""This machine's side of Vibe Tracks: its id, its ``config.toml`` and the one data-path resolver (PEP 0011 §1, §3, §8).

    local_dir()             $VT_HOME, else ~/.vibetracks (%USERPROFILE%\\.vibetracks on Windows, never AppData)
    ensure_host()           ~/.folder-sync/host.json (folder-sync-host/1): read it, or write it in folder-sync's format
    read_config()           <local_dir>/config.toml: person, home, [spaces.<name>] path + writer, [repos], [ingest]
    resolve_space(arg)      --space PATH > $VT_HOME/config.toml > ~/.vibetracks/config.toml (the home space)
    repo_identity(path)     (repo id, main checkout) from git: the normalised origin, or local/<name>

Stdlib only. Nothing here runs git or touches a file at import time (PEP 0011 §8, "The wheel").

**The machine id is folder-sync's.** WHY (PEP 0011 §3): a space made before folder-sync is installed would otherwise
name every file after an id that later changes. So vt reads ``~/.folder-sync/host.json`` and, when it is absent, writes
it exactly as folder-sync's ``internal/host/host.go`` (``Ensure``) does, so folder-sync adopts it instead of minting a
second id: a lowercase UUID v4, the OS hostname, ``created_at`` in RFC 3339 UTC, Go's ``json.MarshalIndent(h, "", "  ")``
bytes plus a newline, a private temp file hard-linked into place (the link fails when the file already exists, so two
first runs racing can never mint two ids), and never a re-mint over a file that is there.

**The config is local and never synced.** It pins each space's writer host (WHY a local pin: a new machine can't learn
the writer from ``space.yaml`` without already knowing which copy of it to trust) and maps repo ids to checkouts on
this host (``[repos]``), so a ``vibe-spec.repo`` resolves per host, never from where a note sits.
"""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import tempfile
import tomllib
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

HOST_SCHEMA = "folder-sync-host/1"
HOST_ID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
SPACE_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
#: Space names a space may not take. WHY ``local``: the owner bundle's host-local refs are ``f/local/<key>``, so a space
#: named local would shadow them (``f/<space>/…``) (PEP 0011 contract B). WHY ``vibetracks``: it is Vibe Tracks' own
#: folder-sync project under the one account, where the owner bundle goes online (core/online.py; folder-sync PEP
#: 0003), so a space of that name would sync into the same project as that copy.
RESERVED_SPACES = frozenset({"local", "vibetracks"})


def space_name_problem(name: str) -> str | None:
    """Why ``name`` can't name a space, or None."""

    if not SPACE_NAME.match(name):
        return f"space name {name!r}: lowercase letters, digits and '-' (it is a folder-sync project)"
    if name == "vibetracks":
        return ("space name 'vibetracks' is reserved: it is the folder-sync project your own view goes online in; "
                "pick another name")
    if name in RESERVED_SPACES:
        return (f"space name {name!r} is reserved: the owner bundle's host-local refs are f/{name}/<key>, which a "
                "space of that name would shadow; pick another name")
    return None
REPO_ID = re.compile(r"^([a-z0-9-]+([.][a-z0-9-]+)+/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+|local/[A-Za-z0-9_.-]+)$")
CONFIG_NAME = "config.toml"
HEADER = "# ~/.vibetracks/config.toml (PEP 0011 §1): local to this machine, never synced. vt init / vt space write it."
#: The checkout this package was imported from. Only :func:`legacy_workspace` reads it (see there).
SOURCE_CHECKOUT = Path(__file__).resolve().parents[2]


class ConfigError(Exception):
    """config.toml or host.json can't be used; the message says what to run."""


# ------------------------------------------------------------------------------------------------ where things live


def local_dir() -> Path:
    """``$VT_HOME``, else ``~/.vibetracks``. WHY never AppData on Windows: a packaged app (Claude Desktop's MSIX)
    virtualizes AppData, so a file written there from an agent's shell is invisible to Task Scheduler and new
    terminals (PEP 0011 §8)."""

    home = os.environ.get("VT_HOME")
    return Path(home).expanduser() if home else Path.home() / ".vibetracks"


def config_path() -> Path:
    return local_dir() / CONFIG_NAME


def host_file() -> Path:
    """folder-sync's ``~/.folder-sync/host.json``: HOME (USERPROFILE on Windows), as folder-sync's own layout reads it."""

    return Path.home() / ".folder-sync" / "host.json"


# ------------------------------------------------------------------------------------------------ the machine id


def encode_host(host: dict[str, str]) -> bytes:
    """Byte for byte what Go's ``json.MarshalIndent(h, "", "  ")`` plus ``'\\n'`` writes for host.go's struct.

    WHY the escapes: Go's encoder is HTML-safe (``<``, ``>``, ``&``) and escapes U+2028/U+2029, and keeps every other
    character as UTF-8; Python's ``ensure_ascii=False`` keeps all of them, so the five are escaped here."""

    text = json.dumps({key: host[key] for key in ("schema", "id", "name", "created_at")}, indent=2, ensure_ascii=False)
    for raw, escaped in (("<", "\\u003c"), (">", "\\u003e"), ("&", "\\u0026"), (" ", "\\u2028"),
                         (" ", "\\u2029")):
        text = text.replace(raw, escaped)
    return (text + "\n").encode("utf-8")


def load_host(path: Path | None = None) -> dict[str, str]:
    """host.go ``Load``: the file's fields; ConfigError when it is missing or its id is not a lowercase UUID v4."""

    path = Path(path or host_file())
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(f"this machine has no id yet ({path}): run `vt init`") from None
    except (OSError, ValueError) as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    if not isinstance(data, dict) or not HOST_ID.match(str(data.get("id") or "")):
        raise ConfigError(f"{path}: {data.get('id') if isinstance(data, dict) else data!r} is not a host id "
                          "(a lowercase UUID v4)")
    return {"schema": str(data.get("schema") or ""), "id": data["id"], "name": str(data.get("name") or ""),
            "created_at": str(data.get("created_at") or "")}


def ensure_host(path: Path | None = None) -> tuple[dict[str, str], bool]:
    """host.go ``Ensure``: the host file, minted on first use. Returns ``(host, minted)``."""

    path = Path(path or host_file())
    if path.exists():
        # It exists: another first run just made it, or it is corrupt. Never re-mint over it (host.go does the same).
        return load_host(path), False
    host = {"schema": HOST_SCHEMA, "id": str(uuid.uuid4()), "name": socket.gethostname() or "host",
            "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix="host-", suffix=".tmp")   # 0600, like os.CreateTemp
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(encode_host(host))
        try:
            os.link(tmp, path)
        except FileExistsError:
            return load_host(path), False
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    return host, True


def this_host() -> str:
    """This machine's id; ConfigError (saying to run ``vt init``) when it has none."""

    return load_host()["id"]


def this_host_or_none() -> str | None:
    try:
        return this_host()
    except ConfigError:
        return None


# ------------------------------------------------------------------------------------------------ config.toml


@dataclass(frozen=True)
class SpaceEntry:
    name: str
    path: Path
    writer: str | None


@dataclass
class Config:
    """The parsed ``config.toml`` (``data`` holds every key, so a rewrite keeps keys this vt doesn't know)."""

    path: Path
    data: dict[str, Any]
    header: list[str]
    exists: bool

    @property
    def person(self) -> str | None:
        value = self.data.get("person")
        return value if isinstance(value, str) and value else None

    @property
    def home(self) -> str | None:
        value = self.data.get("home")
        return value if isinstance(value, str) and value else None

    @property
    def spaces(self) -> dict[str, SpaceEntry]:
        out: dict[str, SpaceEntry] = {}
        for name, entry in (self.data.get("spaces") or {}).items():
            if isinstance(entry, dict) and isinstance(entry.get("path"), str):
                writer = entry.get("writer")
                out[name] = SpaceEntry(name, Path(os.path.expanduser(entry["path"])),
                                       writer if isinstance(writer, str) and writer else None)
        return out

    @property
    def repos(self) -> dict[str, Path]:
        return {repo: Path(os.path.expanduser(path)) for repo, path in (self.data.get("repos") or {}).items()
                if isinstance(path, str)}

    def section(self, name: str) -> dict[str, Any]:
        value = self.data.get(name)
        return value if isinstance(value, dict) else {}

    def home_space(self) -> SpaceEntry | None:
        return self.spaces.get(self.home or "") if self.home else None

    def set_space(self, name: str, path: Path, writer: str | None) -> None:
        problem = space_name_problem(name)
        if problem:
            raise ConfigError(problem)
        spaces = self.data.setdefault("spaces", {})
        entry = dict(spaces.get(name) or {})
        entry["path"] = str(path)
        if writer:
            entry["writer"] = writer
        spaces[name] = entry


def read_config(path: Path | None = None) -> Config:
    """``config.toml`` (an empty Config when it is absent). ConfigError when it is not TOML."""

    path = Path(path or config_path())
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return Config(path, {}, [HEADER], False)
    except OSError as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path} is not TOML: {exc}") from exc
    header = []
    for line in text.splitlines():
        if not line.startswith("#"):
            break
        header.append(line)
    return Config(path, data, header or [HEADER], True)


_BARE = re.compile(r"^[A-Za-z0-9_-]+$")


def _key(name: str) -> str:
    return name if _BARE.match(name) else json.dumps(name, ensure_ascii=False)


def _value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)   # a JSON string is a valid TOML basic string
    if isinstance(value, (datetime,)):
        return value.isoformat()
    if isinstance(value, list):
        return "[" + ", ".join(_value(item) for item in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{_key(k)} = {_value(v)}" for k, v in value.items()) + "}"
    raise ConfigError(f"config.toml can't hold {type(value).__name__} values")


def render_config(data: dict[str, Any], header: Iterable[str] = (HEADER,)) -> str:
    """TOML for ``data``: top-level keys, then each table (``[spaces.work]``), in the order they were read."""

    lines = list(header)

    def table(prefix: list[str], body: dict[str, Any]) -> None:
        scalars = [(k, v) for k, v in body.items() if not isinstance(v, dict)]
        tables = [(k, v) for k, v in body.items() if isinstance(v, dict)]
        if prefix and (scalars or not tables):
            lines.append("")
            lines.append("[" + ".".join(_key(p) for p in prefix) + "]")
        for key, value in scalars:
            lines.append(f"{_key(key)} = {_value(value)}")
        for key, value in tables:
            table(prefix + [key], value)

    table([], data)
    text = "\n".join(lines).strip("\n") + "\n"
    if tomllib.loads(text) != data:   # never write a file that reads back differently
        raise ConfigError("config.toml would not read back as written; nothing was changed")
    return text


def write_config(config: Config) -> bool:
    """Write ``config`` atomically when its content changed. True when the file changed."""

    text = render_config(config.data, config.header)
    path = config.path
    try:
        if path.read_text(encoding="utf-8") == text:
            return False
    except OSError:
        pass
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".config-", suffix=".tmp")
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
    config.exists = True
    return True


# ------------------------------------------------------------------------------------------------ the resolver


def resolve_space(space: str | os.PathLike[str] | None = None, config: Config | None = None) -> Path:
    """The one data path (PEP 0011 §8): ``--space PATH`` (or a configured space's name), else the config's home space.

    The config is ``$VT_HOME/config.toml`` when ``VT_HOME`` is set, else ``~/.vibetracks/config.toml``. This replaces
    the ``parents[2]/workspace`` defaults: a space is never found from where the code sits."""

    config = config or read_config()
    if space:
        text = os.fspath(space)
        named = config.spaces.get(text)
        if named is not None and os.sep not in text and "/" not in text:
            return named.path
        return Path(text).expanduser().resolve()
    home = config.home_space()
    if home is not None:
        return home.path
    if config.home and config.home not in config.spaces:
        raise ConfigError(f"{config.path}: home = {config.home!r} names no [spaces.{config.home}]")
    raise ConfigError("no space: pass --space PATH, or run `vt init` (it writes "
                      f"{config.path} with a home space)")


def repo_checkout(repo_id: str, config: Config | None = None) -> Path | None:
    """This host's checkout of ``repo_id`` from ``[repos]`` (None when it isn't mapped here)."""

    config = config or read_config()
    path = config.repos.get(repo_id)
    return path if path is not None else None


def legacy_workspace() -> Path:
    """The pre-0011 ``workspace/`` that the Aug 25 panel, the dashboard adapters, the git share's hub and the kpi and
    spec routes still read: ``$VIBETRACKS_WORKSPACE``, else this source checkout's ``workspace/``.

    WHY it still exists: those modules keep today's page working until each track switches over (PEP 0011 §10.3), and
    step 3.2 deletes them with ``workspace/``. WHY here: it used to be five copies of ``parents[2] / "workspace"``; now
    there is one, so 3.2 deletes one function. New code never calls it: it resolves a space with
    :func:`resolve_space`."""

    value = os.environ.get("VIBETRACKS_WORKSPACE")
    return Path(value) if value else SOURCE_CHECKOUT / "workspace"


def font_dirs(config: Config | None = None) -> list[Path]:
    """Where the home page's local fonts are read from, first hit wins: ``$VIBETRACKS_HOME_FONT_DIR``,
    ``<local_dir>/fonts``, ``~/.local/share/vibetracks/fonts``, then config.toml's ``[fonts] dirs``.

    WHY no literal paths: the face is Anthropic's, extracted from Claude Desktop on one machine; a machine without a
    copy falls back to system-ui. Listing a folder in config.toml (or copying the two files into ``fonts/``) brings it
    back, with no path to anyone's home in the code."""

    out = [os.environ.get("VIBETRACKS_HOME_FONT_DIR", ""), str(local_dir() / "fonts"),
           str(Path.home() / ".local/share/vibetracks/fonts")]
    try:
        extra = (config or read_config()).section("fonts").get("dirs") or []
    except ConfigError:
        extra = []
    out += [str(Path(os.path.expanduser(p))) for p in extra if isinstance(p, str)]
    return [Path(p) for p in dict.fromkeys(out) if p]


# ------------------------------------------------------------------------------------------------ repo ids


_REMOTE = re.compile(r"^(?:[a-z][a-z0-9+.-]*://)?(?:[^@/]+@)?([^/:]+)(?::\d+)?[:/](.+?)(?:\.git)?/*$", re.I)


def normalise_remote(url: str) -> str | None:
    """``https://github.com/o/n.git`` | ``git@github.com:o/n.git`` | ``ssh://git@host/o/n`` -> ``host/o/n``.

    None for anything that isn't ``<host>/<owner>/<name>`` (a local path, a nested group)."""

    match = _REMOTE.match(url.strip())
    if not match:
        return None
    host = match.group(1).lower()
    parts = [p for p in match.group(2).split("/") if p]
    if len(parts) != 2 or "." not in host:
        return None
    candidate = f"{host}/{parts[0]}/{parts[1]}"
    return candidate if REPO_ID.match(candidate) else None


def _git(folder: Path, *args: str) -> str | None:
    try:
        done = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, timeout=20,
                              stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def repo_identity(path: str | os.PathLike[str]) -> tuple[str, Path] | None:
    """``(repo id, main checkout)`` for a folder inside a git repo, else None (PEP 0011 §2.1, "Repo ids").

    The normalised origin, or ``local/<name>``, where ``<name>`` is the folder name of the main checkout found from the
    realpath of git's common dir. WHY realpath: a symlinked folder or an outside worktree must give the same id as the
    main checkout."""

    common = _git(Path(path), "rev-parse", "--path-format=absolute", "--git-common-dir")
    if not common:
        return None
    real = Path(os.path.realpath(common))
    checkout = real.parent if real.name == ".git" else real
    origin = _git(checkout, "remote", "get-url", "origin")
    repo_id = normalise_remote(origin) if origin else None
    if repo_id is None:
        name = re.sub(r"[^A-Za-z0-9_.-]", "-", checkout.name) or "repo"
        repo_id = f"local/{name}"
    return repo_id, checkout


def scan_repos(roots: Iterable[Path]) -> tuple[dict[str, Path], list[str]]:
    """Every git checkout at or one level below each root: ``({repo id: main checkout}, problems)``.

    Two different checkouts of one id keep the first found (sorted), and the rest are named in ``problems``."""

    found: dict[str, Path] = {}
    problems: list[str] = []
    seen: set[Path] = set()
    for root in roots:
        root = Path(root).expanduser()
        try:
            children = sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith("."))
        except OSError:
            continue
        for folder in [root, *children]:
            if not (folder / ".git").exists():
                continue
            identity = repo_identity(folder)
            if identity is None:
                continue
            repo_id, checkout = identity
            if checkout in seen:
                continue
            seen.add(checkout)
            if repo_id in found and found[repo_id] != checkout:
                problems.append(f"{repo_id}: {checkout} and {found[repo_id]} both claim it; kept {found[repo_id]}")
                continue
            found[repo_id] = checkout
    return found, problems


__all__ = ["Config", "ConfigError", "HOST_ID", "SOURCE_CHECKOUT", "SPACE_NAME", "SpaceEntry", "config_path",
           "encode_host", "ensure_host", "font_dirs", "host_file", "legacy_workspace", "load_host", "local_dir",
           "normalise_remote", "read_config", "render_config", "repo_checkout", "repo_identity", "resolve_space",
           "scan_repos", "this_host", "this_host_or_none", "write_config"]


def launch_cwd() -> str:
    """The folder vt was started in: ``$VT_LAUNCH_CWD`` (vt serve records it before it leaves that folder), else the
    working directory. WHY: vt serve does not stay in the folder it was started in (views/serve.py ``main``), so what
    defaulted to the working directory (the sps checkout, the roadmap's workspace) reads it here."""

    return os.environ.get("VT_LAUNCH_CWD") or os.getcwd()
