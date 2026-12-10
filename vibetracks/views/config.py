"""What ``vt serve`` needs to know about this machine: its spaces, the person, the host id, the bundle and the spool.

    ~/.vibetracks/config.toml   person = "...", home = "...", [spaces.<name>] path, writer; [repos]   (PEP 0011 §1)
    ~/.folder-sync/host.json    {schema: folder-sync-host/1, id, name}                                   (PEP 0011 §3)

The data path is ``--space`` flags > ``$VT_HOME/config.toml`` > ``~/.vibetracks/config.toml`` (PEP 0011 §8). The owner
bundle is ``<vt home>/bundle/`` and the spool ``<vt home>/spool/`` unless a flag names others.

WHY a small reader here and not core lane D's config module: lane D owns ``core/config.py`` and is written beside this
one. This reads the same keys the barrier's ``migrate_workspace.py`` writes and ``core/check.py`` already reads, and is
the one place to swap for lane D's resolver when it lands.
"""

from __future__ import annotations

import json
import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

HOST_ID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
SPACE_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
EMAIL = re.compile(r"^[^@ ]+@[^@ ]+[.][^@ ]+$")
#: WHY reserved (PEP 0011 contract B3): ``f/local/<key>`` is this machine's host-local files, a note's ``{local}`` and
#: ``{repo, path}`` refs. A space by this name would make ``f/local/…`` mean two things, so none may be called it.
RESERVED_SPACE = "local"


class ConfigError(ValueError):
    """A flag or a config file vt serve cannot use, with the reason."""


@dataclass(frozen=True)
class Space:
    name: str
    path: Path
    #: The pinned writer host (PEP 0011 §5); None when the config names none.
    writer: str | None = None


@dataclass
class ServeConfig:
    bundle: Path
    spool: Path
    vt_home: Path
    spaces: dict[str, Space] = field(default_factory=dict)
    person: str | None = None
    host: str | None = None
    host_name: str | None = None
    home_space: str | None = None
    #: repo id -> this host's checkout (config.toml ``[repos]``): where a note's ``{repo, path}`` ref resolves here
    repos: dict[str, str] = field(default_factory=dict)
    #: PEP 0023: config.toml ``[feedback] folder`` and ``vault``
    feedback_folder: Path | None = None
    vault_name: str | None = None
    #: PEP 0034: config.toml ``[releases] folder``
    releases_folder: Path | None = None

    def section(self, name: str) -> dict:
        """What ``core.feedback_notes`` asks a config for."""

        if name != "feedback":
            return {}
        return {**({"folder": str(self.feedback_folder)} if self.feedback_folder else {}), **({"vault": self.vault_name} if self.vault_name else {})}

    def note_path(self, space: str, track: str) -> Path | None:
        """The pinned writer's copy of ``tracks/<track>.md`` in ``space`` (PEP 0011 §1, "Reading"), or None."""

        entry = self.spaces.get(space)
        if entry is None:
            return None
        if entry.writer and self.host and entry.writer != self.host:
            return entry.path / "hosts" / entry.writer / "tracks" / f"{track}.md"
        return entry.path / "tracks" / f"{track}.md"


def vt_home(environ: os._Environ | dict = os.environ) -> Path:
    raw = environ.get("VT_HOME")
    return Path(raw).expanduser() if raw else Path.home() / ".vibetracks"


def read_host(path: Path | None = None) -> tuple[str | None, str | None]:
    """(host id, host name) from folder-sync's host.json; (None, None) when it is absent or not that format."""

    path = path or Path.home() / ".folder-sync" / "host.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, None
    if not isinstance(data, dict):
        return None, None
    host = data.get("id")
    name = data.get("name")
    return (host if isinstance(host, str) and HOST_ID.match(host) else None), (name if isinstance(name, str) else None)


def _read_toml(path: Path) -> dict:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise ConfigError(f"{path} could not be read: {error}") from error


def parse_space_flag(raw: str) -> Space:
    """``NAME=PATH`` (a ``--space`` flag) -> Space; the writer is this host (a flag names this machine's own spaces)."""

    name, sep, path = raw.partition("=")
    if not sep or not SPACE_ID.match(name) or not path:
        raise ConfigError(f"--space takes NAME=PATH with a space id as NAME, not {raw!r}")
    if name == RESERVED_SPACE:
        raise ConfigError(f"--space {raw!r}: {RESERVED_SPACE!r} is reserved (f/local/… is this machine's host-local "
                          "files); name the space something else")
    return Space(name=name, path=Path(path).expanduser().resolve())


def load(*, home: Path | None = None, bundle: str | None = None, spool: str | None = None,
         spaces: list[str] | None = None, person: str | None = None, host: str | None = None,
         host_json: Path | None = None, environ: os._Environ | dict = os.environ,
         home_space: str | None = None) -> ServeConfig:
    """The serve configuration from flags first, then the config file."""

    home = home or vt_home(environ)
    data = _read_toml(home / "config.toml")
    found_host, host_name = read_host(host_json)
    if host is not None and not HOST_ID.match(host):
        raise ConfigError(f"--host-id must be a host id (a lowercase UUID v4), not {host!r}")
    this_host = host or found_host
    chosen: dict[str, Space] = {}
    if spaces:
        for raw in spaces:
            entry = parse_space_flag(raw)
            chosen[entry.name] = Space(entry.name, entry.path, this_host)
    else:
        for name, entry in (data.get("spaces") or {}).items():
            if not isinstance(entry, dict) or not isinstance(entry.get("path"), str) or not SPACE_ID.match(str(name)):
                continue
            if name == RESERVED_SPACE:
                raise ConfigError(f"{home / 'config.toml'}: [spaces.{RESERVED_SPACE}] is a reserved name (f/local/… is "
                                  "this machine's host-local files); rename the space (vt check names it too)")
            writer = entry.get("writer") if isinstance(entry.get("writer"), str) else None
            chosen[name] = Space(name, Path(os.path.expanduser(entry["path"])).resolve(), writer)
    listed = data.get("repos") if isinstance(data.get("repos"), dict) else {}
    repos = {str(repo): os.path.expanduser(path) for repo, path in listed.items() if isinstance(path, str)}
    if home_space is not None and not SPACE_ID.match(home_space):
        raise ConfigError(f"--home-space must be a space id, not {home_space!r}")
    who = person if person is not None else data.get("person")
    if who is not None and (not isinstance(who, str) or not EMAIL.match(who)):
        raise ConfigError(f"the person must be an email, not {who!r}")
    feedback = data.get("feedback") if isinstance(data.get("feedback"), dict) else {}
    # WHY no folder under --space: those flags serve a chosen set of spaces, and each space's own feedback/ is read anyway
    folder = feedback.get("folder") if isinstance(feedback.get("folder"), str) and not spaces else None
    releases = data.get("releases") if isinstance(data.get("releases"), dict) else {}
    released = releases.get("folder") if isinstance(releases.get("folder"), str) and not spaces else None
    return ServeConfig(
        feedback_folder=Path(os.path.expanduser(folder)) if folder else None,
        releases_folder=Path(os.path.expanduser(released)) if released else None,
        vault_name=feedback.get("vault") if isinstance(feedback.get("vault"), str) else None,
        bundle=Path(bundle).expanduser().resolve() if bundle else home / "bundle",
        spool=Path(spool).expanduser().resolve() if spool else home / "spool",
        vt_home=home,
        spaces=chosen,
        person=who,
        host=this_host,
        host_name=host_name if this_host == found_host else None,
        # WHY it matters here: a share in the home space may name any space's tracks, elsewhere only its own (§4)
        home_space=home_space if home_space is not None else data.get("home") if isinstance(data.get("home"), str) else None,
        repos=repos,
    )
