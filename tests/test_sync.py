"""Built-in sync (``vibetracks/core/sync.py``): ``vt login``, ``vt logout``, ``vt sync``, the pass, the credential process
and what ``vt serve`` shows of it (sync-contract §4-§9).

    python3 -m pytest -q tests/test_sync.py          (from the repo root)

Two stand-ins, both in this file: a vibetracks.dev in a thread (Better Auth's device flow, get-session, sign-out and
``/api/sync/credentials``, §4) and a folder-sync, a small Python script that records the argv and the environment it
was given and exits with the code a test chooses (0, 4, 75, 1). Nothing here talks to a real server or reads or writes
the real ``~/.vibetracks``, ``~/vt`` or ``~/.folder-sync``: every test points HOME, USERPROFILE and VT_HOME at temporary
folders and PATH at an empty one.

What must hold:

- **The token stays in account.json (0600).** It is never in anything vt prints, in sync.json, in sync-auth.json, or in
  what folder-sync is given; the engine gets a credential process, not a key.
- **The owner check.** A sign-in as another user id on this computer account is refused, its new session is signed
  out again, and nothing else changes.
- **The credential process** refuses a terminal, prints the §2 object without ``User``, and speaks the exit codes
  folder-sync reads: 3 signed out (the server said 401), 4 unreachable.
- **The pass** gives ``signed_out``, ``offline`` (no engine, or exit 1 with its message), ``synced``, ``syncing`` (75)
  and ``signed_out`` again on exit 4, and hands folder-sync a valid ``FOLDER_SYNC_CREDENTIAL_PROCESS`` and ``VT_HOME``.
- **The engine** is installed only when its SHA-256 matches the pin; a mismatch leaves the engine already there alone.
- **The service loop** runs sync no more often than ``SYNC_EVERY_S``; ``vt serve`` answers ``/sync.json`` to the owner
  only and ``act/signin`` under the same Host, Origin, token and JSON checks as every act.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from vibetracks import cli
from vibetracks.core import config as cfg
from vibetracks.core import init as vt_init
from vibetracks.core import service, sync
from vibetracks.views import serve as vt_serve

from .test_vt_serve import Server

REPO = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 10, 25, 12, 4, tzinfo=timezone.utc)
OWNER = {"id": "AbC123", "email": "owner@example.com", "name": "Owner"}
SISTER = {"id": "Zy9876", "email": "sister@example.com", "name": "Sister"}
POSIX_ONLY = unittest.skipIf(os.name == "nt", "the stand-in folder-sync is a script with a shebang")


# ---------------------------------------------------------------- a vibetracks.dev in a thread (§4)


class FakeDev:
    """The Worker's routes vt calls. Every request is recorded; tokens are minted per approval."""

    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.user = dict(OWNER)
        #: what POST device/token answers, one entry per poll; "token" approves. After the script runs out: approve.
        self.script = ["authorization_pending", "authorization_pending", "token"]
        self.polls = 0
        self.hold = threading.Event()      # cleared: every poll is "authorization_pending" (a person who has not come yet)
        self.hold.set()
        self.tokens: dict[str, dict] = {}
        self.revoked: list[str] = []
        self.credentials = "ok"            # | "401" | "503" | "bad"
        self.expires_in = 600
        self.lock = threading.Lock()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                pass

            def _answer(self, status: int, body) -> None:
                raw = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _handle(self, method: str) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                body = json.loads(raw) if raw else None
                auth = self.headers.get("Authorization") or ""
                bearer = auth[len("Bearer "):] if auth.startswith("Bearer ") else None
                with fake.lock:
                    fake.calls.append({"method": method, "path": self.path, "bearer": bearer, "body": body,
                                       "ua": self.headers.get("User-Agent")})
                    status, answer = fake.route(method, self.path, body, bearer)
                self._answer(status, answer)

            def do_GET(self) -> None:
                self._handle("GET")

            def do_POST(self) -> None:
                self._handle("POST")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.origin = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def paths(self, path: str) -> list[dict]:
        return [call for call in self.calls if call["path"] == path]

    def route(self, method: str, path: str, body, bearer):
        if path == "/api/auth/device/code":
            return 200, {"device_code": "dc-1", "user_code": "ABCD-EFGH",
                         "verification_uri": f"{self.origin}/device",
                         "verification_uri_complete": f"{self.origin}/device?user_code=ABCD-EFGH",
                         "expires_in": self.expires_in, "interval": 0}
        if path == "/api/auth/device/token":
            step = self.script[self.polls] if self.polls < len(self.script) else "token"
            self.polls += 1
            if not self.hold.is_set():
                step = "authorization_pending"
            if step == "token":
                token = f"tok-{len(self.tokens) + 1}-{secrets.token_hex(12)}"
                self.tokens[token] = dict(self.user)
                return 200, {"access_token": token, "token_type": "Bearer", "expires_in": 7776000, "scope": ""}
            return 400, {"error": step, "error_description": step.replace("_", " ")}
        if path == "/api/auth/get-session":
            user = self.tokens.get(bearer or "")
            if user is None or bearer in self.revoked:
                return 200, None
            return 200, {"session": {"id": "s-1"}, "user": user}
        if path == "/api/auth/sign-out":
            self.revoked.append(bearer or "")
            return 200, {"success": True}
        if path == "/api/sync/credentials":
            user = self.tokens.get(bearer or "")
            if user is None or bearer in self.revoked or self.credentials == "401":
                return 401, {"error": "signed_out"}
            if self.credentials == "503":
                return 503, {"error": "not_configured", "why": "sync storage is not set up on vibetracks.dev yet"}
            if self.credentials == "bad":
                return 200, {}
            return 200, {"Version": 1, "AccessKeyId": "AKIAFAKEKEYID", "SecretAccessKey": "r2-secret-for-tests",
                         "SessionToken": "r2-session-for-tests", "Expiration": "2026-10-25T21:15:00Z",
                         "Endpoint": "https://abc.r2.cloudflarestorage.com", "Bucket": "folder-sync",
                         "Prefix": f"users/{user['id']}/", "Region": "auto", "Provider": "Cloudflare",
                         "User": {"id": user["id"], "email": user["email"]}}
        return 404, {"error": "no route"}


# ---------------------------------------------------------------- a folder-sync that records what it is given

FAKE_ENGINE = r'''#!{python}
import json, os, subprocess, sys
here = os.path.dirname(os.path.abspath(__file__))
try:
    control = json.load(open(os.path.join(here, "control.json")))
except OSError:
    control = {{}}     # a copy installed elsewhere (vt sync engine --install) has no control file
argv = sys.argv[1:]
verb = argv[0] if argv else ""
def arg(name):
    return argv[argv.index(name) + 1]
with open(os.path.join(here, "calls.jsonl"), "a") as log:
    log.write(json.dumps({{"argv": argv, "cred": os.environ.get("FOLDER_SYNC_CREDENTIAL_PROCESS"),
                           "vt_home": os.environ.get("VT_HOME"), "pythonpath": os.environ.get("PYTHONPATH"),
                           "old_keys": [k for k in ("FOLDER_SYNC_ACCESS_KEY_ID", "FOLDER_SYNC_SECRET_ACCESS_KEY")
                                        if k in os.environ]}}) + "\n")
def folders():
    try:
        return json.load(open(os.path.join(here, "folders.json")))
    except OSError:
        return {{}}
if verb == "version":
    print("folder-sync 0.0.0-test (fake/fake), built for the tests")
    sys.exit(0)
if verb == "init":
    code = control.get("init_exit", 0)
    if code:
        sys.stderr.write(control.get("stderr", "init failed") + "\n")
        sys.exit(code)
    open(os.path.join(arg("--dir"), ".folder-sync.toml"), "w").write('project = "' + arg("--project") + '"\n')
    sys.exit(0)
if verb == "sync":
    if control.get("run_credentials"):
        done = subprocess.run(json.loads(os.environ["FOLDER_SYNC_CREDENTIAL_PROCESS"]), capture_output=True, text=True)
        with open(os.path.join(here, "cred.jsonl"), "a") as log:
            log.write(json.dumps({{"rc": done.returncode, "stdout": done.stdout, "stderr": done.stderr}}) + "\n")
        if done.returncode:
            sys.stderr.write((done.stderr.strip().splitlines() or ["credential process failed"])[-1] + "\n")
            sys.exit(4 if done.returncode == 3 else 1)
    code = control.get("sync_exit", 0)
    state = folders()
    state[os.path.realpath(arg("--dir"))] = code
    json.dump(state, open(os.path.join(here, "folders.json"), "w"))
    if code:
        sys.stderr.write(control.get("stderr", "sync failed") + "\n")
    sys.exit(code)
if verb == "projects":
    code = control.get("projects_exit", 0)
    if code:
        sys.stderr.write(control.get("stderr", "projects failed") + "\n")
        sys.exit(code)
    if control.get("projects_preamble"):
        print(control["projects_preamble"])    # an older engine's rclone install line, on stdout
    print(json.dumps({{"schema": "folder-sync-projects/1", "root": "users/AbC123/", "projects": control.get("projects", [])}},
                     indent=control.get("projects_indent")))
    sys.exit(0)
if verb == "status":
    projects = []
    for folder, code in folders().items():
        last = {{"ok": code == 0, "round_finished": "2026-10-25T12:04:00Z", "uploaded": 3, "fetched": 1,
                "peers": [{{"host": "laptop"}}, {{"host": "phone"}}], "error": "" if code == 0 else "boom"}}
        last.update(control.get("last", {{}}))
        projects.append({{"project": os.path.basename(folder), "bucket": "folder-sync", "root": "users/AbC123/",
                          "folder": folder, "last": last}})
    print(json.dumps({{"schema": "folder-sync-status/1", "host": {{"id": "h", "name": "fake"}}, "projects": projects}}))
    sys.exit(0)
sys.exit(2)
'''


class Engine:
    """The stand-in folder-sync on disk: ``control`` steers it, ``calls()`` is what it was run with."""

    def __init__(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        self.folder = folder
        self.path = folder / "folder-sync"
        self.path.write_text(FAKE_ENGINE.format(python=sys.executable), encoding="utf-8")
        self.path.chmod(0o755)
        self.control({})

    def control(self, values: dict) -> None:
        (self.folder / "control.json").write_text(json.dumps(values), encoding="utf-8")

    def calls(self) -> list[dict]:
        log = self.folder / "calls.jsonl"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def verbs(self) -> list[str]:
        """The rounds' verbs: ``version`` and the account's space listing (``projects``) are left out; the joining
        tests read those through ``calls()``."""

        return [call["argv"][0] for call in self.calls() if call["argv"][0] not in ("version", "projects")]


# ---------------------------------------------------------------- one fake machine


class SyncCase(unittest.TestCase):
    """A machine of its own: HOME, USERPROFILE and VT_HOME in a temp folder, an empty PATH, a vibetracks.dev and a
    folder-sync stand-in, and ``sync._sleep`` recording instead of waiting."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name).resolve()
        self.home = self.tmp / "home"
        self.vt_home = self.tmp / "vt-home"
        (self.tmp / "empty").mkdir()
        self.home.mkdir()
        env = {"HOME": str(self.home), "USERPROFILE": str(self.home), "VT_HOME": str(self.vt_home),
               "PATH": str(self.tmp / "empty")}
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)
        for name in ("VT_FOLDER_SYNC", "VT_SERVER", "VT_ENGINE_BASE", "FOLDER_SYNC_ACCESS_KEY_ID",
                     "FOLDER_SYNC_SECRET_ACCESS_KEY", "FOLDER_SYNC_SESSION_TOKEN", "FOLDER_SYNC_CREDENTIAL_PROCESS"):
            os.environ.pop(name, None)
        self.sleeps: list[float] = []
        slept = mock.patch.object(sync, "_sleep", self.sleeps.append)
        slept.start()
        self.addCleanup(slept.stop)
        self.dev = FakeDev()
        self.addCleanup(self.dev.close)
        self.engine = Engine(self.tmp / "engine")
        sync._SIGNIN.thread = None
        sync._SIGNIN.device = None

    # -- the machine
    def use_engine(self) -> None:
        os.environ["VT_FOLDER_SYNC"] = str(self.engine.path)

    def add_space(self, name: str = "home", create: bool = True) -> Path:
        folder = self.home / "vt" / name
        if create:
            (folder / "tracks").mkdir(parents=True, exist_ok=True)
        config = cfg.read_config()
        config.set_space(name, folder, "11111111-1111-4111-8111-111111111111")
        cfg.write_config(config)
        return folder

    def sign_in_state(self, user: dict | None = None) -> str:
        """Sign in the way ``vt login`` leaves a machine, without the flow: returns the token."""

        user = user or OWNER
        token = f"tok-pre-{secrets.token_hex(12)}"
        self.dev.tokens[token] = dict(user)
        sync.write_json(sync.account_path(), {"schema": sync.ACCOUNT_SCHEMA, "server": self.dev.origin, "token": token,
                                              "user": dict(user), "signed_in": "2026-10-25T10:00:00Z"}, 0o600)
        return token

    def invoke(self, main, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def login(self, *extra: str) -> tuple[int, str, str]:
        return self.invoke(sync.login_main, "--server", self.dev.origin, *extra)

    def status_file(self) -> dict:
        return json.loads(sync.status_path().read_text())

    def mode(self, path: Path) -> int:
        return stat.S_IMODE(path.stat().st_mode)

    def everything_written(self) -> str:
        """Every file under the temp machine that vt wrote, as one string (to prove a secret is in none of them)."""

        parts = []
        for path in sorted(self.vt_home.rglob("*")) if self.vt_home.exists() else []:
            if path.is_file() and path.name != sync.ACCOUNT:
                parts.append(path.read_text(errors="replace"))
        return "\n".join(parts)


# ---------------------------------------------------------------- vt login


@POSIX_ONLY
class LoginTest(SyncCase):
    def test_login_writes_the_account_and_owner_files_and_sets_sync_up(self) -> None:
        self.use_engine()
        space = self.add_space()
        code, out, err = self.login()
        self.assertEqual(code, 0, err)
        self.assertIn("Sign in to sync: open " + self.dev.origin + "/device?user_code=ABCD-EFGH and approve the code "
                      "ABCD-EFGH (it expires in 10 min).", out)
        account = json.loads(sync.account_path().read_text())
        token = next(iter(self.dev.tokens))
        self.assertEqual((account["schema"], account["server"], account["token"]), ("vt-account/1", self.dev.origin, token))
        self.assertEqual(account["user"], OWNER)
        self.assertRegex(account["signed_in"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(self.mode(sync.account_path()), 0o600)
        owner = json.loads(sync.owner_path().read_text())
        self.assertEqual((owner["schema"], owner["user_id"], owner["email"]), ("vt-sync-owner/1", "AbC123", OWNER["email"]))
        self.assertEqual(self.mode(sync.owner_path()), 0o600)
        self.assertEqual(self.dev.polls, 3, "pending twice, then the token")
        # sync is set up for the space, then one round runs
        calls = self.engine.calls()
        init = [c["argv"] for c in calls if c["argv"][0] == "init"]
        self.assertEqual(init, [["init", "--project", "home", "--dir", str(space)]])
        # the first pass after a sign-in looks for this person's other machines at once
        self.assertEqual([c["argv"] for c in calls if c["argv"][0] == "sync"],
                         [["sync", "--once", "--discover", "--dir", str(space)]])
        self.assertTrue((space / ".folder-sync.toml").is_file())
        self.assertEqual(self.status_file()["state"], "synced")
        self.assertIn(f"vt login: signed in as {OWNER['email']}", out)

    def test_every_request_names_the_machine_in_its_user_agent(self) -> None:
        cfg.ensure_host()
        host_name = cfg.load_host()["name"]
        self.login()
        agents = {call["ua"] for call in self.dev.calls}
        self.assertEqual(len(agents), 1, agents)
        from vibetracks import __version__

        self.assertRegex(agents.pop(), rf"^vibetracks/{re.escape(__version__)} \({re.escape(host_name)}; [a-z]+\)$")

    def test_person_is_set_only_when_absent(self) -> None:
        self.login()
        self.assertEqual(cfg.read_config().person, OWNER["email"])
        config = cfg.read_config()
        config.data["person"] = "someone-else@example.com"
        cfg.write_config(config)
        self.dev.polls = 0
        self.login()
        self.assertEqual(cfg.read_config().person, "someone-else@example.com", "a person already set is never replaced")

    def test_init_runs_once_per_space_missing_its_toml_and_a_round_each_time(self) -> None:
        self.use_engine()
        self.add_space("home")
        self.add_space("work")
        self.login()
        self.assertEqual(self.engine.verbs().count("init"), 2)
        self.assertEqual(self.engine.verbs().count("sync"), 2)
        self.dev.polls = 0
        self.login()
        self.assertEqual(self.engine.verbs().count("init"), 2, "a space that has its .folder-sync.toml is not set up twice")
        self.assertEqual(self.engine.verbs().count("sync"), 4)

    def test_another_user_is_refused_signed_out_and_nothing_changes(self) -> None:
        self.use_engine()
        self.add_space()
        self.login()
        self.assertEqual(self.mode(sync.owner_path()), 0o600)
        sync.account_path().unlink()                       # vt logout keeps sync-owner.json; so does this
        owner_before = sync.owner_path().read_bytes()
        config_before = cfg.config_path().read_bytes()
        calls_before = len(self.engine.calls())
        self.dev.user = dict(SISTER)
        self.dev.polls = 0
        code, out, err = self.login()
        self.assertEqual(code, 2, (out, err))
        self.assertIn(f"This computer account's spaces sync to {OWNER['email']}. To use Vibe Tracks as another person, "
                      "use your own computer account.", err)
        sister_token = [t for t, u in self.dev.tokens.items() if u["id"] == SISTER["id"]]
        self.assertEqual(len(sister_token), 1)
        self.assertEqual(self.dev.revoked, sister_token, "the new session was signed out again")
        self.assertFalse(sync.account_path().exists(), "no account.json for the refused person")
        self.assertEqual(sync.owner_path().read_bytes(), owner_before)
        self.assertEqual(cfg.config_path().read_bytes(), config_before)
        self.assertEqual(len(self.engine.calls()), calls_before, "no folder-sync call for a refused sign-in")

    def test_the_same_user_signing_in_again_is_not_refused_and_the_old_session_goes(self) -> None:
        self.login()
        first = next(iter(self.dev.tokens))
        self.dev.polls = 0
        code, _, err = self.login()
        self.assertEqual(code, 0, err)
        self.assertEqual(self.dev.revoked, [first], "a second sign-in replaces the session; the old one is signed out")
        self.assertNotEqual(json.loads(sync.account_path().read_text())["token"], first)

    def test_slow_down_adds_five_seconds(self) -> None:
        self.dev.script = ["authorization_pending", "slow_down", "token"]
        code, _, err = self.login()
        self.assertEqual(code, 0, err)
        self.assertEqual(self.sleeps, [0.0, 0.0, 5.0])

    def test_denied_and_expired_are_failures_that_write_nothing(self) -> None:
        for step, words in (("access_denied", "denied"), ("expired_token", "expired")):
            with self.subTest(step):
                self.dev.script = [step]
                self.dev.polls = 0
                code, _, err = self.login()
                self.assertEqual(code, 1)
                self.assertIn(words, err)
                self.assertFalse(sync.account_path().exists())
                self.assertFalse(sync.owner_path().exists())

    def test_a_dead_server_is_a_failure(self) -> None:
        self.dev.close()
        code, _, err = self.login()
        self.assertEqual(code, 1)
        self.assertIn("did not answer", err)
        self.assertFalse(sync.account_path().exists())

    def test_only_https_or_a_loopback_server_is_accepted(self) -> None:
        for server in ("http://example.com", "ftp://127.0.0.1:1", "vibetracks.dev", "https://"):
            with self.subTest(server):
                code, _, err = self.invoke(sync.login_main, "--server", server)
                self.assertEqual(code, 1)
                self.assertIn("is not a Vibe Tracks server", err)
        self.assertEqual(self.dev.calls, [])

    def test_json_prints_one_document_and_no_token(self) -> None:
        self.login()
        sync.account_path().unlink()
        self.dev.polls = 0
        code, out, err = self.login("--json")
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        self.assertEqual((doc["signed_in"], doc["user"]["email"]), (True, OWNER["email"]))
        token = json.loads(sync.account_path().read_text())["token"]
        self.assertNotIn(token, out + err)
        self.assertIn("Sign in to sync: open", err, "the line the person acts on goes to stderr under --json")

    def test_no_wait_returns_at_once_and_the_sign_in_finishes_in_the_background(self) -> None:
        self.use_engine()
        space = self.add_space()
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONDONTWRITEBYTECODE="1")
        done = subprocess.run([sys.executable, "-m", "vibetracks", "login", "--server", self.dev.origin, "--no-wait"],
                              env=env, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("approve the code ABCD-EFGH", done.stdout)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and not (sync.account_path().exists() and sync.status_path().exists()
                                                   and self.status_file().get("state") == "synced"):
            time.sleep(0.1)
        self.assertTrue(sync.account_path().exists(), "the background child signed in")
        self.assertEqual(self.status_file()["state"], "synced")
        self.assertTrue((space / ".folder-sync.toml").is_file())


# ---------------------------------------------------------------- vt logout


@POSIX_ONLY
class LogoutTest(SyncCase):
    def test_logout_signs_the_session_out_and_deletes_the_account(self) -> None:
        self.login()
        token = json.loads(sync.account_path().read_text())["token"]
        code, out, err = self.invoke(sync.logout_main)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.dev.revoked, [token])
        signed_out = [c for c in self.dev.calls if c["path"] == "/api/auth/sign-out"]
        self.assertEqual((signed_out[0]["bearer"], signed_out[0]["body"]), (token, {}))
        self.assertFalse(sync.account_path().exists())
        self.assertEqual(json.loads(sync.auth_path().read_text())["state"], "signed_out")
        self.assertEqual(self.status_file()["state"], "signed_out")
        self.assertTrue(sync.owner_path().exists(), "the owner is kept after a logout")
        self.assertNotIn(token, out + err)
        self.assertIn("signed out", out)

    def test_logout_still_signs_this_machine_out_when_the_server_is_gone(self) -> None:
        self.login()
        self.dev.close()
        code, out, _ = self.invoke(sync.logout_main)
        self.assertEqual(code, 0)
        self.assertFalse(sync.account_path().exists())
        self.assertIn("could not be reached", out)

    def test_logout_when_not_signed_in_is_not_an_error(self) -> None:
        code, out, _ = self.invoke(sync.logout_main)
        self.assertEqual(code, 0)
        self.assertIn("was not signed in", out)
        self.assertEqual(self.dev.calls, [])


# ---------------------------------------------------------------- vt sync credentials


class TerminalOut(io.StringIO):
    def isatty(self) -> bool:
        return True


@POSIX_ONLY
class CredentialsTest(SyncCase):
    def credentials(self) -> tuple[int, str, str]:
        return self.invoke(sync.credentials_main)

    def test_it_refuses_a_terminal_and_asks_the_server_nothing(self) -> None:
        self.sign_in_state()
        out, err = TerminalOut(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = sync.credentials_main([])
        self.assertNotEqual(code, 0)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("this is how folder-sync gets this machine's short-lived storage keys; you never need to run it",
                      err.getvalue())
        self.assertEqual(self.dev.calls, [])

    def test_it_prints_the_object_without_user_and_records_what_it_learned(self) -> None:
        token = self.sign_in_state()
        code, out, err = self.credentials()
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        self.assertNotIn("User", doc)
        self.assertEqual((doc["Version"], doc["Bucket"], doc["Prefix"]), (1, "folder-sync", "users/AbC123/"))
        self.assertEqual(len(out.strip().splitlines()), 1, "ONE JSON object")
        self.assertNotIn(token, out + err, "the secret printed is R2's, never the session token")
        call = self.dev.paths("/api/sync/credentials")[0]
        self.assertEqual((call["method"], call["bearer"], call["body"]), ("POST", token, {}))
        auth = json.loads(sync.auth_path().read_text())
        self.assertEqual((auth["state"], auth["bucket"], auth["prefix"], auth["expires"]),
                         ("ok", "folder-sync", "users/AbC123/", "2026-10-25T21:15:00Z"))
        self.assertNotIn("r2-secret-for-tests", sync.auth_path().read_text(), "sync-auth.json holds no secret")
        self.assertEqual(self.mode(sync.auth_path()), 0o644)

    def test_a_401_is_signed_out_exit_3(self) -> None:
        self.sign_in_state()
        self.dev.credentials = "401"
        code, out, err = self.credentials()
        self.assertEqual((code, out), (3, ""))
        self.assertEqual(err.strip(), "vt sync credentials: this machine is signed out of Vibe Tracks (signed out or "
                                      "revoked on vibetracks.dev): run vt login")
        self.assertEqual(json.loads(sync.auth_path().read_text())["state"], "signed_out")

    def test_a_dead_server_is_exit_4_offline(self) -> None:
        self.sign_in_state()
        self.dev.close()
        code, out, err = self.credentials()
        self.assertEqual((code, out), (4, ""))
        self.assertIn("did not answer", err)
        self.assertEqual(json.loads(sync.auth_path().read_text())["state"], "offline")

    def test_a_5xx_or_an_odd_answer_is_exit_4(self) -> None:
        self.sign_in_state()
        for mode in ("503", "bad"):
            with self.subTest(mode):
                self.dev.credentials = mode
                code, out, err = self.credentials()
                self.assertEqual((code, out), (4, ""))
                if mode == "503":
                    # the Worker's sentence, not its code: what the operator's guide tells a person to look for
                    self.assertIn("sync storage is not set up on vibetracks.dev yet", err)

    def test_not_signed_in_at_all_is_exit_3(self) -> None:
        code, out, err = self.credentials()
        self.assertEqual((code, out), (3, ""))
        self.assertIn("vt login", err)
        self.assertEqual(self.dev.calls, [])

    def test_an_account_json_that_names_no_safe_server_is_never_called(self) -> None:
        self.sign_in_state()
        account = json.loads(sync.account_path().read_text())
        account["server"] = "http://example.com"
        sync.write_json(sync.account_path(), account, 0o600)
        code, _, err = self.credentials()
        self.assertEqual(code, 4)
        self.assertIn("is not a Vibe Tracks server", err)


# ---------------------------------------------------------------- the token stays put


@POSIX_ONLY
class TokenTest(SyncCase):
    def test_the_token_is_in_no_output_no_status_file_and_no_engine_call(self) -> None:
        self.use_engine()
        self.add_space()
        self.engine.control({"run_credentials": True})
        said = []
        code, out, err = self.login()
        said += [out, err]
        token = json.loads(sync.account_path().read_text())["token"]
        said += list(self.invoke(sync.main, "now")[1:])
        said += list(self.invoke(sync.main)[1:])
        said += list(self.invoke(sync.main, "--json")[1:])
        said += list(self.invoke(sync.main, "engine")[1:])
        vt_init.init(person=OWNER["email"], no_scan=True)
        said += [json.dumps(vt_init.doctor())]
        self.dev.credentials = "401"
        said += list(self.invoke(sync.main, "now")[1:])
        said += list(self.invoke(sync.logout_main)[1:])
        self.assertEqual(code, 0)
        everything = "\n".join(said) + self.everything_written() + json.dumps(self.engine.calls())
        self.assertNotIn(token, everything)
        self.assertIn(token, "\n".join(call["bearer"] or "" for call in self.dev.calls), "the server did get it")
        # the engine was given a process to run, not a key
        for call in self.engine.calls():
            if call["argv"][0] in ("init", "sync"):
                self.assertEqual(call["old_keys"], [])
                self.assertTrue(call["cred"].startswith("["))

    def test_a_redirect_never_carries_the_token_elsewhere(self) -> None:
        target = FakeDev()
        self.addCleanup(target.close)
        token = self.sign_in_state()
        target.tokens[token] = dict(OWNER)

        class Redirect(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                pass

            def do_GET(self) -> None:
                self.send_response(302)
                self.send_header("Location", f"{target.origin}/api/auth/get-session")
                self.send_header("Content-Length", "0")
                self.end_headers()

        redirecting = ThreadingHTTPServer(("127.0.0.1", 0), Redirect)
        self.addCleanup(redirecting.server_close)
        threading.Thread(target=redirecting.serve_forever, daemon=True).start()
        self.addCleanup(redirecting.shutdown)
        status, _ = sync.call("GET", f"http://127.0.0.1:{redirecting.server_address[1]}/api/auth/get-session", bearer=token)
        self.assertEqual(status, 302, "a redirect is an answer, not something to follow")
        self.assertEqual(target.calls, [], "the token never reached the redirect's target")


# ---------------------------------------------------------------- the engine


class EngineServer:
    """Serves one engine binary at ``/folder-sync/<version>/<os-arch>/folder-sync`` and counts the downloads."""

    def __init__(self, payload: bytes, version: str, key: str) -> None:
        self.hits = 0
        self.agents: list[str | None] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                pass

            def do_GET(self) -> None:
                outer.agents.append(self.headers.get("User-Agent"))
                if self.path != f"/folder-sync/{version}/{key}/{sync.engine_name()}":
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                outer.hits += 1
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.origin = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@POSIX_ONLY
class EngineTest(SyncCase):
    VERSION = "1.2.3"

    def setUp(self) -> None:
        super().setUp()
        self.key = sync.platform_key() or "linux-amd64"
        self.payload = self.engine.path.read_bytes()
        self.sha = hashlib.sha256(self.payload).hexdigest()
        self.downloads = EngineServer(self.payload, self.VERSION, self.key)
        self.addCleanup(self.downloads.close)
        self.pin(self.sha)

    def pin(self, sha: str, version: str | None = None) -> None:
        pins = self.tmp / "sync_engine.json"
        pins.write_text(json.dumps({"version": version or self.VERSION, "files": {self.key: sha}}), encoding="utf-8")
        patch = mock.patch.object(sync, "PINS_PATH", pins)
        patch.start()
        self.addCleanup(patch.stop)

    def install(self, *extra: str) -> tuple[int, str, str]:
        return self.invoke(sync.engine_main, "--install", "--from", self.downloads.origin, *extra)

    def test_a_match_installs_it_0755_and_it_runs(self) -> None:
        code, out, err = self.install()
        self.assertEqual(code, 0, err)
        target = sync.installed_engine()
        self.assertEqual(target, self.vt_home / "bin" / "folder-sync")
        self.assertEqual(target.read_bytes(), self.payload)
        self.assertEqual(self.mode(target), 0o755)
        self.assertIn("folder-sync 0.0.0-test", out)
        self.assertEqual(sync.engine_path(), target, "found without $VT_FOLDER_SYNC or PATH")
        self.assertEqual([p.name for p in target.parent.iterdir() if p.name.startswith(".")], [], "no temp file left")

    def test_the_download_names_vt_in_its_user_agent(self) -> None:
        """WHY: vibetracks.dev's Cloudflare zone answers Python-urllib's default User-Agent with 403 (measured
        2026-10-25), so a download without vt's own would pass here and fail on the real site."""

        code, _, err = self.install()
        self.assertEqual(code, 0, err)
        self.assertTrue(self.downloads.agents, "nothing was downloaded")
        self.assertTrue(all((a or "").startswith("vibetracks/") for a in self.downloads.agents), self.downloads.agents)

    def test_a_mismatch_is_refused_and_an_engine_already_there_is_untouched(self) -> None:
        target = sync.installed_engine()
        target.parent.mkdir(parents=True)
        target.write_bytes(b"the engine that was already here")
        target.chmod(0o755)
        self.pin("0" * 64)
        code, out, err = self.install()
        self.assertEqual(code, 1)
        self.assertIn("does not match the pinned SHA-256", err)
        self.assertEqual(target.read_bytes(), b"the engine that was already here")
        self.assertEqual([p.name for p in target.parent.iterdir()], ["folder-sync"], "the temp file was removed")

    def test_a_mismatch_with_no_engine_installs_nothing(self) -> None:
        self.pin("f" * 64)
        code, _, _ = self.install()
        self.assertEqual(code, 1)
        self.assertFalse(sync.installed_engine().exists())

    def test_an_engine_that_is_already_the_pinned_one_is_not_downloaded_again(self) -> None:
        self.install()
        hits = self.downloads.hits
        code, out, _ = self.install()
        self.assertEqual(code, 0)
        self.assertEqual(self.downloads.hits, hits)
        self.assertNotIn("installed now", out)

    def test_no_pin_for_this_machine_refuses_with_a_clear_message(self) -> None:
        unset = self.tmp / "unset-pins.json"
        unset.write_text(json.dumps({"version": sync.UNSET_VERSION, "files": {}}), encoding="utf-8")
        patch = mock.patch.object(sync, "PINS_PATH", unset)
        patch.start()
        self.addCleanup(patch.stop)
        code, _, err = self.install()
        self.assertEqual(code, 1)
        self.assertIn("no sync engine is pinned", err)
        self.assertIn("VT_FOLDER_SYNC", err)
        self.assertFalse(sync.installed_engine().exists())
        self.assertEqual(self.downloads.hits, 0)

    def test_a_pin_without_this_platform_refuses(self) -> None:
        with mock.patch.object(sync, "platform_key", return_value="plan9-mips"):
            code, _, err = self.install()
        self.assertEqual(code, 1)
        self.assertIn("plan9-mips", err)

    def test_the_base_comes_from_from_then_the_environment(self) -> None:
        os.environ["VT_ENGINE_BASE"] = self.downloads.origin
        code, _, err = self.invoke(sync.engine_main, "--install")
        self.assertEqual(code, 0, err)
        self.assertGreaterEqual(self.downloads.hits, 1)

    def test_a_base_with_a_path_like_the_default_one_is_accepted(self) -> None:
        """The default is https://vibetracks.dev/dl: a base is an origin plus a path (the end-to-end proof found a
        check that accepted only a bare origin, so the default itself was refused)."""

        self.assertEqual(sync._base(None), "https://vibetracks.dev/dl")
        self.assertEqual(sync._base("http://127.0.0.1:4901/dl/"), "http://127.0.0.1:4901/dl")
        for bad in ("https://vibetracks.dev/dl?x=1", "https://vibetracks.dev/../dl", "ftp://vibetracks.dev/dl"):
            with self.assertRaises(sync.SyncError, msg=bad):
                sync._base(bad)

    def test_a_download_base_over_plain_http_elsewhere_is_refused(self) -> None:
        code, _, err = self.invoke(sync.engine_main, "--install", "--from", "http://example.com/dl")
        self.assertEqual(code, 1)
        self.assertIn("is not a Vibe Tracks server", err)

    def test_the_download_404_is_an_error_not_an_engine(self) -> None:
        self.pin(self.sha, version="9.9.9")
        code, _, err = self.install()
        self.assertEqual(code, 1)
        self.assertIn("404", err)
        self.assertFalse(sync.installed_engine().exists())

    def test_which_engine_wins(self) -> None:
        self.assertIsNone(sync.engine_path())
        on_path = self.tmp / "onpath"
        on_path.mkdir()
        shutil.copy2(self.engine.path, on_path / "folder-sync")
        os.environ["PATH"] = str(on_path)
        self.assertEqual(sync.engine_path(), on_path / "folder-sync")
        sync.installed_engine().parent.mkdir(parents=True)
        shutil.copy2(self.engine.path, sync.installed_engine())
        self.assertEqual(sync.engine_path(), sync.installed_engine())
        os.environ["VT_FOLDER_SYNC"] = str(self.engine.path)
        self.assertEqual(sync.engine_path(), self.engine.path)
        os.environ["VT_FOLDER_SYNC"] = str(self.tmp / "missing")
        self.assertIsNone(sync.engine_path(), "a named engine that is not there is none, never another one")

    def test_the_shipped_pin_is_valid_json_with_the_documented_shape(self) -> None:
        shipped = json.loads((REPO / "vibetracks" / "sync_engine.json").read_text())
        self.assertEqual(set(shipped), {"version", "files"})
        self.assertIsInstance(shipped["files"], dict)


# ---------------------------------------------------------------- the pass


@POSIX_ONLY
class JoinTest(SyncCase):
    """A person's second machine takes part in the spaces their account already holds, with nothing typed (PEP 0011b):
    the spaces it lacks are added, a same-named space it only just made with vt init follows the machine that writes
    it, and a machine that already has notes of its own is never moved."""

    PEER = "22222222-2222-4222-8222-222222222222"

    def setUp(self) -> None:
        super().setUp()
        self.use_engine()
        self.me = cfg.ensure_host()[0]["id"]
        self.sign_in_state()

    def vt_init_home(self) -> Path:
        """What vt init leaves on a new machine: home, pinned to this machine, an empty tracks/ and the stub."""

        folder = self.home / "vt" / "home"
        (folder / "tracks").mkdir(parents=True)
        (folder / "space.yaml").write_text(f"schema: vt-space/1\nname: home\nowner: {OWNER['email']}\n"
                                           f"owner_hosts: [{self.me}]\n", encoding="utf-8")
        config = cfg.read_config()
        config.set_space("home", folder, self.me)
        config.data["home"] = "home"
        cfg.write_config(config)
        return folder

    def peer_copy(self, folder: Path, notes: bool = True, host: str | None = None) -> None:
        """What the first round brings: another machine's read-only copy of the space."""

        peer = folder / "hosts" / (host or self.PEER)
        (peer / "tracks").mkdir(parents=True, exist_ok=True)
        (peer / "space.yaml").write_text("schema: vt-space/1\nname: home\n", encoding="utf-8")
        if notes:
            (peer / "tracks" / "side-project.md").write_text("---\nvibe-track: 1\n---\n", encoding="utf-8")

    def tick(self, discover: bool = False) -> dict:
        return sync.tick(config=cfg.read_config(), now=NOW, discover=discover)

    def test_a_first_machine_keeps_its_spaces_when_the_account_has_none(self) -> None:
        folder = self.vt_init_home()
        self.engine.control({"projects": []})
        self.assertEqual(self.tick()["state"], "synced")
        self.assertEqual(cfg.read_config().spaces["home"].writer, self.me)
        self.assertTrue((folder / "space.yaml").is_file())
        self.assertIn(["projects", "--json"], [c["argv"] for c in self.engine.calls()])

    def test_a_second_machine_follows_the_writer_and_joins_the_spaces_it_lacks(self) -> None:
        home = self.vt_init_home()
        self.peer_copy(home)      # the round brings the first machine's copy of home
        self.engine.control({"projects": ["home", "work"]})
        doc = self.tick(discover=True)
        config = cfg.read_config()
        self.assertEqual(config.spaces["home"].writer, self.PEER, doc.get("notes"))
        self.assertFalse((home / "space.yaml").exists(), "vt init's stub left the space (it would publish as a copy)")
        self.assertEqual(len(list((self.vt_home / "replaced").glob("home-space.yaml.*"))), 1, "moved aside, never deleted")
        work = self.home / "vt" / "work"
        self.assertEqual(config.spaces["work"].path, work)
        self.assertIsNone(config.spaces["work"].writer, "no copy of work yet: its writer waits for one")
        self.assertIn(["sync", "--once", "--discover", "--dir", str(work)], [c["argv"] for c in self.engine.calls()],
                      "a joined space syncs in the same pass")
        self.peer_copy(work)      # the next round brings work's copy
        self.tick()
        self.assertEqual(cfg.read_config().spaces["work"].writer, self.PEER)
        self.assertTrue(any("follows" in note for note in self.status_file().get("notes", [])))

    def test_a_new_machine_joins_even_when_the_engine_printed_its_rclone_install_first(self) -> None:
        """On a new machine `projects --json` is folder-sync's first command, so it installs rclone first; an engine that
        put that line on stdout (before folder-sync 91bb2a2) must not cost the machine its first join."""

        home = self.vt_init_home()
        self.peer_copy(home)
        self.engine.control({"projects": ["home", "work"], "projects_indent": 2,
                             "projects_preamble": "Installing rclone v1.75.2 into /x/.folder-sync/bin (checksum-pinned)…"})
        self.tick(discover=True)
        config = cfg.read_config()
        self.assertEqual(config.spaces["home"].writer, self.PEER)
        self.assertIn("work", config.spaces)

    def test_a_pass_already_running_in_another_process_is_left_to_finish(self) -> None:
        """WHY: the installer starts vt service before vt login, and vt serve ticks too; one pass at a time per vt home,
        across processes, or a new machine's first pass runs twice at once (two inits, two config.toml writes)."""

        import fcntl

        self.vt_init_home()
        self.engine.control({"projects": []})
        self.vt_home.mkdir(parents=True, exist_ok=True)
        with open(self.vt_home / sync.PASS_LOCK_FILE, "a+", encoding="utf-8") as other:
            fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)      # another process's pass holds it
            doc = self.tick()
            self.assertEqual((doc["state"], doc.get("busy")), ("syncing", True))
            self.assertEqual(self.engine.calls(), [], "nothing ran while the other pass held the lock")
            fcntl.flock(other, fcntl.LOCK_UN)
        self.assertEqual(self.tick()["state"], "synced", "the next pass runs once the other one is done")

    def test_a_machine_with_notes_of_its_own_is_never_moved(self) -> None:
        home = self.vt_init_home()
        (home / "tracks" / "mine.md").write_text("---\nvibe-track: 1\n---\n", encoding="utf-8")
        self.peer_copy(home)
        self.engine.control({"projects": ["home"]})
        self.tick(discover=True)
        self.assertEqual(cfg.read_config().spaces["home"].writer, self.me)
        self.assertTrue((home / "space.yaml").is_file())

    def test_a_copy_without_notes_is_another_follower_never_the_writer(self) -> None:
        home = self.vt_init_home()
        self.peer_copy(home, notes=False)
        self.engine.control({"projects": ["home"]})
        self.tick(discover=True)
        self.assertIsNone(cfg.read_config().spaces["home"].writer)

    def test_two_machines_that_both_write_a_space_are_left_to_the_person(self) -> None:
        home = self.vt_init_home()
        self.peer_copy(home)
        self.peer_copy(home, host="33333333-3333-4333-8333-333333333333")
        self.engine.control({"projects": ["home"]})
        self.tick(discover=True)
        self.assertIsNone(cfg.read_config().spaces["home"].writer)
        self.assertTrue(any("vt space set-writer" in note for note in self.status_file().get("notes", [])))

    def test_a_folder_with_files_in_it_is_never_taken_over(self) -> None:
        self.vt_init_home()
        stray = self.home / "vt" / "work"
        stray.mkdir(parents=True)
        (stray / "notes.txt").write_text("not a space\n", encoding="utf-8")
        self.engine.control({"projects": ["work"]})
        self.tick(discover=True)
        self.assertNotIn("work", cfg.read_config().spaces)
        self.assertTrue(any("not joined" in note for note in self.status_file().get("notes", [])))

    def test_the_account_is_asked_at_most_every_five_minutes_unless_asked_now(self) -> None:
        self.vt_init_home()
        self.engine.control({"projects": []})
        self.tick()
        self.tick()
        asked = [c for c in self.engine.calls() if c["argv"][0] == "projects"]
        self.assertEqual(len(asked), 1, "the second pass within 5 minutes does not ask again")
        self.tick(discover=True)
        self.assertEqual(len([c for c in self.engine.calls() if c["argv"][0] == "projects"]), 2)

    def test_signed_out_while_asking_is_signed_out(self) -> None:
        self.vt_init_home()
        self.engine.control({"projects_exit": 4, "stderr": "this machine is signed out"})
        self.assertEqual(self.tick(discover=True)["state"], "signed_out")


@POSIX_ONLY
class PassTest(SyncCase):
    def tick(self) -> dict:
        return sync.tick(config=cfg.read_config(), now=NOW)

    def test_not_signed_in_is_signed_out_and_nothing_runs(self) -> None:
        self.use_engine()
        self.add_space()
        doc = self.tick()
        self.assertEqual((doc["state"], doc["text"]), ("signed_out", "Sign in to sync"))
        self.assertEqual(self.engine.calls(), [])
        written = self.status_file()
        self.assertEqual((written["schema"], written["state"], written["user"]), ("vt-sync-status/1", "signed_out", None))
        self.assertEqual(self.mode(sync.status_path()), 0o644)

    def test_a_revoked_machine_is_signed_out_until_it_logs_in_again(self) -> None:
        self.use_engine()
        self.add_space()
        self.sign_in_state()
        sync.write_auth("signed_out", "revoked")
        self.assertEqual(self.tick()["state"], "signed_out")
        self.assertEqual(self.engine.calls(), [])

    def test_no_engine_is_offline_with_the_command_to_run(self) -> None:
        self.add_space()
        self.sign_in_state()
        doc = self.tick()
        self.assertEqual(doc["state"], "offline")
        self.assertEqual(doc["text"], "Not syncing: the sync engine is not installed (vt sync engine --install)")

    def test_a_clean_round_is_synced_and_the_engine_is_given_a_credential_process(self) -> None:
        self.use_engine()
        space = self.add_space()
        self.sign_in_state()
        doc = self.tick()
        self.assertEqual(doc["state"], "synced")
        self.assertEqual(doc["text"], f"Synced · {NOW.astimezone().strftime('%H:%M')}")
        self.assertEqual(doc["last_synced"], "2026-10-25T12:04:00Z")
        self.assertEqual(doc["user"], OWNER["email"])
        row = doc["spaces"]["home"]
        self.assertEqual((row["ok"], row["uploaded"], row["fetched"], row["peers"], row["last_round"], row["error"]),
                         (True, 3, 1, 2, "2026-10-25T12:04:00Z", None))
        self.assertEqual(self.engine.verbs(), ["init", "sync", "status"])
        for call in self.engine.calls():
            argv = json.loads(call["cred"])
            self.assertTrue(os.path.isabs(argv[0]), argv)
            self.assertEqual(argv, [os.path.abspath(sys.executable), "-m", "vibetracks", "sync", "credentials"])
            self.assertEqual(call["vt_home"], str(self.vt_home))
            self.assertTrue(call["pythonpath"].startswith(str(REPO)), "the folder holding the package is on PYTHONPATH")
        status_call = [c for c in self.engine.calls() if c["argv"][0] == "status"][0]
        self.assertEqual(status_call["argv"], ["status", "--json"])

    def test_the_credential_process_is_the_installed_shim_when_this_process_is_one(self) -> None:
        bin_dir = self.tmp / "tool-bin"
        bin_dir.mkdir()
        (bin_dir / "vt").write_text("#!/bin/sh\n")
        for name in ("vt", "vibetracks", "vtw"):
            with self.subTest(name), mock.patch.object(sys, "argv", [str(bin_dir / name), "tick"]):
                argv, extra = sync.credential_argv()
                self.assertEqual(argv, [str(bin_dir / "vt"), "sync", "credentials"])
                self.assertEqual(extra, {})

    def test_otherwise_it_is_this_interpreter_and_the_package_folder_is_on_pythonpath(self) -> None:
        decoy = self.tmp / "decoy-bin"
        decoy.mkdir()
        (decoy / "vt").write_text("#!/bin/sh\necho another install\n")
        (decoy / "vt").chmod(0o755)
        os.environ["PATH"] = str(decoy)                # `which vt` would find another install: it must not be used
        os.environ["PYTHONPATH"] = "/somewhere/else"
        with mock.patch.object(sys, "argv", ["pytest"]):
            argv, extra = sync.credential_argv()
            env = sync.engine_env()
        self.assertEqual(argv, [os.path.abspath(sys.executable), "-m", "vibetracks", "sync", "credentials"])
        self.assertEqual(extra["PYTHONPATH"], f"{REPO}{os.pathsep}/somewhere/else")
        self.assertEqual(json.loads(env["FOLDER_SYNC_CREDENTIAL_PROCESS"]), argv)
        self.assertEqual((env["VT_HOME"], env["PYTHONPATH"]), (str(self.vt_home), extra["PYTHONPATH"]))

    def test_the_engine_always_gets_this_vt_home_even_when_the_variable_is_unset(self) -> None:
        del os.environ["VT_HOME"]
        self.assertEqual(sync.engine_env()["VT_HOME"], str(self.home / ".vibetracks"))

    def test_the_old_key_variables_are_not_passed_on(self) -> None:
        self.use_engine()
        self.add_space()
        self.sign_in_state()
        os.environ["FOLDER_SYNC_ACCESS_KEY_ID"] = "old"
        os.environ["FOLDER_SYNC_SECRET_ACCESS_KEY"] = "old"
        self.tick()
        self.assertTrue(all(call["old_keys"] == [] for call in self.engine.calls()), self.engine.calls())

    def test_an_exit_1_is_offline_with_its_first_error_cut_to_160_characters(self) -> None:
        self.use_engine()
        self.add_space()
        self.sign_in_state()
        self.engine.control({"sync_exit": 1, "stderr": "first line\n" + "x" * 400, "init_exit": 0})
        doc = self.tick()
        self.assertEqual(doc["state"], "offline")
        self.assertEqual(doc["text"], "Offline · last synced never · " + "x" * 160)
        self.assertEqual(doc["spaces"]["home"]["ok"], False)
        self.engine.control({"sync_exit": 1, "stderr": "no route to host"})
        self.assertEqual(self.tick()["text"], "Offline · last synced never · no route to host")

    def test_offline_names_when_it_last_synced(self) -> None:
        self.use_engine()
        self.add_space()
        self.sign_in_state()
        self.tick()
        self.engine.control({"sync_exit": 1, "stderr": "dns failure"})
        later = datetime(2026, 10, 25, 12, 40, tzinfo=timezone.utc)
        doc = sync.tick(config=cfg.read_config(), now=later)
        self.assertEqual(doc["text"], f"Offline · last synced {NOW.astimezone().strftime('%H:%M')} · dns failure")
        self.assertEqual(doc["last_synced"], "2026-10-25T12:04:00Z", "a failed pass keeps the last good time")

    def test_exit_4_is_signed_out_and_the_next_pass_runs_nothing(self) -> None:
        self.use_engine()
        self.add_space()
        self.sign_in_state()
        self.engine.control({"sync_exit": 4, "stderr": "this machine is signed out of Vibe Tracks"})
        doc = self.tick()
        self.assertEqual((doc["state"], doc["text"]), ("signed_out", "Sign in to sync"))
        self.assertEqual(json.loads(sync.auth_path().read_text())["state"], "signed_out")
        before = len(self.engine.calls())
        self.assertEqual(self.tick()["state"], "signed_out")
        self.assertEqual(len(self.engine.calls()), before, "signed out: nothing runs until vt login")

    def test_exit_75_counts_as_syncing(self) -> None:
        self.use_engine()
        self.add_space()
        self.sign_in_state()
        self.engine.control({"sync_exit": 75})
        doc = self.tick()
        self.assertEqual((doc["state"], doc["text"]), ("syncing", "Syncing…"))
        self.assertIsNone(doc["last_synced"])

    def test_a_failing_init_is_that_spaces_error_and_the_other_space_still_syncs(self) -> None:
        self.use_engine()
        self.add_space("aaa")
        self.add_space("zzz")
        self.sign_in_state()
        self.engine.control({"init_exit": 1, "stderr": "bucket not reachable"})
        doc = self.tick()
        self.assertEqual(doc["state"], "offline")
        self.assertIn("bucket not reachable", doc["text"])
        self.assertEqual(sorted(doc["spaces"]), ["aaa", "zzz"])

    def test_init_names_no_bucket_so_the_credentials_one_is_used(self) -> None:
        """WHY no --bucket: folder-sync init takes the bucket the credentials are bound to, so a first sign-in never
        writes a guessed bucket into the folder (PEP 0011b; folder-sync's contract §2, Bucket)."""

        self.use_engine()
        space = self.add_space()
        self.sign_in_state()
        sync.write_auth("ok", bucket="their-bucket", prefix="users/AbC123/")
        self.tick()
        init = [c["argv"] for c in self.engine.calls() if c["argv"][0] == "init"][0]
        self.assertEqual(init, ["init", "--project", "home", "--dir", str(space)])

    def test_sync_now_and_a_first_pass_after_sign_in_look_for_new_machines(self) -> None:
        self.use_engine()
        space = self.add_space()
        self.sign_in_state()
        self.tick()
        sync.tick(config=cfg.read_config(), now=NOW, discover=True)
        rounds = [c["argv"] for c in self.engine.calls() if c["argv"][0] == "sync"]
        self.assertEqual(rounds, [["sync", "--once", "--dir", str(space)], ["sync", "--once", "--discover", "--dir", str(space)]])

    def test_a_space_whose_folder_is_missing_is_skipped(self) -> None:
        self.use_engine()
        self.add_space("gone", create=False)
        self.sign_in_state()
        doc = self.tick()
        self.assertEqual(doc["state"], "synced")
        self.assertEqual(self.engine.verbs(), [])
        self.assertEqual(doc["spaces"], {})

    def test_init_is_not_repeated_on_the_next_pass(self) -> None:
        self.use_engine()
        self.add_space()
        self.sign_in_state()
        self.tick()
        self.tick()
        self.assertEqual(self.engine.verbs().count("init"), 1)
        self.assertEqual(self.engine.verbs().count("sync"), 2)

    def test_the_sign_in_block_survives_a_pass(self) -> None:
        self.sign_in_state()
        sync.write_status(login={"state": "waiting", "user_code": "ABCD-EFGH", "url": "x", "expires": "2999-01-01T00:00:00Z"})
        self.tick()
        self.assertEqual(self.status_file()["login"]["user_code"], "ABCD-EFGH")

    def test_two_passes_at_once_do_not_both_run(self) -> None:
        self.use_engine()
        self.add_space()
        self.sign_in_state()
        self.assertTrue(sync._PASS_LOCK.acquire(blocking=False))
        try:
            doc = self.tick()
        finally:
            sync._PASS_LOCK.release()
        self.assertEqual((doc["state"], doc.get("busy")), ("syncing", True))
        self.assertEqual(self.engine.calls(), [])

    def test_the_real_credential_process_end_to_end(self) -> None:
        # the fake folder-sync runs FOLDER_SYNC_CREDENTIAL_PROCESS exactly as folder-sync would: the argv vt built, the
        # environment it built, a real `python -m vibetracks sync credentials` against the fake vibetracks.dev
        self.use_engine()
        self.add_space()
        self.engine.control({"run_credentials": True})
        self.login()
        recorded = [json.loads(line) for line in (self.engine.folder / "cred.jsonl").read_text().splitlines()]
        self.assertTrue(recorded)
        self.assertEqual(recorded[0]["rc"], 0, recorded[0])
        self.assertEqual(json.loads(recorded[0]["stdout"])["Prefix"], "users/AbC123/")
        self.assertEqual(self.status_file()["state"], "synced")
        # the session is revoked on vibetracks.dev: the credential process says 3, the engine 4, vt signed_out
        self.dev.credentials = "401"
        doc = self.tick()
        self.assertEqual(doc["state"], "signed_out")
        self.assertEqual(json.loads(sync.auth_path().read_text())["state"], "signed_out")


@POSIX_ONLY
class SyncCommandTest(SyncCase):
    def test_vt_sync_now_exit_codes_follow_the_state(self) -> None:
        self.use_engine()
        self.add_space()
        self.sign_in_state()
        code, out, _ = self.invoke(sync.main, "now")
        self.assertEqual(code, 0)
        self.assertRegex(out, r"^vt sync now: Synced · \d\d:\d\d\n$")
        self.engine.control({"sync_exit": 1, "stderr": "down"})
        code, out, _ = self.invoke(sync.main, "now", "--json")
        self.assertEqual((code, json.loads(out)["state"]), (1, "offline"))

    def test_vt_sync_says_the_account_the_engine_and_each_space(self) -> None:
        self.use_engine()
        self.add_space()
        self.sign_in_state()
        self.invoke(sync.main, "now")
        code, out, _ = self.invoke(sync.main)
        self.assertEqual(code, 0)
        self.assertIn(f"account: {OWNER['email']} at {self.dev.origin}", out)
        self.assertIn(f"engine: {self.engine.path} · folder-sync 0.0.0-test", out)
        self.assertIn("space home: ok · last round 2026-10-25T12:04:00Z · 3 up, 1 down, 2 peer(s)", out)
        self.assertRegex(out, r"sync: Synced · \d\d:\d\d")
        code, out, _ = self.invoke(sync.main, "--json")
        doc = json.loads(out)
        self.assertEqual((doc["account"]["email"], doc["sync"]["state"]), (OWNER["email"], "synced"))
        self.assertNotIn("token", doc["account"])

    def test_the_verbs_are_wired_and_the_old_ones_are_gone(self) -> None:
        self.assertEqual(cli.CORE_VERBS["login"], ("vibetracks.core.sync", "login_main"))
        self.assertEqual(cli.CORE_VERBS["logout"], ("vibetracks.core.sync", "logout_main"))
        self.assertEqual(cli.CORE_VERBS["sync"], ("vibetracks.core.sync", "main"))
        self.assertNotIn("publish", cli.CORE_VERBS)
        import importlib.util

        self.assertIsNone(importlib.util.find_spec("vibetracks.core.account"))
        with self.assertRaises(SystemExit) as raised:
            cli.vt_main(["publish"])
        self.assertIn("no command 'publish'", str(raised.exception))

    def test_the_credentials_verb_runs_through_the_cli(self) -> None:
        self.sign_in_state()
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONDONTWRITEBYTECODE="1")
        done = subprocess.run([sys.executable, "-m", "vibetracks", "sync", "credentials"], env=env, capture_output=True,
                              text=True, timeout=60, stdin=subprocess.DEVNULL)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout)["Bucket"], "folder-sync")


# ---------------------------------------------------------------- vt doctor


@POSIX_ONLY
class DoctorTest(SyncCase):
    def rows(self) -> dict[str, dict]:
        vt_init.init(person=OWNER["email"], no_scan=True)
        return {row["what"]: row for row in vt_init.doctor()}

    def test_not_signed_in_and_no_engine_warn_with_what_to_run(self) -> None:
        rows = self.rows()
        self.assertEqual((rows["account"]["level"], rows["account"]["text"]), ("warn", "not signed in: vt login"))
        self.assertEqual(rows["sync"]["level"], "warn")
        self.assertIn("vt sync engine --install", rows["sync"]["text"])
        self.assertNotIn("folder-sync", {row for row in rows} - {"sync"}, "the old `folder-sync` row is gone")
        self.assertIn("not synced yet: `vt login` sets it up", rows["space home"]["text"])
        self.assertNotIn("folder-sync init --project", json.dumps(rows))

    def test_signed_in_with_an_engine_says_who_where_the_engine_is_and_the_status_line(self) -> None:
        self.use_engine()
        self.add_space()
        self.sign_in_state()
        token = json.loads(sync.account_path().read_text())["token"]
        self.invoke(sync.main, "now")
        rows = self.rows()
        self.assertEqual((rows["account"]["level"], rows["account"]["text"]),
                         ("ok", f"signed in as {OWNER['email']} at {self.dev.origin}"))
        self.assertEqual(rows["sync"]["level"], "ok")
        self.assertTrue(rows["sync"]["text"].startswith(f"{self.engine.path} · folder-sync 0.0.0-test (fake/fake)"))
        self.assertRegex(rows["sync"]["text"], r"· Synced · \d\d:\d\d$")
        self.assertNotIn(token, json.dumps(rows))

    def test_a_revoked_machine_warns(self) -> None:
        self.sign_in_state()
        sync.write_auth("signed_out", "revoked")
        rows = self.rows()
        self.assertEqual(rows["account"]["level"], "warn")
        self.assertIn("vt login", rows["account"]["text"])

    def test_init_notes_point_at_vt_login(self) -> None:
        result = vt_init.init(person=OWNER["email"], no_scan=True)
        notes = " ".join(result["notes"])
        self.assertIn("vt login", notes)
        self.assertNotIn("folder-sync init", notes)


# ---------------------------------------------------------------- the service loop


class FakeSyncModule:
    def __init__(self) -> None:
        self.calls = 0

    def tick(self, *, config, now) -> dict:
        self.calls += 1
        return {"state": "synced"}


class ServiceTest(SyncCase):
    def loop(self, passes: int, steps=("sync",)) -> tuple[FakeSyncModule, list[str]]:
        module = FakeSyncModule()
        said: list[str] = []
        with mock.patch.dict(sys.modules, {"vt_fake_sync": module}), \
                mock.patch.object(service, "STEPS", (("sync", "vt_fake_sync", "S"),)):
            # inline: these tests count calls and read each pass's line; the thread is tested on its own below
            service.loop(threading.Event(), interval=0, say=said.append, steps=steps, passes=passes, sync_inline=True)
        return module, said

    def test_sync_runs_no_more_often_than_sync_every_s(self) -> None:
        self.assertEqual(service.SYNC_EVERY_S, 30)
        module, said = self.loop(5)
        self.assertEqual(module.calls, 1, "five passes inside 30 s: one sync")
        self.assertIn("sync done", said[0])
        self.assertNotIn("sync", said[1])
        with mock.patch.object(service, "SYNC_EVERY_S", 0):
            module, _ = self.loop(5)
        self.assertEqual(module.calls, 5)

    def test_sync_waits_for_its_interval_on_the_clock(self) -> None:
        clock = [1000.0]
        module = FakeSyncModule()
        with mock.patch.dict(sys.modules, {"vt_fake_sync": module}), \
                mock.patch.object(service, "STEPS", (("sync", "vt_fake_sync", "S"),)), \
                mock.patch.object(service.time, "monotonic", lambda: clock[0]):
            def advance(_wait: float) -> None:
                clock[0] += 10

            stop = mock.Mock()
            stop.is_set.return_value = False
            stop.wait.side_effect = advance
            service.loop(stop, interval=0, say=lambda _: None, steps=("sync",), passes=7, sync_inline=True)
        self.assertEqual(module.calls, 3, "t=0, 30 and 60 of seven passes ten seconds apart")

    def test_a_slow_sync_never_holds_the_ingest_passes_back(self) -> None:
        gate = threading.Event()

        class Slow:
            calls = 0

            def tick(self, *, config, now) -> dict:
                Slow.calls += 1
                gate.wait(10)
                return {"state": "synced"}

        said: list[str] = []

        def say(text: str) -> None:
            said.append(text)
            if len(said) == 3:
                gate.set()  # three passes went by while the first sync was still running

        with mock.patch.dict(sys.modules, {"vt_fake_sync": Slow()}), \
                mock.patch.object(service, "STEPS", (("sync", "vt_fake_sync", "S"),)), \
                mock.patch.object(service, "SYNC_EVERY_S", 0):
            service.loop(threading.Event(), interval=0, say=say, steps=("sync",), passes=3)
        self.assertEqual(Slow.calls, 1, "one sync at a time, even when one is due every pass")
        self.assertEqual(len(said), 4, said)
        self.assertIn("sync done", said[-1], "the loop waits for the sync in flight when it ends, and reports it")

    def test_a_machine_that_is_not_a_writer_still_syncs_and_a_step_not_asked_for_does_not(self) -> None:
        module, _ = self.loop(1, steps=("sync",))
        self.assertEqual(module.calls, 1)
        module, _ = self.loop(1, steps=("apply", "state"))
        self.assertEqual(module.calls, 0)

    def test_the_default_steps_end_with_sync_and_the_step_is_reachable_through_run_step(self) -> None:
        import inspect

        self.assertEqual(inspect.signature(service.loop).parameters["steps"].default,
                         ("ingest", "apply", "state", "export", "sync"))
        self.assertIn(("sync", "vibetracks.core.sync", "S"), service.STEPS)
        row = service.run_step("sync", "vibetracks.core.sync", "S", cfg.read_config(), NOW)
        self.assertEqual((row["step"], row["status"], row["detail"]["state"]), ("sync", "done", "signed_out"))

    def test_vt_tick_runs_it_too(self) -> None:
        module = FakeSyncModule()
        with mock.patch.dict(sys.modules, {"vt_fake_sync": module}), \
                mock.patch.object(service, "STEPS", (("sync", "vt_fake_sync", "S"),)), \
                mock.patch.object(service, "_ingest_step", return_value=({"step": "ingest", "status": "done"}, False)):
            rows = service.tick(cfg.read_config(), NOW)
        self.assertEqual([row["step"] for row in rows], ["ingest", "sync"])
        self.assertEqual(module.calls, 1)

    def test_a_sync_that_raises_is_a_failed_row_and_never_stops_the_loop(self) -> None:
        module = FakeSyncModule()
        module.tick = mock.Mock(side_effect=RuntimeError("boom"))
        said: list[str] = []
        with mock.patch.dict(sys.modules, {"vt_fake_sync": module}), \
                mock.patch.object(service, "STEPS", (("sync", "vt_fake_sync", "S"),)):
            code = service.loop(threading.Event(), interval=0, say=said.append, steps=("sync",), passes=1,
                                sync_inline=True)
        self.assertEqual(code, 0)
        self.assertIn("sync failed (RuntimeError: boom)", said[0])


# ---------------------------------------------------------------- vt serve


class ServeSyncTest(SyncCase):
    def serve(self, audience: str = "owner") -> Server:
        server = Server(self.tmp / f"serve-{audience}-{secrets.token_hex(3)}", audience=audience)
        self.addCleanup(server.close)
        return server

    def test_the_tick_runs_sync_too_but_never_export(self) -> None:
        self.assertEqual(vt_serve.TICK_STEPS, ("ingest", "apply", "state", "sync"))
        self.assertNotIn("export", vt_serve.TICK_STEPS)

    def test_sync_json_is_the_owners_and_holds_no_token(self) -> None:
        self.sign_in_state()
        token = json.loads(sync.account_path().read_text())["token"]
        sync.write_status(state="synced", text="Synced · 12:04", user=OWNER["email"], last_synced="2026-10-25T12:04:00Z")
        owner = self.serve("owner")
        status, headers, body = owner.request("GET", "/sync.json")
        self.assertEqual(status, 200)
        self.assertTrue(headers["content-type"].startswith("application/json"))
        doc = json.loads(body)
        self.assertEqual((doc["schema"], doc["state"], doc["user"]), ("vt-sync-status/1", "synced", OWNER["email"]))
        self.assertNotIn(token.encode(), body)
        status, _, body = self.serve("share").request("GET", "/sync.json")
        self.assertEqual(status, 404, "a share bundle has no sync status")
        self.assertNotIn(b"owner@example.com", body)

    def test_sync_json_says_signed_out_when_nothing_was_ever_written(self) -> None:
        status, _, body = self.serve().request("GET", "/sync.json")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["state"], "signed_out")

    def test_signin_checks_host_origin_token_and_json_like_every_act(self) -> None:
        server = self.serve()
        os.environ["VT_SERVER"] = self.dev.origin
        for kwargs, expected in (({"origin": "http://evil.example"}, 403), ({"origin": None}, 403), ({"token": None}, 403),
                                 ({"token": "wrong"}, 403), ({"host": "evil.example"}, 403),
                                 ({"content_type": "text/plain"}, 415)):
            with self.subTest(kwargs):
                status, body = server.act("signin", {}, **kwargs)
                self.assertEqual(status, expected, body)
        self.assertEqual(self.dev.calls, [], "none of them reached the server")
        self.assertFalse(sync.account_path().exists())

    def test_signin_on_a_share_bundle_is_refused(self) -> None:
        share = self.serve("share")
        os.environ["VT_SERVER"] = self.dev.origin
        status, body = share.act("signin", {})
        self.assertEqual(status, 403, body)
        self.assertEqual(self.dev.calls, [])

    def test_signin_starts_the_flow_in_a_thread_and_finishes_what_vt_login_does(self) -> None:
        self.use_engine()
        space = self.add_space()
        server = self.serve()
        os.environ["VT_SERVER"] = self.dev.origin
        self.dev.hold.clear()
        status, body = server.act("signin", {})
        self.assertEqual(status, 202, body)
        self.assertEqual((body["user_code"], body["url"]), ("ABCD-EFGH", f"{self.dev.origin}/device?user_code=ABCD-EFGH"))
        self.assertLessEqual(body["expires_in"], 600)
        waiting = self.status_file()["login"]
        self.assertEqual((waiting["state"], waiting["user_code"], waiting["url"]), ("waiting", "ABCD-EFGH", body["url"]))
        again_status, again = server.act("signin", {})
        self.assertEqual((again_status, again["user_code"]), (202, "ABCD-EFGH"), "one at a time: the same code")
        self.assertEqual(len(self.dev.paths("/api/auth/device/code")), 1)
        self.assertEqual(json.loads(server.request("GET", "/sync.json")[2])["login"]["state"], "waiting")
        self.dev.hold.set()
        sync._SIGNIN.thread.join(30)
        self.assertFalse(sync._SIGNIN.thread.is_alive())
        self.assertEqual(self.mode(sync.account_path()), 0o600)
        self.assertEqual(self.status_file()["login"]["state"], "done")
        self.assertEqual(json.loads(sync.owner_path().read_text())["user_id"], "AbC123")
        self.assertEqual(self.status_file()["state"], "synced")
        self.assertTrue((space / ".folder-sync.toml").is_file())
        status, body = server.act("signin", {})
        self.assertEqual(status, 409, body)

    def test_signin_by_another_person_fails_in_sync_json_and_signs_the_session_out(self) -> None:
        sync.write_json(sync.owner_path(), {"schema": "vt-sync-owner/1", "user_id": "AbC123", "email": OWNER["email"],
                                            "since": "2026-10-01T00:00:00Z"}, 0o600)
        self.dev.user = dict(SISTER)
        server = self.serve()
        os.environ["VT_SERVER"] = self.dev.origin
        status, _ = server.act("signin", {})
        self.assertEqual(status, 202)
        sync._SIGNIN.thread.join(30)
        login = self.status_file()["login"]
        self.assertEqual(login["state"], "failed")
        self.assertIn(f"spaces sync to {OWNER['email']}", login["why"])
        self.assertEqual(len(self.dev.revoked), 1)
        self.assertFalse(sync.account_path().exists())

    def test_signin_when_the_server_is_down_is_a_502_and_starts_no_thread(self) -> None:
        server = self.serve()
        os.environ["VT_SERVER"] = self.dev.origin
        self.dev.close()
        status, body = server.act("signin", {})
        self.assertEqual(status, 502, body)
        self.assertIsNone(sync._SIGNIN.thread)

    def test_a_revoked_machine_can_sign_in_again(self) -> None:
        self.sign_in_state()
        sync.write_auth("signed_out", "revoked")
        server = self.serve()
        os.environ["VT_SERVER"] = self.dev.origin
        status, body = server.act("signin", {})
        self.assertEqual(status, 202, body)
        sync._SIGNIN.thread.join(30)

    def test_a_waiting_login_that_has_expired_reads_failed(self) -> None:
        sync.write_status(state="signed_out", login={"state": "waiting", "user_code": "ABCD-EFGH", "url": "x",
                                                     "expires": "2020-01-01T00:00:00Z"})
        self.assertEqual(sync.status()["login"]["state"], "failed")


if __name__ == "__main__":
    unittest.main()
