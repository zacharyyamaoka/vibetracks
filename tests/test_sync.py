"""Built-in sync (``vibetracks/core/sync.py``): ``vt login``, ``vt logout``, ``vt sync``, the pass and what ``vt serve``
shows of it (sync-contract §4-§9; folder-sync PEP 0003 §3.5 for the sign-in).

    python3 -m pytest -q tests/test_sync.py          (from the repo root)

One stand-in, in this file: a folder-sync, a small Python script that records the argv and the environment it was given
and exits with the code a test chooses (0, 4, 75, 1). Besides ``init``, ``sync``, ``projects`` and ``status`` it speaks
the two verbs vt now runs for the sign-in: ``login --server S`` prints folder-sync's own first line ("To sign this
machine in, open <link> and approve the code <code> (it expires in 15 min).") and leaves ``~/.folder-sync/account.json``
(0600, ``folder-sync-account/1``) the way the real one does, and ``logout`` removes it. There is no vibetracks.dev here:
vt has no device flow, no session calls and no credential process of its own, so nothing in this file listens on a
port and nothing talks to a real server. Every test points HOME, USERPROFILE and VT_HOME at temporary folders and PATH
at an empty one, so the real ``~/.vibetracks``, ``~/vt`` and ``~/.folder-sync`` are never read or written.

What must hold:

- **The token stays in folder-sync's account.json (0600).** vt reads it only to name who is signed in. It is never in
  anything vt prints, in sync.json, in sync-auth.json, in any file under vt's home, or in what folder-sync is given.
- **The engine gets no credential process and no key.** ``FOLDER_SYNC_CREDENTIAL_PROCESS`` and every bucket-key variable
  are removed from its environment, even when the person's own environment sets them; folder-sync then signs every round
  with its own sign-in.
- **The owner check.** A sign-in as another user id on this computer account is refused (``vt login`` exits 2 and runs
  ``folder-sync logout``; the pass syncs nothing and says why), and nothing else changes.
- **The pass** gives ``signed_out``, ``offline`` (no engine, or exit 1 with its message), ``synced``, ``syncing`` (75)
  and ``signed_out`` again on exit 4; it adopts a sign-in made by hand with ``folder-sync login``.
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
import secrets
import shutil
import stat
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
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
#: Where ``folder-sync login --server`` is pointed. Nothing listens on port 9 and the stand-in never connects.
SERVER = "http://127.0.0.1:9"
#: What a sign-in made before any of these tests ran says it was signed in at (older than any "signed out" word).
LONG_AGO = "2026-01-01T00:00:00Z"


# ---------------------------------------------------------------- a folder-sync that records what it is given

FAKE_ENGINE = r'''#!{python}
import json, os, sys, time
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
                           "old_keys": [k for k in ("FOLDER_SYNC_ACCESS_KEY_ID", "FOLDER_SYNC_SECRET_ACCESS_KEY",
                                                    "FOLDER_SYNC_SESSION_TOKEN", "FOLDER_SYNC_ACCOUNT_ID",
                                                    "FOLDER_SYNC_ENDPOINT") if k in os.environ]}}) + "\n")
def folders():
    try:
        return json.load(open(os.path.join(here, "folders.json")))
    except OSError:
        return {{}}
def fs_folder():
    return os.path.join(os.environ["HOME"], ".folder-sync")
if verb == "version":
    print("folder-sync 0.0.0-test (fake/fake), built for the tests")
    sys.exit(0)
if verb == "login":
    # folder-sync's loginDevice: the code line first, then the wait, then account.json (0600) and the old session gone
    sys.stdout.reconfigure(encoding="utf-8")
    server = arg("--server")
    code = control.get("login.code", "ABCD-EFGH")
    print("To sign this machine in, open " + server + "/fs/device?user_code=" + code + " and approve the code " + code
          + " (it expires in 15 min).", flush=True)
    print("Waiting for the approval…", flush=True)
    hold = control.get("login.hold")
    if hold:
        deadline = time.time() + 60
        while not os.path.exists(hold) and time.time() < deadline:
            time.sleep(0.05)
    if control.get("login.exit"):
        sys.stderr.write(control.get("login.stderr", "login failed") + "\n")
        sys.exit(control["login.exit"])
    user = control.get("login.user", {owner})
    token = control.get("login.token") or "fs-" + os.urandom(12).hex()
    signed_in_at = control.get("login.at") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    os.makedirs(fs_folder(), exist_ok=True)
    path = os.path.join(fs_folder(), "account.json")
    fd = os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as handle:
        json.dump({{"schema": "folder-sync-account/1", "server": server, "token": token, "user": user,
                   "signed_in_at": signed_in_at}}, handle)
    os.replace(path + ".tmp", path)
    if os.path.exists(os.path.join(fs_folder(), "session.json")):
        os.remove(os.path.join(fs_folder(), "session.json"))
    print("Signed in as " + user["email"] + " at " + server + " (account root users/" + user["id"] + "/); kept in "
          + path + " (mode 0600).", flush=True)
    sys.exit(0)
if verb == "logout":
    path = os.path.join(fs_folder(), "account.json")
    if not os.path.exists(path):
        print("This machine was not signed in.")
        sys.exit(0)
    os.remove(path)
    if os.path.exists(os.path.join(fs_folder(), "session.json")):
        os.remove(os.path.join(fs_folder(), "session.json"))
    print("Signed out: " + path + " deleted, and its session on the server is deleted.")
    sys.exit(0)
if verb == "init":
    code = control.get("init_exit", 0)
    if code:
        sys.stderr.write(control.get("stderr", "init failed") + "\n")
        sys.exit(code)
    open(os.path.join(arg("--dir"), ".folder-sync.toml"), "w").write('project = "' + arg("--project") + '"\n')
    sys.exit(0)
if verb == "sync":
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
        self.path.write_text(FAKE_ENGINE.format(python=sys.executable, owner=json.dumps(OWNER)), encoding="utf-8")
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
    """A machine of its own: HOME, USERPROFILE and VT_HOME in a temp folder, an empty PATH and a folder-sync stand-in
    (``self.engine``; ``use_engine()`` points vt at it)."""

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
        for name in ("VT_FOLDER_SYNC", "VT_SERVER", "VT_ENGINE_BASE", *sync.ENGINE_DROPS):
            os.environ.pop(name, None)
        self.server = SERVER
        self.engine = Engine(self.tmp / "engine")
        sync._SIGNIN.thread = None
        sync._SIGNIN.login = None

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

    def sign_in_state(self, user: dict | None = None, at: str = LONG_AGO) -> str:
        """Sign in the way ``folder-sync login`` leaves a machine (``~/.folder-sync/account.json``, 0600), without
        running it: returns the token."""

        user = user or OWNER
        token = f"fs-pre-{secrets.token_hex(12)}"
        sync.write_json(sync.account_path(), {"schema": "folder-sync-account/1", "server": self.server, "token": token,
                                              "user": dict(user), "signed_in_at": at}, 0o600)
        return token

    def account_token(self) -> str:
        return json.loads(sync.account_path().read_text())["token"]

    def invoke(self, main, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def login(self, *extra: str) -> tuple[int, str, str]:
        """``vt login`` against the stand-in: nothing listens on :9, and the stand-in never connects."""

        return self.invoke(sync.login_main, "--server", self.server, *extra)

    def status_file(self) -> dict:
        return json.loads(sync.status_path().read_text())

    def mode(self, path: Path) -> int:
        return stat.S_IMODE(path.stat().st_mode)

    def everything_written(self) -> str:
        """Every file under vt's home, as one string (to prove a secret is in none of them)."""

        parts = []
        for path in sorted(self.vt_home.rglob("*")) if self.vt_home.exists() else []:
            if path.is_file():
                parts.append(path.read_text(errors="replace"))
        return "\n".join(parts)


# ---------------------------------------------------------------- vt login


@POSIX_ONLY
class LoginTest(SyncCase):
    def test_login_runs_folder_sync_login_and_sets_sync_up(self) -> None:
        self.use_engine()
        space = self.add_space()
        code, out, err = self.login()
        self.assertEqual(code, 0, err)
        calls = self.engine.calls()
        self.assertEqual([c["argv"] for c in calls if c["argv"][0] == "login"], [["login", "--server", self.server]])
        self.assertIn(f"Sign in to sync: open {self.server}/fs/device?user_code=ABCD-EFGH and approve the code ABCD-EFGH "
                      "(it expires in 15 min).", out)
        account = sync.read_account()
        self.assertEqual((account["schema"], account["server"], account["user"]),
                         ("folder-sync-account/1", self.server, OWNER))
        self.assertEqual(self.mode(sync.account_path()), 0o600)
        owner = json.loads(sync.owner_path().read_text())
        self.assertEqual((owner["schema"], owner["user_id"], owner["email"]), ("vt-sync-owner/1", "AbC123", OWNER["email"]))
        self.assertEqual(self.mode(sync.owner_path()), 0o600)
        self.assertEqual(cfg.read_config().person, OWNER["email"])
        self.assertEqual(json.loads(sync.auth_path().read_text())["state"], "ok")
        # sync is set up for the space, then one round runs
        init = [c["argv"] for c in calls if c["argv"][0] == "init"]
        self.assertEqual(init, [["init", "--project", "home", "--dir", str(space)]])
        # the first pass after a sign-in looks for this person's other machines at once
        self.assertEqual([c["argv"] for c in calls if c["argv"][0] == "sync"],
                         [["sync", "--once", "--discover", "--dir", str(space)]])
        self.assertTrue((space / ".folder-sync.toml").is_file())
        self.assertEqual(self.status_file()["state"], "synced")
        self.assertIn(f"vt login: signed in as {OWNER['email']}", out)

    def test_person_is_set_only_when_absent(self) -> None:
        self.use_engine()
        self.login()
        self.assertEqual(cfg.read_config().person, OWNER["email"])
        config = cfg.read_config()
        config.data["person"] = "someone-else@example.com"
        cfg.write_config(config)
        self.login()
        self.assertEqual(cfg.read_config().person, "someone-else@example.com", "a person already set is never replaced")

    def test_init_runs_once_per_space_missing_its_toml_and_a_round_each_time(self) -> None:
        self.use_engine()
        self.add_space("home")
        self.add_space("work")
        self.login()
        self.assertEqual(self.engine.verbs().count("init"), 2)
        self.assertEqual(self.engine.verbs().count("sync"), 2)
        self.login()
        self.assertEqual(self.engine.verbs().count("init"), 2, "a space that has its .folder-sync.toml is not set up twice")
        self.assertEqual(self.engine.verbs().count("sync"), 4)

    def test_another_user_is_refused_signed_out_and_nothing_changes(self) -> None:
        self.use_engine()
        self.add_space()
        self.login()
        self.assertEqual(self.mode(sync.owner_path()), 0o600)
        owner_before = sync.owner_path().read_bytes()
        config_before = cfg.config_path().read_bytes()
        calls_before = len(self.engine.calls())
        self.engine.control({"login.user": SISTER})
        code, out, err = self.login()
        self.assertEqual(code, 2, (out, err))
        self.assertIn(f"This computer account's spaces sync to {OWNER['email']}. To use Vibe Tracks as another person, "
                      "use your own computer account.", err)
        self.assertEqual([c["argv"] for c in self.engine.calls()[calls_before:]],
                         [["login", "--server", self.server], ["logout"]],
                         "the new session is signed out again, and no init or sync ran after it")
        self.assertFalse(sync.account_path().exists(), "no account.json for the refused person")
        self.assertEqual(sync.owner_path().read_bytes(), owner_before)
        self.assertEqual(cfg.config_path().read_bytes(), config_before)

    def test_the_same_user_signing_in_again_is_not_refused(self) -> None:
        self.use_engine()
        self.login()
        first = self.account_token()
        code, _, err = self.login()
        self.assertEqual(code, 0, err)
        self.assertNotEqual(self.account_token(), first, "a second sign-in replaces the session")
        self.assertEqual(self.engine.verbs().count("logout"), 0)

    def test_a_failed_folder_sync_login_exits_1_with_its_reason_and_writes_no_owner(self) -> None:
        self.use_engine()
        self.add_space()
        self.engine.control({"login.exit": 1, "login.stderr": "the sign-in was denied"})
        code, out, err = self.login()
        self.assertEqual(code, 1, (out, err))
        self.assertIn("vt login: the sign-in was denied", err)
        self.assertFalse(sync.owner_path().exists())
        self.assertFalse(sync.account_path().exists())
        self.assertEqual(self.engine.verbs(), ["login"], "nothing was set up or synced")

    def test_only_https_or_a_loopback_server_is_accepted(self) -> None:
        self.use_engine()
        for server in ("http://example.com", "ftp://127.0.0.1:1", "vibetracks.dev", "https://"):
            with self.subTest(server):
                code, _, err = self.invoke(sync.login_main, "--server", server)
                self.assertEqual(code, 1)
                self.assertIn("is not a Vibe Tracks server", err)
        self.assertEqual(self.engine.calls(), [], "folder-sync was never run for a server vt would not talk to")

    def test_no_engine_installed_is_exit_1_naming_the_install_command(self) -> None:
        # vt login installs the pinned engine itself (sync.ensure_engine); here the download has nowhere to come from
        os.environ["VT_ENGINE_BASE"] = "http://127.0.0.1:9/dl"
        code, out, err = self.login()
        self.assertEqual(code, 1, out)
        self.assertIn("vt sync engine --install", err)
        self.assertEqual(self.engine.calls(), [])

    def test_the_server_defaults_to_vt_server(self) -> None:
        self.use_engine()
        os.environ["VT_SERVER"] = self.server
        code, _, err = self.invoke(sync.login_main)
        self.assertEqual(code, 0, err)
        self.assertEqual([c["argv"] for c in self.engine.calls() if c["argv"][0] == "login"],
                         [["login", "--server", self.server]])

    def test_json_prints_one_document_and_no_token(self) -> None:
        self.use_engine()
        code, out, err = self.login("--json")
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        self.assertEqual((doc["signed_in"], doc["user"]["email"], doc["server"]), (True, OWNER["email"], self.server))
        self.assertNotIn(self.account_token(), out + err)
        self.assertIn("Sign in to sync: open", err, "the line the person acts on goes to stderr under --json")


# ---------------------------------------------------------------- vt logout


@POSIX_ONLY
class LogoutTest(SyncCase):
    def test_logout_runs_folder_sync_logout_and_stops_syncing(self) -> None:
        self.use_engine()
        self.login()
        token = self.account_token()
        code, out, err = self.invoke(sync.logout_main)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.engine.calls()[-1]["argv"], ["logout"])
        self.assertFalse(sync.account_path().exists())
        self.assertEqual(json.loads(sync.auth_path().read_text())["state"], "signed_out")
        self.assertEqual(self.status_file()["state"], "signed_out")
        self.assertFalse(sync.signed_in())
        self.assertTrue(sync.owner_path().exists(), "the owner is kept after a logout")
        self.assertNotIn(token, out + err)
        self.assertIn("signed out", out)

    def test_logout_when_not_signed_in_is_not_an_error(self) -> None:
        self.use_engine()
        code, out, _ = self.invoke(sync.logout_main)
        self.assertEqual(code, 0)
        self.assertIn("was not signed in", out)
        self.assertEqual(self.engine.calls(), [])

    def test_a_new_folder_sync_login_after_a_logout_signs_this_machine_in_again(self) -> None:
        self.use_engine()
        self.login()
        self.invoke(sync.logout_main)
        self.sign_in_state(at=LONG_AGO)
        self.assertFalse(sync.signed_in(), "an account.json older than the signed-out word is still signed out")
        self.sign_in_state(at=sync.stamp(sync._now() + timedelta(minutes=5)))
        self.assertTrue(sync.signed_in(), "a sign-in made after the word wins")
        self.assertEqual(sync.tick(config=cfg.read_config(), now=NOW)["state"], "synced")


# ---------------------------------------------------------------- the token stays put


@POSIX_ONLY
class TokenTest(SyncCase):
    def test_the_token_is_in_no_output_no_file_of_vts_and_no_engine_call(self) -> None:
        self.use_engine()
        self.add_space()
        said = []
        code, out, err = self.login()
        said += [out, err]
        token = self.account_token()
        said += list(self.invoke(sync.main, "now")[1:])
        said += list(self.invoke(sync.main)[1:])
        said += list(self.invoke(sync.main, "--json")[1:])
        said += list(self.invoke(sync.main, "engine")[1:])
        vt_init.init(person=OWNER["email"], no_scan=True)
        said += [json.dumps(vt_init.doctor())]
        said += list(self.invoke(sync.logout_main)[1:])
        self.assertEqual(code, 0)
        self.assertGreater(len(token), 8)
        everything = "\n".join(said) + self.everything_written() + json.dumps(self.engine.calls())
        self.assertNotIn(token, everything)
        for call in self.engine.calls():
            self.assertIsNone(call["cred"], call)
            self.assertEqual(call["old_keys"], [], call)

    def test_no_engine_call_ever_has_a_credential_process_or_a_key_even_when_the_environment_sets_them(self) -> None:
        self.use_engine()
        self.add_space()
        for name in sync.ENGINE_DROPS:
            os.environ[name] = "from-the-environment"
        self.assertEqual(self.login()[0], 0)
        self.invoke(sync.main, "now")
        self.invoke(sync.logout_main)
        self.assertGreaterEqual(len(self.engine.calls()), 5)
        for call in self.engine.calls():
            self.assertIsNone(call["cred"], call)
            self.assertEqual(call["old_keys"], [], call)
        self.assertNotIn("from-the-environment", json.dumps(self.engine.calls()))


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

    def test_vt_login_installs_the_pinned_engine_first_and_signs_in_with_it(self) -> None:
        """An engine older than the pin has no `folder-sync login` (PEP 0003), so vt login installs the pinned one and
        runs that: the person runs one command. A second sign-in finds it already pinned and downloads nothing."""

        os.environ["VT_ENGINE_BASE"] = self.downloads.origin
        code, out, err = self.invoke(sync.login_main, "--server", "http://127.0.0.1:9")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.downloads.hits, 1)
        self.assertEqual(sync.engine_path(), sync.installed_engine())
        self.assertIn("approve the code ABCD-EFGH", out)
        self.assertEqual(sync.read_account()["user"]["id"], "AbC123")
        sync.account_path().unlink()
        self.assertEqual(self.invoke(sync.login_main, "--server", "http://127.0.0.1:9")[0], 0)
        self.assertEqual(self.downloads.hits, 1, "the pinned engine was there already")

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

        from vibetracks import oslock

        self.vt_init_home()
        self.engine.control({"projects": []})
        self.vt_home.mkdir(parents=True, exist_ok=True)
        with open(self.vt_home / sync.PASS_LOCK_FILE, "a+", encoding="utf-8") as other:
            self.assertTrue(oslock.try_lock(other))                  # another process's pass holds it
            doc = self.tick()
            self.assertEqual((doc["state"], doc.get("busy")), ("syncing", True))
            self.assertEqual(self.engine.calls(), [], "nothing ran while the other pass held the lock")
            oslock.unlock(other)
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

    def test_a_clean_round_is_synced_and_the_engine_is_given_no_credential_process(self) -> None:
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
            self.assertIsNone(call["cred"], "folder-sync is its own credential process once it is signed in")
        self.assertEqual(self.engine.calls()[-1]["argv"], ["status", "--json"])
        self.assertIn(["init", "--project", "home", "--dir", str(space)], [c["argv"] for c in self.engine.calls()])

    def test_the_engine_environment_drops_the_credential_process_and_every_key_and_sets_nothing_else(self) -> None:
        before = dict(os.environ)
        for name in sync.ENGINE_DROPS:
            os.environ[name] = "x"
        env = sync.engine_env()
        self.assertEqual(env, before)
        self.assertFalse(set(sync.ENGINE_DROPS) & set(env))
        self.assertIn("FOLDER_SYNC_CREDENTIAL_PROCESS", sync.ENGINE_DROPS)

    def test_the_engine_is_given_no_credential_process_and_no_key(self) -> None:
        self.use_engine()
        self.add_space()
        self.sign_in_state()
        for name in sync.ENGINE_DROPS:
            os.environ[name] = "from-the-environment"
        self.tick()
        self.assertTrue(self.engine.calls())
        for call in self.engine.calls():
            self.assertIsNone(call["cred"], call)
            self.assertEqual(call["old_keys"], [], call)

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

    def test_a_sign_in_made_with_folder_sync_login_by_hand_is_adopted_and_synced(self) -> None:
        self.use_engine()
        space = self.add_space()
        self.sign_in_state()
        self.assertFalse(sync.owner_path().exists())
        doc = self.tick()
        self.assertEqual(doc["state"], "synced")
        owner = json.loads(sync.owner_path().read_text())
        self.assertEqual((owner["schema"], owner["user_id"], owner["email"]), ("vt-sync-owner/1", "AbC123", OWNER["email"]))
        self.assertEqual(self.mode(sync.owner_path()), 0o600)
        self.assertEqual(cfg.read_config().person, OWNER["email"])
        self.assertEqual(json.loads(sync.auth_path().read_text())["state"], "ok")
        self.assertIn(["sync", "--once", "--dir", str(space)], [c["argv"] for c in self.engine.calls()])

    def test_another_persons_sign_in_syncs_nothing_and_says_why(self) -> None:
        self.use_engine()
        self.add_space()
        sync.write_json(sync.owner_path(), {"schema": "vt-sync-owner/1", "user_id": "AbC123", "email": OWNER["email"],
                                            "since": "2026-10-01T00:00:00Z"}, 0o600)
        owner_before = sync.owner_path().read_bytes()
        self.sign_in_state(SISTER)
        doc = self.tick()
        self.assertEqual(doc["state"], "signed_out")
        self.assertEqual(doc["text"], sync.REFUSED_TEXT.format(email=OWNER["email"]))
        self.assertEqual(self.status_file()["text"], doc["text"])
        self.assertEqual(self.engine.calls(), [], "no folder-sync command runs for another person's sign-in")
        self.assertEqual(sync.owner_path().read_bytes(), owner_before)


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
        self.assertIn(f"account: {OWNER['email']} at {self.server}", out)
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

    def test_vts_own_device_flow_and_credential_process_are_gone(self) -> None:
        for name in ("credentials_main", "credential_argv", "installed_shim", "call", "begin_login", "await_approval",
                     "get_session", "complete_login", "sign_out_remote"):
            self.assertFalse(hasattr(sync, name), name)
        with self.assertRaises(SystemExit) as raised:
            sync.main(["credentials"])
        self.assertNotEqual(raised.exception.code, 0, "`vt sync credentials` is not a verb any more")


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
                         ("ok", f"signed in as {OWNER['email']} at {self.server}"))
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
                         ("files", "ingest", "apply", "state", "export", "sync"))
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

    def hold(self) -> Path:
        """Make the stand-in's ``login`` wait (so the page's sign-in is mid-wait); writing the returned file lets it go."""

        release = self.tmp / "release-login"
        self.engine.control({"login.hold": str(release)})
        self.addCleanup(lambda: release.write_text("go"))        # never leave the stand-in waiting out its 60 s
        return release

    def test_the_tick_runs_sync_too_but_never_export(self) -> None:
        self.assertEqual(vt_serve.TICK_STEPS, ("files", "ingest", "apply", "state", "sync"))
        self.assertNotIn("export", vt_serve.TICK_STEPS)

    def test_sync_json_is_the_owners_and_holds_no_token(self) -> None:
        token = self.sign_in_state()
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
        self.use_engine()
        server = self.serve()
        os.environ["VT_SERVER"] = self.server
        for kwargs, expected in (({"origin": "http://evil.example"}, 403), ({"origin": None}, 403), ({"token": None}, 403),
                                 ({"token": "wrong"}, 403), ({"host": "evil.example"}, 403),
                                 ({"content_type": "text/plain"}, 415)):
            with self.subTest(kwargs):
                status, body = server.act("signin", {}, **kwargs)
                self.assertEqual(status, expected, body)
        self.assertEqual(self.engine.calls(), [], "none of them reached folder-sync")
        self.assertFalse(sync.account_path().exists())

    def test_signin_on_a_share_bundle_is_refused(self) -> None:
        self.use_engine()
        share = self.serve("share")
        os.environ["VT_SERVER"] = self.server
        status, body = share.act("signin", {})
        self.assertEqual(status, 403, body)
        self.assertEqual(self.engine.calls(), [])

    def test_signin_starts_folder_sync_login_in_a_thread_and_finishes_what_vt_login_does(self) -> None:
        self.use_engine()
        space = self.add_space()
        release = self.hold()
        server = self.serve()
        os.environ["VT_SERVER"] = self.server
        status, body = server.act("signin", {})
        self.assertEqual(status, 202, body)
        self.assertEqual((body["user_code"], body["url"]), ("ABCD-EFGH", f"{self.server}/fs/device?user_code=ABCD-EFGH"))
        self.assertTrue(0 < body["expires_in"] <= 900, body)
        waiting = self.status_file()["login"]
        self.assertEqual((waiting["state"], waiting["user_code"], waiting["url"]), ("waiting", "ABCD-EFGH", body["url"]))
        again_status, again = server.act("signin", {})
        self.assertEqual((again_status, again["user_code"]), (202, "ABCD-EFGH"), "one at a time: the same code")
        logins = [c["argv"] for c in self.engine.calls() if c["argv"][0] == "login"]
        self.assertEqual(logins, [["login", "--server", self.server]], "the second call started no second login")
        self.assertEqual(json.loads(server.request("GET", "/sync.json")[2])["login"]["state"], "waiting")
        self.assertFalse(sync.account_path().exists(), "nothing is signed in while the code is not approved")
        release.write_text("go")
        sync._SIGNIN.thread.join(30)
        self.assertFalse(sync._SIGNIN.thread.is_alive())
        self.assertEqual(self.mode(sync.account_path()), 0o600)
        self.assertEqual(self.status_file()["login"]["state"], "done")
        self.assertEqual(json.loads(sync.owner_path().read_text())["user_id"], "AbC123")
        self.assertEqual(self.status_file()["state"], "synced")
        self.assertTrue((space / ".folder-sync.toml").is_file())
        self.assertIn(["sync", "--once", "--discover", "--dir", str(space)], [c["argv"] for c in self.engine.calls()])
        status, body = server.act("signin", {})
        self.assertEqual(status, 409, body)
        self.assertEqual(len([c for c in self.engine.calls() if c["argv"][0] == "login"]), 1)

    def test_signin_by_another_person_fails_in_sync_json_after_a_logout(self) -> None:
        self.use_engine()
        sync.write_json(sync.owner_path(), {"schema": "vt-sync-owner/1", "user_id": "AbC123", "email": OWNER["email"],
                                            "since": "2026-10-01T00:00:00Z"}, 0o600)
        self.engine.control({"login.user": SISTER})
        server = self.serve()
        os.environ["VT_SERVER"] = self.server
        status, _ = server.act("signin", {})
        self.assertEqual(status, 202)
        sync._SIGNIN.thread.join(30)
        login = self.status_file()["login"]
        self.assertEqual(login["state"], "failed")
        self.assertIn(f"spaces sync to {OWNER['email']}", login["why"])
        self.assertEqual(self.engine.verbs(), ["login", "logout"], "the refused session was signed out; nothing synced")
        self.assertFalse(sync.account_path().exists())

    def test_a_folder_sync_login_that_fails_is_login_failed_with_its_reason(self) -> None:
        self.use_engine()
        self.engine.control({"login.exit": 1, "login.stderr": "the sign-in was denied"})
        server = self.serve()
        os.environ["VT_SERVER"] = self.server
        status, _ = server.act("signin", {})
        self.assertEqual(status, 202)
        sync._SIGNIN.thread.join(30)
        login = self.status_file()["login"]
        self.assertEqual((login["state"], login["why"]), ("failed", "the sign-in was denied"))
        self.assertFalse(sync.owner_path().exists())

    def test_signin_without_an_engine_is_a_502_and_starts_no_thread(self) -> None:
        server = self.serve()
        os.environ["VT_SERVER"] = self.server
        os.environ["VT_ENGINE_BASE"] = "http://127.0.0.1:9/dl"     # the pinned engine can't be fetched either
        status, body = server.act("signin", {})
        self.assertEqual(status, 502, body)
        self.assertIn("vt sync engine --install", body["error"])
        self.assertIsNone(sync._SIGNIN.thread)

    def test_signin_on_a_machine_that_is_signed_in_is_a_409_and_runs_nothing(self) -> None:
        self.use_engine()
        self.sign_in_state()
        server = self.serve()
        os.environ["VT_SERVER"] = self.server
        status, body = server.act("signin", {})
        self.assertEqual(status, 409, body)
        self.assertEqual(self.engine.calls(), [])

    def test_a_signed_out_machine_can_sign_in_again(self) -> None:
        self.use_engine()
        self.sign_in_state()
        sync.write_auth("signed_out", "revoked")
        self.assertFalse(sync.signed_in())
        server = self.serve()
        os.environ["VT_SERVER"] = self.server
        status, body = server.act("signin", {})
        self.assertEqual(status, 202, body)
        sync._SIGNIN.thread.join(30)
        self.assertEqual(self.status_file()["login"]["state"], "done")
        self.assertTrue(sync.signed_in())

    def test_a_waiting_login_that_has_expired_reads_failed(self) -> None:
        sync.write_status(state="signed_out", login={"state": "waiting", "user_code": "ABCD-EFGH", "url": "x",
                                                     "expires": "2020-01-01T00:00:00Z"})
        self.assertEqual(sync.status()["login"]["state"], "failed")


if __name__ == "__main__":
    unittest.main()
