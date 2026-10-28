"""``vt login`` · ``vt logout`` · ``vt sync``: built-in sync, like Obsidian Sync: sign in once and this machine's spaces
follow you. The engine is folder-sync, and so is the account: one identity across Vibe Tracks, Robot Parts and
folder-sync (folder-sync PEP 0003; Vibe Tracks PEP 0011b, amended 2026-10-27). Vibe Tracks keeps no sign-in of its own
and never mints or holds a storage key.

    vt login [--server URL] [--json]   sign this machine in: ``folder-sync login --server <server>`` (a code you approve
                                       in a browser), the owner check, then the first sync pass
    vt logout [--json]                 ``folder-sync logout``, and syncing stops
    vt sync [--json]                   account, engine, each space's last round, the view online, the one status line
    vt sync now [--json]               one sync pass now
    vt sync engine [--install] [--from URL] [--json]   where folder-sync is; ``--install`` fetches the pinned one

**One session per machine, no long-lived key, and none of it vt's.** ``folder-sync login`` runs the device grant (RFC
8628) against the accounts Worker mounted at ``<server>/fs/`` and keeps the machine's session in
``~/.folder-sync/account.json`` (0600). Then folder-sync is its own credential process: before a round it runs
``folder-sync credentials --account <user id>@<server>``, which trades the session for R2 keys that last minutes and
open one prefix, ``users/<user id>/``. vt sets no ``FOLDER_SYNC_CREDENTIAL_PROCESS`` and passes no key, and removes any
from the environment it hands the engine. WHY folder-sync's process and not a variable naming it: the argv it builds for
itself names the sign-in, so keys cached for one person are never handed to another (PEP 0003 §3.5, review r1 #1).

**vt reads folder-sync's account.json for who is signed in, never to use its token**: the token is read only to cut it
out of anything shown and to check that it never reaches the online copy (core/online.py).

**Whose spaces these are (the owner check).** ``sync-owner.json`` records the user id this computer account's spaces
sync to, at the first sign-in, and survives ``vt logout``. A pass signed in as anyone else syncs nothing and says why,
and ``vt login`` as someone else signs that new session out again. WHY: folder-sync keeps one state per folder, and the
prefix comes from the credentials; a second person signing in on the same computer account would otherwise copy the
first person's folders into their own prefix. folder-sync refuses that too (a folder keeps the root it was first synced
under); this refuses it before any file moves, and says why.

**The pass** (:func:`tick`, the ``vt service`` seam, ``vt tick`` and ``vt serve``'s tick) writes ``sync.json``, the
document the page reads (``vt serve``'s ``/sync.json``): ``signed_out``, ``offline``, ``syncing`` or ``synced``. A space
with no ``.folder-sync.toml`` is set up first (``folder-sync init``). Exit 4 from folder-sync means signed out (sync
stops until a new sign-in), 75 means another round holds the folder (counted as syncing), anything else is a failure
shown as ``offline`` with its first line. Files are written whole (temp file, then ``os.replace``). On the machine that
writes the home space the pass also puts the person's own view online (core/online.py).
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import http.client
import json
import os
import platform
import queue
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from . import config as cfg
from . import online
from . import space as spaces_mod

UTC = timezone.utc
DEFAULT_SERVER = "https://vibetracks.dev"
TIMEOUT_S = 30
ENGINE_MAX_BYTES = 256 * 1024 * 1024

#: folder-sync's sign-in, ``~/.folder-sync/account.json`` (folder-sync PEP 0003 §3.5): server, token, user
FS_ACCOUNT_SCHEMA = "folder-sync-account/1"
OWNER = "sync-owner.json"
OWNER_SCHEMA = "vt-sync-owner/1"
AUTH = "sync-auth.json"
AUTH_SCHEMA = "vt-sync-auth/1"
STATUS = "sync.json"
STATUS_SCHEMA = "vt-sync-status/1"

#: folder-sync's exit codes (contract §3)
EXIT_SIGNED_OUT = 4
EXIT_BUSY = 75

ROUND_TIMEOUT_S = 15 * 60
INIT_TIMEOUT_S = 120
SMALL_TIMEOUT_S = 30
#: how long ``folder-sync login`` may wait for the approval (its code lasts 15 minutes)
LOGIN_TIMEOUT_S = 16 * 60
ERROR_CHARS = 160

#: The pinned engine: version and one SHA-256 per os-arch (contract §8). Patched by tests.
PINS_PATH = Path(__file__).resolve().parents[1] / "sync_engine.json"
DEFAULT_ENGINE_BASE = "https://vibetracks.dev/dl"
UNSET_VERSION = "0.0.0-unset"
HEX64 = re.compile(r"^[0-9a-f]{64}$")

SIGNED_OUT_TEXT = "Sign in to sync"
NO_ENGINE_TEXT = "Not syncing: the sync engine is not installed (vt sync engine --install)"
REFUSED_TEXT = ("This computer account's spaces sync to {email}. To use Vibe Tracks as another person, use your own "
                "computer account.")
SIGNED_OUT_ROUND = "this machine is signed out (signed out or revoked): run vt login"

#: Seams a test replaces: how long to wait between polls, and the clock.
_sleep: Callable[[float], None] = time.sleep


def _now() -> datetime:
    return datetime.now(UTC)


class SyncError(Exception):
    """Something sync can't do; the message says why and what to run."""


class OwnerRefused(SyncError):
    """The sign-in was by another person than this computer account's spaces belong to."""


class AlreadySignedIn(SyncError):
    """``act/signin`` on a machine that is signed in (vt serve answers 409)."""


# ---------------------------------------------------------------- where things live


def home() -> Path:
    return cfg.local_dir()


def account_path() -> Path:
    """folder-sync's sign-in: ``~/.folder-sync/account.json``, beside its host.json (folder-sync writes it, never vt)."""

    return cfg.host_file().parent / "account.json"


def owner_path() -> Path:
    return home() / OWNER


def auth_path() -> Path:
    return home() / AUTH


def status_path() -> Path:
    return home() / STATUS


def engine_name() -> str:
    return "folder-sync.exe" if os.name == "nt" else "folder-sync"


def installed_engine() -> Path:
    return home() / "bin" / engine_name()


def stamp(when: datetime) -> str:
    return when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_stamp(text: Any) -> datetime | None:
    if not isinstance(text, str):
        return None
    try:
        when = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=UTC)


def hhmm(when: datetime | str | None) -> str | None:
    """A time as the person's clock reads it (``12:04``), or None."""

    if isinstance(when, str):
        when = parse_stamp(when)
    return when.astimezone().strftime("%H:%M") if when else None


# ---------------------------------------------------------------- files


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_json(path: Path, data: Any, mode: int = 0o644) -> None:
    """The whole file or nothing: a temp file in the same folder, then ``os.replace``.

    WHY ``mkstemp``: it creates the file 0600 with a name nobody else holds, so a secret (``mode`` 0600) is never
    readable by anyone else, not for a moment, and a writer in vt serve's thread never trips over the service's."""

    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    try:
        if hasattr(os, "fchmod"):
            os.fchmod(fd, mode)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def read_account() -> dict[str, Any] | None:
    """folder-sync's ``account.json`` (``folder-sync-account/1``), or None. WHY read here at all: to name who is signed in
    (the status line, the owner check); the token in it is never sent anywhere by vt."""

    data = read_json(account_path())
    user = data.get("user") if isinstance(data, dict) else None
    if (isinstance(data, dict) and data.get("schema") == FS_ACCOUNT_SCHEMA and isinstance(data.get("token"), str)
            and data["token"] and isinstance(data.get("server"), str) and isinstance(user, dict)
            and isinstance(user.get("id"), str) and user["id"]):
        return data
    return None


def read_owner() -> dict[str, Any] | None:
    data = read_json(owner_path())
    return data if isinstance(data, dict) and data.get("schema") == OWNER_SCHEMA and data.get("user_id") else None


def read_auth() -> dict[str, Any] | None:
    data = read_json(auth_path())
    return data if isinstance(data, dict) and data.get("schema") == AUTH_SCHEMA else None


def write_auth(state: str, why: str | None = None, **extra: Any) -> None:
    doc: dict[str, Any] = {"schema": AUTH_SCHEMA, "state": state, "at": stamp(_now())}
    for key, value in extra.items():
        if value is not None:
            doc[key] = value
    if why:
        doc["why"] = why[:ERROR_CHARS * 2]
    write_json(auth_path(), doc)


def signed_in() -> bool:
    """Whether this machine has a live sign-in: folder-sync's account.json, and no "signed out" word from vt since it was
    made (a round that exited 4, or ``vt logout``). WHY the times: a sign-in made later (``vt login``, or ``folder-sync
    login`` run by hand) replaces account.json, and it wins over the older word."""

    account = read_account()
    if account is None:
        return False
    auth = read_auth() or {}
    if auth.get("state") != "signed_out":
        return True
    since = parse_stamp(account.get("signed_in_at"))
    word = parse_stamp(auth.get("at"))
    return since is not None and (word is None or since > word)


# ---------------------------------------------------------------- the server

_SERVER = re.compile(r"^(https://[A-Za-z0-9.-]+(?::\d{1,5})?|http://(?:localhost|127\.0\.0\.1|\[::1\])(?::\d{1,5})?)$")


def default_server() -> str:
    return os.environ.get("VT_SERVER") or DEFAULT_SERVER


def check_server(url: str) -> str:
    """The server's origin, or SyncError. WHY https (loopback excepted): the bearer token goes to this host."""

    text = (url or "").strip().rstrip("/")
    if not _SERVER.match(text):
        raise SyncError(f"{url!r} is not a Vibe Tracks server: https://<host>, or http://127.0.0.1:<port> for a "
                        "development server")
    return text


def user_agent() -> str:
    """``vibetracks/<version> (<host name>; <os>)``, on every request vt makes to the server. WHY: Better Auth stores
    the device-token request's User-Agent on the session it creates, so the account page can name each machine; and
    vibetracks.dev's Cloudflare zone answers Python-urllib's default User-Agent with 403 (measured 2026-10-25)."""

    from .. import __version__  # noqa: PLC0415

    try:
        name = cfg.load_host()["name"]
    except cfg.ConfigError:
        name = ""
    name = name or socket.gethostname() or "host"
    name = re.sub(r"[^A-Za-z0-9._ -]", "?", name)[:64]    # a header is latin-1 and one line
    return f"vibetracks/{__version__} ({name}; {platform.system().lower() or sys.platform})"


def _json(raw: bytes) -> Any:
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None


def _scrub(text: str) -> str:
    """No secret in anything shown: the session token, if it ever came back in a message, is cut out."""

    account = read_account()
    return text.replace(account["token"], "…") if account else text


# ---------------------------------------------------------------- sync.json: what the page and `vt sync` read


_STATUS_LOCK = threading.Lock()


def _base_status() -> dict[str, Any]:
    return {"schema": STATUS_SCHEMA, "state": "signed_out", "text": SIGNED_OUT_TEXT, "updated": stamp(_now()),
            "user": None, "last_synced": None, "spaces": {}, "login": None}


def _user_email() -> str | None:
    account = read_account()
    email = account["user"].get("email") if account else None
    return email if isinstance(email, str) else None


def write_status(**changes: Any) -> dict[str, Any]:
    """Read ``sync.json``, change the given keys, write it whole. ``login`` (the sign-in thread's) and ``last_synced``
    survive a pass that doesn't set them."""

    with _STATUS_LOCK:
        doc = read_json(status_path())
        doc = dict(doc) if isinstance(doc, dict) and doc.get("schema") == STATUS_SCHEMA else _base_status()
        doc.update(changes)
        doc["updated"] = stamp(_now())
        write_json(status_path(), doc)
        return doc


def status() -> dict[str, Any]:
    """The ``sync.json`` document (never the token): what ``vt serve`` answers at ``/sync.json``."""

    doc = read_json(status_path())
    if not (isinstance(doc, dict) and doc.get("schema") == STATUS_SCHEMA):
        doc = _base_status()
        if signed_in():
            doc.update(state="syncing", text="Syncing…", user=_user_email())
    elif not signed_in() and doc.get("state") != "signed_out":
        # sync.json is the last pass's word; a logout or a revocation since then wins
        doc = {**doc, "state": "signed_out", "text": SIGNED_OUT_TEXT}
    login = doc.get("login")
    if isinstance(login, dict) and login.get("state") == "waiting":
        expires = parse_stamp(login.get("expires"))
        if expires is not None and expires < _now():
            # WHY here: the process that was waiting may be gone; a stale "waiting" would show an approve link forever
            doc = {**doc, "login": {**login, "state": "failed", "why": "the sign-in code expired: sign in again"}}
    return doc


# ---------------------------------------------------------------- the device flow (RFC 8628)


#: ``folder-sync login``'s first line: "To sign this machine in, open <link> and approve the code <code> (it expires in
#: <n> min)." (folder-sync cmd/folder-sync/accounts.go, loginDevice)
LOGIN_LINE = re.compile(r"open (https?://\S+) and approve the code (\S+) \(it expires in (\d+) min\)")


def owner_problem(account: dict[str, Any] | None) -> str | None:
    """Why this sign-in may not sync this computer account's spaces (the owner check), or None."""

    owner = read_owner()
    if account is None or owner is None or owner.get("user_id") == account["user"]["id"]:
        return None
    return REFUSED_TEXT.format(email=owner.get("email") or "another person")


def adopt_sign_in(account: dict[str, Any]) -> None:
    """The first sign-in names this computer account's owner (``sync-owner.json``), and config.toml's person when it has
    none. Called by ``vt login``, the page's Sign in, and a pass that finds a sign-in made with ``folder-sync login``."""

    user = account["user"]
    email = user.get("email") if isinstance(user.get("email"), str) else None
    owner = read_owner()
    if owner is None or owner.get("email") != email:
        write_json(owner_path(), {"schema": OWNER_SCHEMA, "user_id": user["id"], "email": email,
                                  "since": (owner or {}).get("since") or stamp(_now())}, 0o600)
    if (read_auth() or {}).get("state") != "ok":
        write_auth("ok")
    try:
        config = cfg.read_config()
        if config.person is None and email:
            config.data["person"] = email
            cfg.write_config(config)
    except (cfg.ConfigError, OSError):
        pass    # a config.toml that can't be read is vt doctor's to report, not a reason to fail a sign-in


class Login:
    """One ``folder-sync login --server <server>`` running: the code and link it prints, then its exit. WHY a process
    and not a device flow of vt's own: the sign-in is folder-sync's (PEP 0003), so its account.json, its cached keys and
    its own credential process stay one consistent thing."""

    def __init__(self, server: str) -> None:
        self.server = check_server(server)
        engine = ensure_engine()
        self.engine = engine
        self.process = subprocess.Popen([str(engine), "login", "--server", self.server], stdin=subprocess.DEVNULL,
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                                        errors="replace", env=engine_env())
        self.lines: queue.Queue[str | None] = queue.Queue()
        self.errors: list[str] = []
        self.link: dict[str, Any] | None = None
        self.started = time.monotonic()
        threading.Thread(target=self._pump, args=(self.process.stdout, True), daemon=True).start()
        threading.Thread(target=self._pump, args=(self.process.stderr, False), daemon=True).start()

    def _pump(self, stream: Any, out: bool) -> None:
        for line in stream:
            if out:
                self.lines.put(line)
            else:
                self.errors.append(line.rstrip())
        if out:
            self.lines.put(None)

    def code(self, timeout: float = 60) -> dict[str, Any]:
        """The code and link once folder-sync prints them: ``{user_code, url, expires_in}``. SyncError when it ends
        first (it says why)."""

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                line = self.lines.get(timeout=0.2)
            except queue.Empty:
                continue
            if line is None:
                break
            match = LOGIN_LINE.search(line)
            if match:
                self.link = {"user_code": match.group(2), "url": match.group(1),
                             "expires_in": int(match.group(3)) * 60}
                return self.link
        self.stop()
        self.process.wait(timeout=10)
        raise SyncError(self.why() or "folder-sync login printed no code")

    def wait(self, timeout: float = LOGIN_TIMEOUT_S) -> int:
        try:
            return self.process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.stop()
            return 1

    def why(self) -> str:
        time.sleep(0.05)        # the stderr pump's last line
        lines = [line for line in self.errors if line.strip()]
        return _scrub(lines[-1])[:ERROR_CHARS * 2] if lines else ""

    def stop(self) -> None:
        with contextlib.suppress(OSError):
            self.process.kill()

    def line(self) -> str:
        link = self.link or {}
        minutes = max(1, -(-int(link.get("expires_in") or 900) // 60))
        return (f"Sign in to sync: open {link.get('url')} and approve the code {link.get('user_code')} (it expires in "
                f"{minutes} min).")


def ensure_engine() -> Path:
    """The engine a sign-in runs: the one ``$VT_FOLDER_SYNC`` names, else the pinned one, installed now (checked against
    its SHA-256) when the engine vt would run is missing or not the pinned build. WHY at sign-in: folder-sync's own
    ``login`` signs a machine in (PEP 0003), and an engine older than the pin has none, so a person who runs ``vt
    login`` (or presses Sign in) never has to run ``vt sync engine --install`` first."""

    if os.environ.get("VT_FOLDER_SYNC"):
        named = engine_path()
        if named is None:
            raise SyncError("$VT_FOLDER_SYNC names no engine file")
        return named
    found = engine_path()
    if pinned() is None:
        if found is None:
            raise SyncError("the sync engine is not installed: vt sync engine --install")
        return found
    try:
        install_engine()                # nothing is downloaded when the installed engine already matches the pin
    except SyncError as error:
        raise SyncError(f"the pinned sync engine could not be installed ({error}): vt sync engine --install") from error
    return installed_engine()


def _logout_engine() -> bool:
    """``folder-sync logout``: the session ends on the server and account.json goes. Best effort: False on failure."""

    engine = engine_path()
    if engine is None:
        return False
    return _run([str(engine), "logout"], engine_env(), SMALL_TIMEOUT_S).returncode == 0


# ---------------------------------------------------------------- the engine


def platform_key() -> str | None:
    system = {"linux": "linux", "darwin": "darwin", "windows": "windows"}.get(platform.system().lower())
    arch = {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine().lower())
    return f"{system}-{arch}" if system and arch else None


def engine_path() -> Path | None:
    """The engine to run: ``$VT_FOLDER_SYNC``, else ``<vt home>/bin/folder-sync``, else ``folder-sync`` on PATH (contract
    §8). WHY the variable first and alone: a person or test that names an engine means that one; a missing file is
    "no engine", never a quiet fall back to another."""

    named = os.environ.get("VT_FOLDER_SYNC")
    if named:
        path = Path(named).expanduser()
        return path if path.is_file() else None
    own = installed_engine()
    if own.is_file():
        return own
    found = shutil.which("folder-sync")
    return Path(found) if found else None


def _run(argv: list[str], env: dict[str, str] | None = None, timeout: float = SMALL_TIMEOUT_S) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(argv, env=env, capture_output=True, text=True, errors="replace", timeout=timeout,
                              stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(argv, 1, "", f"timed out after {timeout:.0f} s")
    except OSError as error:
        return subprocess.CompletedProcess(argv, 1, "", str(error))


def engine_version(path: Path) -> str | None:
    done = _run([str(path), "version"], timeout=15)
    first = (done.stdout.strip().splitlines() or [""])[0]
    return first[:160] if done.returncode == 0 and first else None


def pins() -> dict[str, Any]:
    data = read_json(PINS_PATH)
    return data if isinstance(data, dict) else {}


def pinned() -> tuple[str, str, str] | None:
    """``(version, os-arch, sha256)`` for this machine, or None when no engine is pinned for it."""

    data, key = pins(), platform_key()
    version = data.get("version")
    sha = (data.get("files") or {}).get(key) if key and isinstance(data.get("files"), dict) else None
    if not (isinstance(version, str) and version and version != UNSET_VERSION and isinstance(sha, str)
            and HEX64.match(sha)):
        return None
    return version, str(key), sha


def _base(url: str | None) -> str:
    """Where the engine is downloaded from: an origin check_server accepts, plus an optional path (``…/dl``)."""

    text = (url or os.environ.get("VT_ENGINE_BASE") or DEFAULT_ENGINE_BASE).strip().rstrip("/")
    parts = urllib.parse.urlsplit(text)
    segments = parts.path.split("/")[1:] if parts.path else []
    if (parts.query or parts.fragment or not re.match(r"^(/[A-Za-z0-9._-]+)*$", parts.path)
            or any(segment in (".", "..") for segment in segments)):
        raise SyncError(f"{text!r} is not a download address: https://<host>[/<path>]")
    return check_server(f"{parts.scheme}://{parts.netloc}") + parts.path


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def install_engine(source: str | None = None) -> dict[str, Any]:
    """Download the pinned engine (contract §8). Nothing is replaced unless its SHA-256 matches the pin."""

    found = pinned()
    if found is None:
        key = platform_key() or f"{platform.system().lower()}-{platform.machine().lower()}"
        raise SyncError(f"no sync engine is pinned for {key} in this vt ({PINS_PATH.name} version "
                        f"{pins().get('version') or '?'}): update vt, or point $VT_FOLDER_SYNC at a folder-sync you built")
    version, key, sha = found
    target = installed_engine()
    if target.is_file() and sha256_of(target) == sha:
        return {"path": str(target), "version": version, "sha256": sha, "installed": False}
    base = _base(source)
    url = f"{base}/folder-sync/{version}/{key}/{engine_name()}"
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(target.parent), prefix=".folder-sync-", suffix=".part")
    try:
        digest = hashlib.sha256()
        size = 0
        request = urllib.request.Request(url, headers={"User-Agent": user_agent()})
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_S) as answer, os.fdopen(fd, "wb") as out:  # noqa: S310
                for chunk in iter(lambda: answer.read(1 << 20), b""):
                    size += len(chunk)
                    if size > ENGINE_MAX_BYTES:
                        raise SyncError(f"{url} is larger than {ENGINE_MAX_BYTES >> 20} MB: not an engine")
                    digest.update(chunk)
                    out.write(chunk)
        except urllib.error.HTTPError as error:
            raise SyncError(f"{url} answered {error.code}") from error
        except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as error:
            raise SyncError(f"{url} could not be read ({getattr(error, 'reason', error)})") from error
        if digest.hexdigest() != sha:
            raise SyncError(f"the engine downloaded from {url} does not match the pinned SHA-256 (got "
                            f"{digest.hexdigest()[:12]}…, pinned {sha[:12]}…): refused, nothing was replaced")
        os.chmod(tmp, 0o755)
        os.replace(tmp, target)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
    return {"path": str(target), "version": version, "sha256": sha, "installed": True}


# ---------------------------------------------------------------- what the engine is told


#: What vt never hands the engine: a credential process of anyone's or a bucket key. WHY: folder-sync then signs every
#: round with this machine's own sign-in (its account.json), the one identity (PEP 0003 §3.5).
ENGINE_DROPS = ("FOLDER_SYNC_CREDENTIAL_PROCESS", "FOLDER_SYNC_ACCESS_KEY_ID", "FOLDER_SYNC_SECRET_ACCESS_KEY",
                "FOLDER_SYNC_SESSION_TOKEN", "FOLDER_SYNC_ACCOUNT_ID", "FOLDER_SYNC_ENDPOINT")


def engine_env() -> dict[str, str]:
    env = dict(os.environ)
    for name in ENGINE_DROPS:
        env.pop(name, None)
    return env


# ---------------------------------------------------------------- the pass (contract §7)

_PASS_LOCK = threading.Lock()
PASS_LOCK_FILE = "sync.lock"


@contextlib.contextmanager
def _pass_lock_held() -> Any:
    """One sync pass at a time for this vt home, across processes: an OS lock on an open handle of ``sync.lock``
    (``flock``, or ``msvcrt.locking`` on Windows; released by the kernel if the process dies, like ``ingest.lock``).
    Yields False, holding nothing, when another process is in a pass.

    WHY across processes: the installer starts ``vt service`` before ``vt login``, and ``vt serve``'s tick runs too, so
    two processes would otherwise run a new machine's first pass together: the same ``folder-sync init`` and first
    downloads twice, and two read-modify-writes of ``config.toml`` (joining spaces, pinning writers) racing."""

    folder = home()
    folder.mkdir(parents=True, exist_ok=True)
    handle = open(folder / PASS_LOCK_FILE, "a+", encoding="utf-8")
    locked = False
    try:
        try:
            if os.name == "nt":
                import msvcrt  # noqa: PLC0415

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl  # noqa: PLC0415

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            locked = True
        except OSError:
            pass
        yield locked
    finally:
        if locked:
            with contextlib.suppress(OSError):
                if os.name == "nt":
                    import msvcrt  # noqa: PLC0415

                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl  # noqa: PLC0415

                    fcntl.flock(handle, fcntl.LOCK_UN)
        handle.close()


def _last_line(text: str) -> str:
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    return lines[-1] if lines else ""


def _json_doc(stdout: str) -> Any:
    """The JSON document an engine command printed: all of stdout, else from its first line that opens one. WHY: an
    engine older than the pinned one printed rclone's install line on stdout before ``projects --json``'s document."""

    doc = _json(stdout.encode("utf-8"))
    if doc is not None:
        return doc
    lines = stdout.splitlines()
    first = next((i for i, line in enumerate(lines) if line.lstrip().startswith("{")), None)
    return _json("\n".join(lines[first:]).encode("utf-8")) if first is not None else None


def _projects(engine: Path, env: dict[str, str]) -> list[dict[str, Any]]:
    done = _run([str(engine), "status", "--json"], env, SMALL_TIMEOUT_S)
    doc = _json_doc(done.stdout) if done.returncode == 0 else None
    projects = doc.get("projects") if isinstance(doc, dict) else None
    return [p for p in projects if isinstance(p, dict)] if isinstance(projects, list) else []


def _same_folder(a: Any, b: Path) -> bool:
    return isinstance(a, str) and os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def _row(ok: bool | None, error: str | None = None, last: dict[str, Any] | None = None) -> dict[str, Any]:
    last = last or {}
    peers = last.get("peers")
    return {"ok": ok, "last_round": last.get("round_finished") or last.get("last_round"), "error": error or None,
            "uploaded": last.get("uploaded"), "fetched": last.get("fetched"),
            "peers": len(peers) if isinstance(peers, list) else peers}


# ---------------------------------------------------------------- a second machine joins the person's spaces

#: How often a pass asks which spaces the account holds (one LIST); ``vt sync now`` and a sign-in ask at once.
SPACES_EVERY_S = 300


def _account_spaces(engine: Path, env: dict[str, str]) -> tuple[list[str] | None, int]:
    """The spaces this person's machines sync (folder-sync ``projects`` under the account root): ``(names, exit)``."""

    # WHY INIT_TIMEOUT_S: on a new machine this is folder-sync's first command, so it downloads rclone first
    done = _run([str(engine), "projects", "--json"], env, INIT_TIMEOUT_S)
    doc = _json_doc(done.stdout) if done.returncode == 0 else None
    names = doc.get("projects") if isinstance(doc, dict) else None
    if not isinstance(names, list):
        return None, done.returncode or 1
    return [n for n in names if isinstance(n, str) and cfg.space_name_problem(n) is None], 0


def _own_notes(root: Path) -> bool:
    try:
        return any((root / "tracks").glob("*.md"))
    except OSError:
        return False


def _init_stub(root: Path, me: str | None) -> bool:
    """Whether ``space.yaml`` is the stub ``vt init`` writes on a new machine: its keys only, this machine alone."""

    data = spaces_mod._space_yaml(root / "space.yaml")
    return (isinstance(data, dict) and me is not None and data.get("owner_hosts") == [me]
            and set(data) <= {"schema", "name", "owner", "owner_hosts"})


def join_account_spaces(config: cfg.Config, names: list[str], me: str | None) -> list[str]:
    """This machine takes part in every space the account already holds (PEP 0011b).

    - A space it does not have is added at ``~/vt/<name>``, with no writer pinned yet: the first round brings the
      other machines' copies, and :func:`follow_writers` pins the one that writes it.
    - A space of the same name this machine only just made (``vt init``: no note of its own, and the stub space.yaml) is
      unpinned the same way, and the stub is moved to ``<vt home>/replaced/`` (never deleted).

    WHY: ``vt init`` on a second machine makes itself the writer of an empty ``home``; without this the person would
    see none of their tracks there until they ran ``vt space join`` by hand: thinking about sync."""

    notes: list[str] = []
    changed = False
    for name in names:
        entry = config.spaces.get(name)
        if entry is None:
            path = Path.home() / "vt" / name
            try:
                busy = path.exists() and any(path.iterdir())
            except OSError:
                busy = True
            if busy:
                notes.append(f"{name}: {path} already holds files and is not a space here; not joined")
                continue
            path.mkdir(parents=True, exist_ok=True)
            config.set_space(name, path, None)
            changed = True
            notes.append(f"joined {name} ({path})")
        elif entry.writer == me and not _own_notes(entry.path) and _init_stub(entry.path, me):
            aside = home() / "replaced" / f"{name}-space.yaml.{_now().strftime('%Y%m%dT%H%M%SZ')}"
            aside.parent.mkdir(parents=True, exist_ok=True)
            os.replace(entry.path / "space.yaml", aside)
            config.data["spaces"][name].pop("writer", None)
            changed = True
            notes.append(f"{name}: another of your machines has it; this machine follows that one")
    if changed:
        cfg.write_config(config)
    return notes


def follow_writers(config: cfg.Config) -> list[str]:
    """Pin the writer of each space that has none: the one other machine whose copy holds ``space.yaml`` and notes.
    Two such machines are left to the person (``vt space set-writer``), and said."""

    notes: list[str] = []
    changed = False
    for name, entry in sorted(config.spaces.items()):
        if entry.writer is not None:
            continue
        try:
            peers = sorted(p for p in (entry.path / "hosts").iterdir() if p.is_dir() and cfg.HOST_ID.match(p.name))
        except OSError:
            peers = []
        writers = [p.name for p in peers if (p / "space.yaml").is_file() and _own_notes(p)]
        if len(writers) == 1:
            config.set_space(name, entry.path, writers[0])
            changed = True
            notes.append(f"{name}: follows {writers[0]}")
        elif len(writers) > 1:
            notes.append(f"{name}: {len(writers)} of your machines write it; pick one with vt space set-writer "
                         f"<machine> --space {name}")
    if changed:
        cfg.write_config(config)
    return notes


# ---------------------------------------------------------------- the owner's view online (core/online.py)


def _online_round(config: cfg.Config, now: datetime, engine: Path, env: dict[str, str],
                  previous: dict[str, Any]) -> tuple[dict[str, Any] | None, int | None]:
    """Put the person's own view online when this machine writes their home space (PEP 0011b, 2026-10-27): a new copy
    of the owner bundle at most once a minute (core/online.py: built, scanned, written into ``<vt home>/online``), then
    one folder-sync round of that folder as the project ``vibetracks`` (the copy in its ``bundle/``). Returns ``(the online row of sync.json, the
    round's exit code or None when no round ran)``; the row is None when this machine does not put the view online.

    WHY in the sync pass: "It updates whenever sync pushes" (the brief, 2026-10-27); the copy goes to the same prefix
    with the same short-lived keys as the spaces, after them, so every file its refs name is already there."""

    me = cfg.this_host_or_none()
    if not online.pushes(config, me):
        return None, None
    was = previous.get("online") if isinstance(previous.get("online"), dict) else {}
    target = online.folder()
    row: dict[str, Any] = {"project": online.PROJECT, "ok": was.get("ok"), "error": was.get("error"),
                           "checked": was.get("checked"), "last_round": was.get("last_round"), "as_of": was.get("as_of")}
    bundle = online.bundle_dir(config)
    if not (bundle / "bundle.json").is_file():
        row.update(ok=None, error=None, why="no owner bundle yet (vt state writes it)")
        return row, None
    row.pop("why", None)
    checked = parse_stamp(was.get("checked"))
    changed = False
    if checked is None or now - checked >= online.EVERY or not (online.copy_dir() / "bundle.json").is_file():
        account = read_account()
        try:
            name = cfg.load_host().get("name") or ""
        except cfg.ConfigError:
            name = ""
        copy = online.build(bundle, me, name or me[:8], account["token"] if account else None)
        row["checked"] = stamp(now)
        if copy.findings:
            row.update(ok=False, error=_scrub(online.say(copy.findings))[:ERROR_CHARS * 2])
            return row, None
        done = online.write(copy, online.copy_dir())
        changed = bool(done["written"] or done["removed"])
        shown = _json(copy.files["bundle.json"])
        row["as_of"] = shown.get("generated_at") if isinstance(shown, dict) else None
    if not changed and row["ok"] is True:
        return row, None                # nothing new since the last round that went through
    if not (target / ".folder-sync.toml").is_file():
        done = _run([str(engine), "init", "--project", online.PROJECT, "--dir", str(target)], env, INIT_TIMEOUT_S)
        if done.returncode:
            row.update(ok=False, error=_scrub(_last_line(done.stderr) or f"folder-sync init exited {done.returncode}"))
            return row, done.returncode
    done = _run([str(engine), "sync", "--once", "--dir", str(target)], env, ROUND_TIMEOUT_S)
    if done.returncode == 0:
        row.update(ok=True, error=None, last_round=stamp(now))
    elif done.returncode == EXIT_BUSY:
        row.update(ok=None)
    else:
        row.update(ok=False, error=_scrub(_last_line(done.stderr) or f"folder-sync exited {done.returncode}"))
    return row, done.returncode


def tick(*, config: cfg.Config, now: datetime, discover: bool = False) -> dict[str, Any]:
    """One sync pass: the ``vt service`` seam (``tick(*, config, now)``). Never raises for a sync that can't happen; it
    says so in ``sync.json``. A pass already running in this process answers ``syncing`` and does nothing.

    ``discover`` (``vt sync now``, the first pass after a sign-in) asks folder-sync to look for new machines this round.
    WHY: it otherwise looks every 5 minutes (its cost model); a person who just set up a second machine and asks to
    sync now expects to see it."""

    if not _PASS_LOCK.acquire(blocking=False):
        return {"state": "syncing", "text": "Syncing…", "busy": True}
    try:
        with _pass_lock_held() as held:
            if not held:
                # another process (vt service, vt serve, a sign-in) is in a pass: it writes sync.json when done
                return {"state": "syncing", "text": "Syncing…", "busy": True}
            return _pass(config, now, discover)
    finally:
        _PASS_LOCK.release()


def _pass(config: cfg.Config, now: datetime, discover: bool = False) -> dict[str, Any]:
    account = read_account()
    if account is None or not signed_in():
        return write_status(state="signed_out", text=SIGNED_OUT_TEXT, user=_user_email())
    refused = owner_problem(account)
    if refused:
        # nothing moves: another person's sign-in must never copy this computer account's folders into their prefix
        return write_status(state="signed_out", text=refused, user=_user_email())
    if read_owner() is None:
        adopt_sign_in(account)          # signed in with `folder-sync login` itself: the first sign-in names the owner
    user = _user_email()
    engine = engine_path()
    if engine is None:
        return write_status(state="offline", text=NO_ENGINE_TEXT, user=user)
    env = engine_env()
    previous = status()
    write_status(state="syncing", text="Syncing…", user=user)
    rows: dict[str, dict[str, Any]] = {}
    ran: dict[str, Path] = {}
    signed_out = busy = False
    problems: list[str] = []
    notes: list[str] = []
    me = cfg.this_host_or_none()
    checked = parse_stamp(previous.get("spaces_checked"))
    if discover or checked is None or (now - checked).total_seconds() >= SPACES_EVERY_S:
        names, code = _account_spaces(engine, env)
        if names is not None:
            notes += join_account_spaces(config, names, me)
            config = cfg.read_config()
            write_status(spaces_checked=stamp(now))
        signed_out = code == EXIT_SIGNED_OUT
    for name, entry in sorted(config.spaces.items()):
        folder = entry.path
        if not folder.is_dir():
            continue
        if not (folder / ".folder-sync.toml").is_file():
            # WHY no --bucket: the credentials name the one bucket they open, and folder-sync init takes that one, so a
            # first sign-in never writes a guessed bucket into the folder (the server's SYNC_BUCKET decides)
            done = _run([str(engine), "init", "--project", name, "--dir", str(folder)], env, INIT_TIMEOUT_S)
            if done.returncode:
                signed_out = signed_out or done.returncode == EXIT_SIGNED_OUT
                message = _scrub(_last_line(done.stderr) or f"folder-sync init exited {done.returncode}")
                rows[name] = _row(False, message)
                if done.returncode != EXIT_SIGNED_OUT:
                    problems.append(message)
                continue
        done = _run([str(engine), "sync", "--once", *(["--discover"] if discover else []), "--dir", str(folder)], env,
                    ROUND_TIMEOUT_S)
        ran[name] = folder
        if done.returncode == 0:
            rows[name] = _row(True)
        elif done.returncode == EXIT_BUSY:
            busy = True
            rows[name] = _row(None)
        elif done.returncode == EXIT_SIGNED_OUT:
            signed_out = True
            rows[name] = _row(False, _scrub(_last_line(done.stderr)) or SIGNED_OUT_TEXT)
        else:
            message = _scrub(_last_line(done.stderr) or f"folder-sync exited {done.returncode}")
            rows[name] = _row(False, message)
            problems.append(message)
    online_row, online_exit = (None, None) if signed_out else _online_round(config, now, engine, env, previous)
    if online_exit == EXIT_SIGNED_OUT:
        signed_out = True
    elif online_exit == EXIT_BUSY:
        busy = True
    elif online_exit and online_row and online_row.get("error"):
        problems.append(online_row["error"])
    write_status(online=online_row)
    if ran:
        reported = _projects(engine, env)
        for name, folder in ran.items():
            last = next((p.get("last") for p in reported if _same_folder(p.get("folder"), folder)
                         and isinstance(p.get("last"), dict)), None) \
                or next((p.get("last") for p in reported if p.get("project") == name
                         and isinstance(p.get("last"), dict)), None)
            if last is None:
                continue
            row = rows[name]
            if row["ok"] is True and last.get("ok") is False:
                row["ok"] = False
                row["error"] = _scrub(str(last.get("error") or "the last round failed"))
                problems.append(row["error"])
            rows[name] = {**_row(row["ok"], row["error"], last)}
        # the copies this round brought name the writer of any space this machine joined
        notes += follow_writers(cfg.read_config())
    if notes:
        write_status(notes=notes[-10:])
    if signed_out:
        if (read_auth() or {}).get("state") != "signed_out":
            write_auth("signed_out", SIGNED_OUT_ROUND)
        return write_status(state="signed_out", text=SIGNED_OUT_TEXT, user=user, spaces=rows)
    last_synced = previous.get("last_synced")
    if problems:
        shown = hhmm(last_synced) or "never"
        return write_status(state="offline", text=f"Offline · last synced {shown} · {problems[0][:ERROR_CHARS]}",
                            user=user, spaces=rows, last_synced=last_synced)
    if busy:
        return write_status(state="syncing", text="Syncing…", user=user, spaces=rows, last_synced=last_synced)
    if not ran:
        return write_status(state="synced", text="Nothing to sync yet: no space folder exists (vt init)", user=user,
                            spaces=rows, last_synced=last_synced)
    return write_status(state="synced", text=f"Synced · {hhmm(now)}", user=user, spaces=rows, last_synced=stamp(now))


# ---------------------------------------------------------------- the sign-in thread (vt serve's act/signin)


class _SignIn:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.thread: threading.Thread | None = None
        self.login: Login | None = None


_SIGNIN = _SignIn()


def _set_login(link: dict[str, Any], state: str, why: str | None = None, started: float | None = None) -> None:
    left = int(link.get("expires_in") or 900) - int(time.monotonic() - (started or time.monotonic()))
    block: dict[str, Any] = {"state": state, "user_code": link.get("user_code"), "url": link.get("url"),
                             "expires": stamp(_now() + timedelta(seconds=max(0, left)))}
    if why:
        block["why"] = why
    write_status(login=block)


def finish_login(code: int, why: str) -> tuple[dict[str, Any] | None, str | None]:
    """After ``folder-sync login`` exits: ``(the account, None)``, or ``(None, why not)``. The owner check runs here, and
    a refused person's new session is signed out again (WHY: it exists on the server now, and nothing here will ever
    use it)."""

    if code != 0:
        return None, why or f"folder-sync login exited {code}"
    account = read_account()
    if account is None:
        return None, "folder-sync signed in but left no account.json"
    refused = owner_problem(account)
    if refused:
        _logout_engine()
        return None, refused
    adopt_sign_in(account)
    write_status(state="syncing", text="Syncing…", user=_user_email())
    return account, None


def _signin_run(login: Login) -> None:
    try:
        account, why = finish_login(login.wait(), login.why())
    except Exception as error:  # noqa: BLE001 - the thread ends in a visible state, never silently
        account, why = None, f"{type(error).__name__}: {error}"
    if account is None:
        _set_login(login.link or {}, "failed", _scrub(why or "the sign-in did not complete"), login.started)
        return
    _set_login(login.link or {}, "done", None, login.started)
    try:
        tick(config=cfg.read_config(), now=_now(), discover=True)
    except Exception:  # noqa: BLE001 - the first round is the service's to repeat
        pass


def start_signin(server: str | None = None) -> dict[str, Any]:
    """``act/signin``: ``folder-sync login`` in a background thread, one at a time (a second call while one waits returns
    the same code). Raises :class:`AlreadySignedIn`, or :class:`SyncError` (no engine, or no code came)."""

    with _SIGNIN.lock:
        thread, login = _SIGNIN.thread, _SIGNIN.login
        if thread is not None and thread.is_alive() and login is not None and login.link:
            left = int(login.link["expires_in"]) - int(time.monotonic() - login.started)
            return {**login.link, "expires_in": max(0, left)}
        if signed_in():
            raise AlreadySignedIn("this machine is already signed in")
        login = Login(server or default_server())
        link = login.code()
        _SIGNIN.login = login
        _set_login(link, "waiting", None, login.started)
        _SIGNIN.thread = threading.Thread(target=_signin_run, args=(login,), name="vt-signin", daemon=True)
        _SIGNIN.thread.start()
        return dict(link)


# ---------------------------------------------------------------- vt login · vt logout


def login_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vt login", description="Sign this machine in with a code you approve in your "
                                     "browser (folder-sync login), then set sync up for every space.")
    parser.add_argument("--server", default=None, help="where to sign in (default: $VT_SERVER, else "
                        f"{DEFAULT_SERVER}); folder-sync's accounts answer at <server>/fs/")
    parser.add_argument("--json", action="store_true", help="one JSON document on stdout")
    args = parser.parse_args(argv)
    say = lambda text: print(text, file=sys.stderr if args.json else sys.stdout, flush=True)  # noqa: E731
    try:
        login = Login(args.server or default_server())
        login.code()
    except SyncError as error:
        print(f"vt login: {error}", file=sys.stderr)
        return 1
    # WHY stderr under --json: stdout is then exactly one JSON document
    say(login.line())
    account, why = finish_login(login.wait(), login.why())
    if account is None:
        print(f"vt login: {why}", file=sys.stderr)
        return 2 if why and why.startswith("This computer account's spaces sync to") else 1
    say(f"vt login: signed in as {account['user'].get('email')} at {account['server']}")
    try:
        after = tick(config=cfg.read_config(), now=_now(), discover=True)
    except cfg.ConfigError as error:
        after = {"state": "offline", "text": str(error)}
    say(f"vt login: {after.get('text')}")
    if args.json:
        user = {k: account["user"].get(k) for k in ("id", "email", "name")}
        print(json.dumps({"signed_in": True, "user": user, "server": account["server"], "sync": status()}, indent=1,
                         ensure_ascii=False))
    return 0


def logout_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vt logout", description="Sign this machine out (folder-sync logout) and stop "
                                     "syncing. Your files stay where they are, here and online.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    account = read_account()
    remote = _logout_engine() if account else False
    write_auth("signed_out", "signed out with vt logout")
    write_status(state="signed_out", text=SIGNED_OUT_TEXT, user=None)
    result = {"signed_out": True, "was_signed_in": account is not None, "session_deleted": remote}
    if args.json:
        print(json.dumps(result))
    elif account is None:
        print("vt logout: this machine was not signed in; syncing is stopped")
    else:
        print(f"vt logout: this machine is signed out of {account['server']} and no longer syncs"
              + ("" if remote else " (folder-sync logout failed: run it yourself to end the session there)"))
    return 0


# ---------------------------------------------------------------- vt sync engine


def engine_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vt sync engine", description="Where the sync engine (folder-sync) is.")
    parser.add_argument("--install", action="store_true", help="download the engine this vt pins and check its SHA-256")
    parser.add_argument("--from", dest="source", help="where to download it from (default: $VT_ENGINE_BASE, else "
                        f"{DEFAULT_ENGINE_BASE})")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    installed: dict[str, Any] | None = None
    if args.install:
        try:
            installed = install_engine(args.source)
        except SyncError as error:
            print(f"vt sync engine: {error}", file=sys.stderr)
            return 1
    path = engine_path()
    info = {"path": str(path) if path else None, "version": engine_version(path) if path else None,
            "pinned": (pinned() or (None,))[0], "installed_now": bool(installed and installed["installed"])}
    if args.json:
        print(json.dumps(info))
    elif path is None:
        print("vt sync engine: not installed (vt sync engine --install)")
    else:
        print(f"vt sync engine: {path} · {info['version'] or 'does not answer `version`'}"
              + (" · installed now" if info["installed_now"] else ""))
    return 0 if path else 1


# ---------------------------------------------------------------- vt sync · vt sync now


def describe() -> dict[str, Any]:
    account, path = read_account(), engine_path()
    return {"account": ({"email": account["user"].get("email"), "server": account["server"],
                         "signed_in": signed_in()} if account else None),
            "engine": {"path": str(path) if path else None, "version": engine_version(path) if path else None},
            "sync": status()}


def online_line(row: Any, server: str | None) -> str:
    """``vt sync``'s line about the person's own view online (sync.json's ``online``)."""

    where = server or default_server()
    if not isinstance(row, dict):
        return (f"this machine does not put your tracks on {where}: the machine that writes your home space does "
                "(vt doctor names each space's writer)")
    if row.get("why"):
        return f"not yet: {row['why']}"
    if row.get("ok") is False:
        return f"failed: {row.get('error') or 'the last round failed'}"
    if row.get("ok") is None:
        return f"{where} · waiting for its first round"
    return (f"{where} shows you this machine's view as of {hhmm(row.get('as_of')) or 'unknown'} "
            f"(sent {hhmm(row.get('last_round')) or 'never'})")


def sync_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="vt sync", description="Built-in sync: the account, the engine, each space's "
                                     "last round, your view online and the one status line. `vt sync now` and `vt sync "
                                     "engine` are its verbs.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    info = describe()
    if args.json:
        print(json.dumps(info, indent=1, ensure_ascii=False))
        return 0
    account, engine, doc = info["account"], info["engine"], info["sync"]
    if account is None:
        print("account: not signed in (vt login)")
    elif not account["signed_in"]:
        print(f"account: signed out of {account['server']} (revoked or logged out): vt login")
    else:
        print(f"account: {account['email']} at {account['server']}")
    print(f"engine: {engine['path']} · {engine['version'] or 'does not answer `version`'}" if engine["path"] else
          "engine: not installed (vt sync engine --install)")
    for name, row in sorted((doc.get("spaces") or {}).items()):
        said = "ok" if row.get("ok") else ("busy" if row.get("ok") is None else f"failed: {row.get('error')}")
        print(f"space {name}: {said} · last round {row.get('last_round') or 'never'} · {row.get('uploaded') or 0} up, "
              f"{row.get('fetched') or 0} down, {row.get('peers') or 0} peer(s)")
    print(f"online: {online_line(doc.get('online'), (account or {}).get('server'))}")
    print(f"sync: {doc.get('text')}")
    return 0


def now_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="vt sync now", description="One sync pass now.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        config = cfg.read_config()
    except cfg.ConfigError as error:
        print(f"vt sync now: {error}", file=sys.stderr)
        return 1
    doc = tick(config=config, now=_now(), discover=True)
    if args.json:
        print(json.dumps(doc, indent=1, ensure_ascii=False))
    else:
        print(f"vt sync now: {doc.get('text')}")
    return 0 if doc.get("state") in ("synced", "syncing") else 1


def main(argv: list[str] | None = None) -> int:
    """``vt sync [now | engine] …``."""

    arguments = list(sys.argv[1:] if argv is None else argv)
    verbs = {"now": now_main, "engine": engine_main}
    if arguments and arguments[0] in verbs:
        return verbs[arguments[0]](arguments[1:])
    return sync_main(arguments)


# ---------------------------------------------------------------- vt doctor


def doctor_rows() -> list[dict[str, str]]:
    """The ``account`` and ``sync`` rows of ``vt doctor``."""

    rows: list[dict[str, str]] = []
    account = read_account()
    if account is None:
        rows.append({"level": "warn", "what": "account", "text": "not signed in: vt login"})
    elif not signed_in():
        rows.append({"level": "warn", "what": "account",
                     "text": f"signed out of {account['server']} (logged out or revoked): vt login"})
    else:
        rows.append({"level": "ok", "what": "account",
                     "text": f"signed in as {account['user'].get('email')} at {account['server']}"})
    path = engine_path()
    doc = status()
    if path is None:
        rows.append({"level": "warn", "what": "sync", "text": "the sync engine is missing: vt sync engine --install"})
    else:
        version = engine_version(path)
        level = "ok" if version and doc.get("state") in ("synced", "syncing") else "warn"
        rows.append({"level": level, "what": "sync",
                     "text": f"{path} · {version or 'does not answer `version`'} · {doc.get('text')}"})
    return rows


__all__ = ["AlreadySignedIn", "Login", "OwnerRefused", "SyncError", "doctor_rows", "engine_path", "login_main",
           "logout_main", "main", "start_signin", "status", "tick"]
