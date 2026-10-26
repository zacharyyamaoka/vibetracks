"""``vt login`` · ``vt logout`` · ``vt sync``: built-in sync, like Obsidian Sync: sign in once on vibetracks.dev and this
machine's spaces follow you (the frozen contract is the lane's sync-contract §4-§9; the engine is folder-sync).

    vt login [--server URL] [--no-wait] [--json]   sign this machine in with a device code (RFC 8628), then set sync up
    vt logout [--json]                             sign this machine out and stop syncing
    vt sync [--json]                               account, engine, each space's last round, the one status line
    vt sync now [--json]                           one sync pass now
    vt sync engine [--install] [--from URL] [--json]   where folder-sync is; ``--install`` fetches the pinned one
    vt sync credentials                            the credential process folder-sync runs (you never run it)

**One session per machine, no long-lived key.** ``vt login`` prints a code, the person approves it in a browser, and the
Worker (vibetracks.dev, Better Auth) makes one session for this machine: the revocable device grant. folder-sync never
holds a key of its own; before each round it runs ``vt sync credentials``, which trades the session for R2 credentials
that last 15 minutes and reach one prefix, ``users/<user-id>/``. So deleting the session on vibetracks.dev stops a
machine at its next refresh, and the separation between people is R2's own check on every request.

**The token lives in ``account.json`` and nowhere else.** Mode 0600 from the first byte, in ``<vt home>``, never in a
space (folder-sync copies a space to other machines and does not encrypt it). It is sent only to the server named in
that file, never follows a redirect, and is never printed, logged, put in ``sync.json`` or handed to folder-sync: the
engine gets the credential process, which reads the token itself. WHY a process and not an environment variable: an
environment is inherited by every child and shows in ``ps eww``; the process shows only the path of a program.

**Whose spaces these are (the owner check).** ``sync-owner.json`` records the user id this computer account's spaces
sync to, at the first sign-in, and survives ``vt logout``. A later sign-in as another user id is refused and its new
session is signed out again. WHY: folder-sync keeps one state per folder, and the prefix comes from the credentials; a
second person signing in on the same computer account would otherwise copy the first person's folders into their own
prefix. folder-sync refuses that too (its ``root`` check); this refuses it before any file moves, and says why.

**Why ``vt sync credentials`` refuses a terminal.** Its stdout is the R2 secret for the next 15 minutes. It is meant to
be a pipe folder-sync reads; run by hand it would put the secret in a scrollback. So it says what it is and exits.

**Why every folder-sync call gets ``FOLDER_SYNC_CREDENTIAL_PROCESS`` and ``VT_HOME``.** The first names the program
that fetches keys, as an argv whose first item is an absolute path: the installed ``vt`` shim when this process is one,
else this interpreter running ``-m vibetracks`` (with the folder holding the package on ``PYTHONPATH``, so a checkout
works too). Never ``which vt``: PATH can hold another install, and a credential process that signs in as another
account is the one bug that must not happen. ``VT_HOME`` makes that process read THIS vt home's ``account.json`` (a test
or a second profile sets it; the credential process otherwise falls back to ``~/.vibetracks``). The old key variables
are removed from the engine's environment: folder-sync refuses both at once.

**The pass** (:func:`tick`, the ``vt service`` seam, ``vt tick`` and ``vt serve``'s tick) writes ``sync.json``, the
document the page reads (``vt serve``'s ``/sync.json``): ``signed_out``, ``offline``, ``syncing`` or ``synced``. A space
with no ``.folder-sync.toml`` is set up first (``folder-sync init``). Exit 4 from folder-sync means signed out (sync
stops until ``vt login``), 75 means another round holds the folder (counted as syncing), anything else is a failure
shown as ``offline`` with its first line. Files are written whole (temp file, then ``os.replace``).
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import http.client
import json
import os
import platform
import re
import shutil
import socket
import stat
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
from . import space as spaces_mod

UTC = timezone.utc
DEFAULT_SERVER = "https://vibetracks.dev"
CLIENT_ID = "vt"
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
TIMEOUT_S = 30
MAX_BODY = 1 << 20
ENGINE_MAX_BYTES = 256 * 1024 * 1024

ACCOUNT = "account.json"
ACCOUNT_SCHEMA = "vt-account/1"
OWNER = "sync-owner.json"
OWNER_SCHEMA = "vt-sync-owner/1"
AUTH = "sync-auth.json"
AUTH_SCHEMA = "vt-sync-auth/1"
STATUS = "sync.json"
STATUS_SCHEMA = "vt-sync-status/1"

#: folder-sync's exit codes (contract §3)
EXIT_SIGNED_OUT = 4
EXIT_BUSY = 75
#: ``vt sync credentials``' exit codes (contract §6; the same numbers folder-sync reads, contract §2)
CREDENTIALS_SIGNED_OUT = 3
CREDENTIALS_OFFLINE = 4
CREDENTIALS_REFUSED = 2

ROUND_TIMEOUT_S = 15 * 60
INIT_TIMEOUT_S = 120
SMALL_TIMEOUT_S = 30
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
SIGNED_OUT_CREDENTIALS = ("this machine is signed out of Vibe Tracks (signed out or revoked on vibetracks.dev): run "
                          "vt login")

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
    return home() / ACCOUNT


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
    data = read_json(account_path())
    if (isinstance(data, dict) and data.get("schema") == ACCOUNT_SCHEMA and isinstance(data.get("token"), str)
            and data["token"] and isinstance(data.get("server"), str) and isinstance(data.get("user"), dict)):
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
    """Whether this machine has a live sign-in: ``account.json``, and the last credentials call didn't say revoked."""

    return read_account() is not None and (read_auth() or {}).get("state") != "signed_out"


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


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """WHY: urllib would resend ``Authorization`` to wherever a 3xx points; the token goes to the one server."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _json(raw: bytes) -> Any:
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None


def call(method: str, url: str, body: Any = None, bearer: str | None = None) -> tuple[int, Any]:
    """One JSON request: ``(status, parsed body or None)``. SyncError only when the server can't be reached."""

    headers = {"User-Agent": user_agent(), "Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if bearer:
        headers["Authorization"] = f"Bearer {bearer}"
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with _OPENER.open(request, timeout=TIMEOUT_S) as answer:  # noqa: S310 - https or loopback only (check_server)
            return answer.status, _json(answer.read(MAX_BODY))
    except urllib.error.HTTPError as error:
        return error.code, _json(error.read(MAX_BODY))
    except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as error:
        raise SyncError(f"{url.split('/api/')[0]} did not answer ({getattr(error, 'reason', error)})") from error


def _reason(body: Any, status: int) -> str:
    if isinstance(body, dict):
        # WHY "why" first: vibetracks.dev's own errors say what is wrong in a sentence there ("sync storage is not set
        # up on vibetracks.dev yet"), where `not_configured` alone tells a person nothing
        for key in ("why", "error_description", "message", "error"):
            if isinstance(body.get(key), str) and body[key]:
                return body[key]
    return f"HTTP {status}"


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


class Device:
    def __init__(self, server: str, doc: dict[str, Any]) -> None:
        self.server = server
        self.device_code = str(doc["device_code"])
        raw = str(doc["user_code"])
        # WHY shown as ABCD-EFGH: the approval page shows it that way, and the person compares the two by eye
        self.user_code = f"{raw[:4]}-{raw[4:]}" if re.fullmatch(r"[A-Z0-9]{8}", raw) else raw
        complete = doc.get("verification_uri_complete")
        # WHY the page is built when the server's is odd: the link is shown to the person, so only http(s) is accepted
        self.url = complete if isinstance(complete, str) and re.match(r"^https?://", complete) else \
            f"{server}/device?user_code={urllib.parse.quote(self.user_code)}"
        self.expires_in = int(doc.get("expires_in") or 600)
        try:
            self.interval = max(0.0, float(doc.get("interval") if doc.get("interval") is not None else 5))
        except (TypeError, ValueError):
            self.interval = 5.0
        self.deadline = time.monotonic() + self.expires_in

    def line(self) -> str:
        minutes = max(1, -(-self.expires_in // 60))
        return (f"Sign in to sync: open {self.url} and approve the code {self.user_code} "
                f"(it expires in {minutes} min).")

    def as_dict(self) -> dict[str, Any]:
        return {"user_code": self.user_code, "url": self.url, "expires_in": self.expires_in}


def begin_login(server: str) -> Device:
    server = check_server(server)
    status_code, body = call("POST", f"{server}/api/auth/device/code", {"client_id": CLIENT_ID})
    if status_code != 200 or not isinstance(body, dict) or not body.get("device_code") or not body.get("user_code"):
        raise SyncError(f"{server} did not start a sign-in ({_reason(body, status_code)})")
    return Device(server, body)


def await_approval(device: Device) -> str:
    """Poll until the person approves: the access token. SyncError says if it was denied, expired or unreachable."""

    interval = device.interval
    unreachable = 0
    while time.monotonic() < device.deadline:
        _sleep(interval)
        try:
            status_code, body = call("POST", f"{device.server}/api/auth/device/token",
                                     {"grant_type": DEVICE_GRANT, "device_code": device.device_code,
                                      "client_id": CLIENT_ID})
        except SyncError:
            unreachable += 1
            if unreachable >= 5:
                raise
            continue
        unreachable = 0
        if status_code == 200 and isinstance(body, dict) and isinstance(body.get("access_token"), str) \
                and body["access_token"]:
            return body["access_token"]
        error = body.get("error") if isinstance(body, dict) else None
        if error == "authorization_pending":
            continue
        if error == "slow_down":
            interval += 5
            continue
        if error == "access_denied":
            raise SyncError("the sign-in was denied on vibetracks.dev")
        if error in ("expired_token", "invalid_grant"):
            raise SyncError("the sign-in code expired before it was approved: run vt login again")
        raise SyncError(f"{device.server} refused the sign-in ({_reason(body, status_code)})")
    raise SyncError("the sign-in code expired before it was approved: run vt login again")


def get_session(server: str, token: str) -> dict[str, Any]:
    """The user a token belongs to (``id``, ``email``, ``name``)."""

    status_code, body = call("GET", f"{server}/api/auth/get-session", bearer=token)
    user = body.get("user") if isinstance(body, dict) else None
    if status_code != 200 or not isinstance(user, dict) or not user.get("id") or not isinstance(user.get("email"), str):
        raise SyncError(f"{server} did not recognise the new sign-in ({_reason(body, status_code)})")
    return user


def sign_out_remote(server: str, token: str) -> bool:
    """Delete that session on the server. Best effort: False when it could not be reached."""

    try:
        status_code, _ = call("POST", f"{server}/api/auth/sign-out", {}, bearer=token)
    except SyncError:
        return False
    return status_code == 200


def complete_login(server: str, token: str) -> dict[str, Any]:
    """After approval: the owner check, then ``account.json``, ``sync-owner.json`` and ``person`` (contract §6)."""

    user = get_session(server, token)
    owner = read_owner()
    if owner is not None and owner.get("user_id") != user["id"]:
        # WHY sign that session out: it exists on the server now, and nothing here will ever use it
        sign_out_remote(server, token)
        raise OwnerRefused(REFUSED_TEXT.format(email=owner.get("email") or "another person"))
    if owner is None or owner.get("email") != user["email"]:
        write_json(owner_path(), {"schema": OWNER_SCHEMA, "user_id": user["id"], "email": user["email"],
                                  "since": (owner or {}).get("since") or stamp(_now())}, 0o600)
    previous = read_account()
    write_json(account_path(), {"schema": ACCOUNT_SCHEMA, "server": server, "token": token,
                                "user": {"id": user["id"], "email": user["email"], "name": user.get("name")},
                                "signed_in": stamp(_now())}, 0o600)
    if previous is not None and previous["token"] != token:
        # WHY: a second `vt login` replaces the session; the old one would sit on the account page for 90 days
        sign_out_remote(previous["server"], previous["token"])
    write_auth("ok")
    try:
        config = cfg.read_config()
        if config.person is None:
            config.data["person"] = user["email"]
            cfg.write_config(config)
    except (cfg.ConfigError, OSError):
        pass    # a config.toml that can't be read is vt doctor's to report, not a reason to fail a sign-in
    write_status(state="syncing", text="Syncing…", user=user["email"])
    return {"user": {"id": user["id"], "email": user["email"], "name": user.get("name")}, "server": server}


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


def installed_shim() -> str | None:
    """The absolute path of the ``vt`` shim, when this process IS one (``vt``, ``vtw`` or ``vibetracks``) and ``vt`` sits
    beside it; else None."""

    running = Path(sys.argv[0] or "")
    if running.stem.lower() not in ("vt", "vtw", "vibetracks"):
        return None
    shim = running.parent / ("vt.exe" if os.name == "nt" else "vt")
    return str(shim.absolute()) if shim.is_file() else None


def credential_argv() -> tuple[list[str], dict[str, str]]:
    """The credential process (contract §2, §7) and the environment it needs beyond the caller's."""

    shim = installed_shim()
    if shim:
        return [shim, "sync", "credentials"], {}
    package_root = str(Path(__file__).resolve().parents[2])
    existing = os.environ.get("PYTHONPATH")
    python = os.path.abspath(sys.executable or "python3")
    return ([python, "-m", "vibetracks", "sync", "credentials"],
            {"PYTHONPATH": package_root + (os.pathsep + existing if existing else "")})


def engine_env() -> dict[str, str]:
    argv, extra = credential_argv()
    env = dict(os.environ)
    for name in ("FOLDER_SYNC_ACCESS_KEY_ID", "FOLDER_SYNC_SECRET_ACCESS_KEY", "FOLDER_SYNC_SESSION_TOKEN"):
        env.pop(name, None)
    env.update(extra)
    env["FOLDER_SYNC_CREDENTIAL_PROCESS"] = json.dumps(argv)
    env["VT_HOME"] = str(home())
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
    account, auth = read_account(), read_auth() or {}
    if account is None or auth.get("state") == "signed_out":
        return write_status(state="signed_out", text=SIGNED_OUT_TEXT, user=_user_email())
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
        if auth.get("state") != "signed_out":
            write_auth("signed_out", SIGNED_OUT_CREDENTIALS)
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
        self.device: Device | None = None


_SIGNIN = _SignIn()


def _set_login(device: Device, state: str, why: str | None = None) -> None:
    block: dict[str, Any] = {"state": state, "user_code": device.user_code, "url": device.url,
                             "expires": stamp(_now() + timedelta(seconds=max(0, device.deadline - time.monotonic())))}
    if why:
        block["why"] = why
    write_status(login=block)


def _signin_run(device: Device) -> None:
    try:
        token = await_approval(device)
        complete_login(device.server, token)
    except SyncError as error:
        _set_login(device, "failed", _scrub(str(error)))
        return
    except Exception as error:  # noqa: BLE001 - the thread ends in a visible state, never silently
        _set_login(device, "failed", f"{type(error).__name__}: {error}")
        return
    _set_login(device, "done")
    try:
        tick(config=cfg.read_config(), now=_now(), discover=True)
    except Exception:  # noqa: BLE001 - the first round is the service's to repeat
        pass


def start_signin(server: str | None = None) -> dict[str, Any]:
    """``act/signin``: start the device flow in a background thread, one at a time (a second call while one waits
    returns the same code). Raises :class:`AlreadySignedIn` or :class:`SyncError` (the server can't be reached)."""

    with _SIGNIN.lock:
        thread, device = _SIGNIN.thread, _SIGNIN.device
        if thread is not None and thread.is_alive() and device is not None:
            return {**device.as_dict(), "expires_in": max(0, int(device.deadline - time.monotonic()))}
        if signed_in():
            raise AlreadySignedIn("this machine is already signed in to Vibe Tracks")
        device = begin_login(server or default_server())
        _SIGNIN.device = device
        _set_login(device, "waiting")
        _SIGNIN.thread = threading.Thread(target=_signin_run, args=(device,), name="vt-signin", daemon=True)
        _SIGNIN.thread.start()
        return device.as_dict()


# ---------------------------------------------------------------- vt login · vt logout


def _stdio_to_devnull() -> None:
    null = os.open(os.devnull, os.O_RDWR)
    for fd in (0, 1, 2):
        os.dup2(null, fd)


def login_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vt login", description="Sign this machine in to Vibe Tracks with a code you "
                                     "approve in your browser, then set sync up for every space.")
    parser.add_argument("--server", default=None, help="the Vibe Tracks server (default: $VT_SERVER, else "
                        f"{DEFAULT_SERVER})")
    parser.add_argument("--no-wait", action="store_true", help="print the code and return at once; the sign-in "
                        "finishes in the background (where this OS can fork)")
    parser.add_argument("--json", action="store_true", help="one JSON document on stdout")
    args = parser.parse_args(argv)
    try:
        device = begin_login(args.server or default_server())
    except SyncError as error:
        print(f"vt login: {error}", file=sys.stderr)
        return 1
    if args.json:
        print(device.line(), file=sys.stderr, flush=True)
    else:
        print(device.line(), flush=True)
    if args.no_wait and hasattr(os, "fork"):
        if args.json:
            print(json.dumps(device.as_dict()), flush=True)
        if os.fork():
            return 0
        os.setsid()
        _stdio_to_devnull()
        os._exit(_login_finish(device, quiet=True, as_json=False))  # noqa: SLF001 - the detached child must not unwind
    return _login_finish(device, quiet=False, as_json=args.json)


def _login_finish(device: Device, *, quiet: bool, as_json: bool) -> int:
    # WHY stderr under --json: stdout is then exactly one JSON document
    say = (lambda text: None) if quiet else (lambda text: print(text, file=sys.stderr if as_json else sys.stdout,
                                                                flush=True))
    try:
        token = await_approval(device)
        done = complete_login(device.server, token)
    except OwnerRefused as error:
        print(f"vt login: {error}", file=sys.stderr)
        return 2
    except SyncError as error:
        print(f"vt login: {error}", file=sys.stderr)
        return 1
    say(f"vt login: signed in as {done['user']['email']} at {device.server}")
    try:
        after = tick(config=cfg.read_config(), now=_now(), discover=True)
    except cfg.ConfigError as error:
        after = {"state": "offline", "text": str(error)}
    say(f"vt login: {after.get('text')}")
    if as_json:
        print(json.dumps({"signed_in": True, "user": done["user"], "server": device.server, "sync": status()},
                         indent=1, ensure_ascii=False))
    return 0


def logout_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vt logout", description="Sign this machine out of Vibe Tracks and stop "
                                     "syncing. Your files stay where they are, here and online.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    account = read_account()
    remote = sign_out_remote(account["server"], account["token"]) if account else False
    with contextlib.suppress(FileNotFoundError):
        account_path().unlink()
    write_auth("signed_out", "signed out with vt logout")
    write_status(state="signed_out", text=SIGNED_OUT_TEXT, user=None)
    result = {"signed_out": True, "was_signed_in": account is not None, "session_deleted": remote}
    if args.json:
        print(json.dumps(result))
    elif account is None:
        print("vt logout: this machine was not signed in; syncing is stopped")
    else:
        print(f"vt logout: this machine is signed out of {account['server']} and no longer syncs"
              + ("" if remote else f" (the server could not be reached: remove this machine on its account page"
                                   f" to end the session there)"))
    return 0


# ---------------------------------------------------------------- vt sync credentials


def credentials_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vt sync credentials", description="The credential process folder-sync runs.")
    parser.parse_args(argv)
    if sys.stdout.isatty():
        print("vt sync credentials: this is how folder-sync gets this machine's short-lived storage keys; you never "
              "need to run it. Its output is a secret, so it will not print to a terminal.", file=sys.stderr)
        return CREDENTIALS_REFUSED
    account = read_account()
    if account is None:
        print("vt sync credentials: this machine is not signed in to Vibe Tracks: run vt login", file=sys.stderr)
        return CREDENTIALS_SIGNED_OUT
    try:
        server = check_server(account["server"])
        code, body = call("POST", f"{server}/api/sync/credentials", {}, bearer=account["token"])
    except SyncError as error:
        write_auth("offline", str(error))
        print(f"vt sync credentials: {_scrub(str(error))}", file=sys.stderr)
        return CREDENTIALS_OFFLINE
    if code == 401:
        write_auth("signed_out", SIGNED_OUT_CREDENTIALS)
        print(f"vt sync credentials: {SIGNED_OUT_CREDENTIALS}", file=sys.stderr)
        return CREDENTIALS_SIGNED_OUT
    needed = ("AccessKeyId", "SecretAccessKey")
    if code != 200 or not isinstance(body, dict) or not all(isinstance(body.get(k), str) and body[k] for k in needed):
        why = _reason(body, code) if code != 200 else "the server's answer holds no storage keys"
        write_auth("offline", why)
        print(f"vt sync credentials: {server} gave no storage keys ({why})", file=sys.stderr)
        return CREDENTIALS_OFFLINE
    out = {key: value for key, value in body.items() if key != "User"}
    write_auth("ok", expires=out.get("Expiration"), bucket=out.get("Bucket"), prefix=out.get("Prefix"))
    sys.stdout.write(json.dumps(out) + "\n")
    sys.stdout.flush()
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


def sync_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="vt sync", description="Built-in sync: the account, the engine, each space's "
                                     "last round and the one status line. `vt sync now`, `vt sync engine` and `vt sync "
                                     "credentials` are its verbs.")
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
    """``vt sync [now | credentials | engine] …``."""

    arguments = list(sys.argv[1:] if argv is None else argv)
    verbs = {"now": now_main, "credentials": credentials_main, "engine": engine_main}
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


__all__ = ["AlreadySignedIn", "OwnerRefused", "SyncError", "credential_argv", "doctor_rows", "engine_path", "login_main",
           "logout_main", "main", "start_signin", "status", "tick"]
