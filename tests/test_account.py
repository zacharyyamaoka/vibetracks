"""``vt login`` / ``vt publish`` / ``vt logout`` (PEP 0011a): each person's machines publish into that person's own
account, and nothing of one person ever lands in the other's.

    python3 -m pytest -q tests/test_account.py          (from the repo root)

Two people, two machines, two VT_HOME folders, fixture data only (``fixtures/accounts/README.md``): the owner
(``fixtures/spaces``) and the sister (``fixtures/accounts/sister``). The accounts server is a stand-in for Simple Hosted
Files' agent-link routes (its SPEC v2.8, as ``server/src/agent.ts`` implements them: meta, content, a PUT that needs
``If-Match``, 409 on a stale base, 404 for an expired or revoked link, 403 for a read-only one). The real server is
exercised end to end by ``worker/test/accounts-proof.mjs``.

What must hold:

- **The hard gate, both directions.** Each account ends up holding only its own person's tracks; a link to the other
  person's file binds nothing and sends nothing. ``crossing()`` lists every way that fails, and two mutations prove
  it can fail: dropping the account binding (``vt-mutation: the account binding``) and sharing one link store
  between the two homes (``vt-mutation: the per-person store``) each turn it red.
- **The pack is the export**, byte for byte, and passes the same leak scan: no machine id or name, path, or sid.
- **One writer online**: a file another machine wrote since is refused, never overwritten; ``vt login`` again takes
  it over. **Nothing changed, nothing sent.** An expired, revoked or read-only link is refused with what to do.
- The link store is per machine home, mode 0600, and never inside a space.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import os
import secrets
import shutil
import stat
import tempfile
import threading
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from vibetracks.core import account, export, rules, state

REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "fixtures"
NOW = "2026-10-09T19:00:00Z"
OWNER, SISTER = "owner@example.com", "sister@example.com"
OWNER_HOST, LAPTOP = "b55e9683-7854-4121-a56a-9bae7c3ab1da", "0f1e2d3c-4b5a-4968-8776-5a4b3c2d1e0f"
SISTER_HOST = "7c9e6679-7425-40de-944b-e07fc1f90ae7"
#: Strings only one person's data holds: an isolation check names whose byte crossed.
OWNERS_ONLY = ["side-project", "Side project", "fixture-robotics", "Fixture Robotics", "t-claim", "Claim fixture"]
SISTERS_ONLY = ["garden-beds", "Garden beds", "Piano practice", "beds_planted", "minutes_practised"]


# ---------------------------------------------------------------- a stand-in for Simple Hosted Files' agent links


class Accounts:
    """Files and links as Simple Hosted Files keeps them (SPEC v2.8): each file is one account's, each link one file's."""

    def __init__(self) -> None:
        self.files: dict[str, dict] = {}
        self.links: dict[str, dict] = {}
        self.puts: list[tuple[str, str]] = []
        self.lock = threading.Lock()
        handler = self._handler()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.origin = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def new_file(self, owner: str, name: str, app: str = "vibetracks") -> str:
        """What vibetracks.dev's Publish from a machine does first: the file, holding whose account it is in."""

        space, _, share = name.partition(".")
        placeholder = {"schema": "vt-pack/1", "account": owner, "share": f"{space}/{share}", "title": None,
                       "audience": {}, "files": {}}
        fid = f"f_{len(self.files) + 1:04d}"
        self.files[fid] = {"owner": owner, "name": name, "app": app, "version": 1,
                           "body": gzip.compress(json.dumps(placeholder).encode(), mtime=0)}
        return fid

    def new_link(self, fid: str, mode: str = "edit") -> str:
        token = secrets.token_urlsafe(32)
        self.links[token] = {"file": fid, "mode": mode, "live": True}
        return f"{self.origin}/a/{token}"

    def revoke(self, url: str) -> None:
        self.links[url.rsplit("/", 1)[1]]["live"] = False

    def pack(self, fid: str) -> dict:
        return json.loads(gzip.decompress(self.files[fid]["body"]))

    def write_as_another_machine(self, fid: str) -> None:
        """The same person's other machine publishing the same share: a valid pack, a newer version."""

        entry = self.files[fid]
        pack = json.loads(gzip.decompress(entry["body"]))
        pack["files"] = {"bundle.json": '{"schema": "vt-bundle/1", "from": "another machine"}'}
        entry["version"] += 1
        entry["body"] = gzip.compress(json.dumps(pack).encode(), mtime=0)

    def _handler(self):
        accounts = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:  # quiet
                pass

            def _resolve(self):
                parts = self.path.split("/")
                if len(parts) < 3 or parts[1] != "a":
                    return None, None
                link = accounts.links.get(parts[2])
                if not link or not link["live"]:
                    return None, None
                return link, "/".join(parts[3:])

            def _send(self, status: int, body: bytes, headers: dict[str, str] | None = None) -> None:
                self.send_response(status)
                for key, value in (headers or {"Content-Type": "application/json"}).items():
                    self.send_header(key, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _gone(self) -> None:
                self._send(404, b"This link has expired or was revoked.", {"Content-Type": "text/plain"})

            def do_GET(self) -> None:  # noqa: N802
                link, rest = self._resolve()
                if link is None:
                    return self._gone()
                entry = accounts.files[link["file"]]
                if rest == "meta":
                    body = {"name": entry["name"], "app": entry["app"], "version": entry["version"],
                            "contentType": "application/gzip", "mode": link["mode"],
                            "expiresAt": "2026-10-16T19:00:00.000Z", "filename": entry["name"] + ".vtpack.gz"}
                    return self._send(200, json.dumps(body).encode())
                if rest == "content":
                    return self._send(200, entry["body"], {"Content-Type": "application/gzip",
                                                           "X-Version": str(entry["version"])})
                return self._gone()

            def do_PUT(self) -> None:  # noqa: N802
                link, rest = self._resolve()
                if link is None or rest != "content":
                    return self._gone()
                data = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if link["mode"] != "edit":
                    return self._send(403, b'{"error": {"code": "read_only", "message": "This link is read-only"}}')
                base = (self.headers.get("If-Match") or "").strip().strip('"')
                if not base.isdigit():
                    return self._send(428, b'{"error": {"code": "precondition_required"}}')
                with accounts.lock:
                    entry = accounts.files[link["file"]]
                    if int(base) != entry["version"]:
                        return self._send(409, json.dumps({"error": {"code": "conflict", "head": {
                            "version": entry["version"]}}}).encode())
                    accounts.puts.append((link["file"], entry["owner"]))
                    if hashlib.sha256(data).digest() == hashlib.sha256(entry["body"]).digest():
                        return self._send(200, json.dumps({"version": entry["version"], "unchanged": True}).encode())
                    entry["version"] += 1
                    entry["body"] = data
                    return self._send(200, json.dumps({"version": entry["version"], "size": len(data)}).encode())

        return Handler


# ---------------------------------------------------------------- two people, two machines


class People(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        shutil.copytree(FIXTURES / "spaces", self.root / "owner" / "spaces")
        shutil.copytree(FIXTURES / "accounts" / "sister" / "home", self.root / "sister" / "spaces" / "home")
        self.owner_config = self.config("owner", {"home": OWNER_HOST, "work": OWNER_HOST})
        self.sister_config = self.config("sister", {"home": SISTER_HOST})
        self.accounts = Accounts()
        self.addCleanup(self.accounts.close)
        self.owner_file = self.accounts.new_file(OWNER, "home.me")
        self.sister_file = self.accounts.new_file(SISTER, "home.me")
        self.owner_link = self.accounts.new_link(self.owner_file)
        self.sister_link = self.accounts.new_link(self.sister_file)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def config(self, person: str, writers: dict[str, str]) -> Path:
        home = self.root / person / "vt-home"
        home.mkdir(parents=True)
        lines = [f'person = "{OWNER if person == "owner" else SISTER}"', 'home = "home"', 'tz = "UTC"']
        for space, writer in writers.items():
            lines += [f"[spaces.{space}]", f'path = "{(self.root / person / "spaces" / space).as_posix()}"',
                      f'writer = "{writer}"']
        path = home / "config.toml"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def ctx(self, who: str, module=account) -> state.Context:
        config, host = (self.owner_config, OWNER_HOST) if who == "owner" else (self.sister_config, SISTER_HOST)
        return export.context(config, NOW, host)

    def unpacked(self, fid: str) -> dict[str, bytes]:
        files = self.accounts.pack(fid)["files"]
        return {path: (value.encode("utf-8") if isinstance(value, str) else __import__("base64").b64decode(value["base64"]))
                for path, value in files.items()}

    def crossing(self, module=account) -> list[str]:
        """Every way the two people's data crossed, with this ``account`` module (empty: the hard gate holds).

        Each machine binds a link and publishes; then each one's link is tried on the other machine."""

        failures: list[str] = []
        owner, sister = self.ctx("owner"), self.ctx("sister")
        for who, ctx, link in (("owner", owner, self.owner_link), ("sister", sister, self.sister_link)):
            try:
                module.login(ctx, link)
            except module.AccountError as error:
                failures.append(f"{who} could not bind their own link: {error}")
        # the wrong link on each machine: the sister's link pasted on the owner's laptop, and the other way round
        for who, ctx, link in (("owner", owner, self.sister_link), ("sister", sister, self.owner_link)):
            try:
                module.login(ctx, link)
                failures.append(f"{who}'s machine bound the other person's link")
            except module.AccountError:
                pass
        for who, ctx in (("owner", owner), ("sister", sister)):
            for row in module.publish(ctx):
                if row["status"] not in ("done", "unchanged"):
                    failures.append(f"{who}'s publish was {row['status']}: {row.get('text')}")
        for fid, whose, foreign in ((self.owner_file, "owner", SISTERS_ONLY), (self.sister_file, "sister", OWNERS_ONLY)):
            text = gzip.decompress(self.accounts.files[fid]["body"]).decode("utf-8")
            crossed = [s for s in foreign if s in text]
            if crossed:
                failures.append(f"the {whose}'s account holds the other person's {crossed}")
        for fid, owner_email in ((self.owner_file, OWNER), (self.sister_file, SISTER)):
            writers = {person for f, person in self.accounts.puts if f == fid}
            if writers - {owner_email}:
                failures.append(f"{fid} was written into an account that is not its owner's: {writers}")
        return failures


def mutant(replacements: list[tuple[str, str]]) -> types.ModuleType:
    """``vibetracks.core.account`` with its source changed in memory only (each old text must be there)."""

    source = Path(account.__file__).read_text(encoding="utf-8")
    for old, new in replacements:
        assert old in source, f"the mutation's target moved: {old!r}"
        source = source.replace(old, new)
    module = types.ModuleType("vibetracks.core.account_mutant")
    module.__package__ = "vibetracks.core"
    module.__file__ = account.__file__
    exec(compile(source, "account_mutant.py", "exec"), module.__dict__)  # noqa: S102 - the repo's own source
    return module


class HardGateTest(People):
    def test_each_person_publishes_into_their_own_account_only_both_directions(self) -> None:
        self.assertEqual(self.crossing(), [])
        owner_pack, sister_pack = self.accounts.pack(self.owner_file), self.accounts.pack(self.sister_file)
        self.assertEqual((owner_pack["account"], owner_pack["share"]), (OWNER, "home/me"))
        self.assertEqual((sister_pack["account"], sister_pack["share"]), (SISTER, "home/me"))
        owner_state = json.loads(owner_pack["files"]["state.json"])
        sister_state = json.loads(sister_pack["files"]["state.json"])
        self.assertIn("side-project", [t["id"] for t in owner_state["tracks"]])
        self.assertEqual(sorted(t["id"] for t in sister_state["tracks"]), ["garden-beds", "piano"])

    def test_the_wrong_link_binds_nothing_and_sends_nothing(self) -> None:
        for who, link, whose in (("owner", self.sister_link, SISTER), ("sister", self.owner_link, OWNER)):
            ctx = self.ctx(who)
            with self.assertRaises(account.AccountError) as raised:
                account.login(ctx, link)
            self.assertIn(f"{whose}'s account", str(raised.exception))
            self.assertIn("nothing was changed", str(raised.exception))
            self.assertEqual(account.read_store(account.store_path(ctx))["links"], {})
        self.assertEqual(self.accounts.puts, [])

    def test_mutation_dropping_the_account_binding_lets_data_cross(self) -> None:
        broken = mutant([("if not admits(share, account):  # vt-mutation: the account binding at login", "if False:"),
                         ("if not admits(share, account):  # vt-mutation: the account binding at publish", "if False:")])
        failures = self.crossing(broken)
        self.assertTrue(failures, "the hard gate stayed green with the account binding removed")
        self.assertTrue(any("bound the other person's link" in f for f in failures), failures)

    def test_mutation_one_store_for_both_homes_turns_the_gate_red(self) -> None:
        shared = self.root / "one-store-for-everyone"
        broken = mutant([("    return (ctx.local_dir or vt_state.config_dir()) / STORE",
                          f"    return Path({str(shared)!r}) / STORE")])
        failures = self.crossing(broken)
        self.assertTrue(failures, "the hard gate stayed green with one link store for both people")


class PackTest(People):
    def test_the_pack_is_the_export_byte_for_byte_and_passes_the_leak_scan(self) -> None:
        for who, link, fid in (("owner", self.owner_link, self.owner_file), ("sister", self.sister_link, self.sister_file)):
            ctx = self.ctx(who)
            account.login(ctx, link)
            [row] = account.publish(ctx)
            self.assertEqual(row["status"], "done", row)
            share = export.find_share(export.load_shares(ctx)[0], "home/me")
            built = export.build(ctx, share)
            files = self.unpacked(fid)
            self.assertEqual(files, built.files)
            self.assertEqual(export.scan(export.Built(share, files), built.secrets), [])
            text = gzip.decompress(self.accounts.files[fid]["body"]).decode("utf-8")
            for secret in (OWNER_HOST, LAPTOP, SISTER_HOST, str(self.root)):
                self.assertNotIn(secret, text, f"{who}'s pack carries {secret!r}")
            # an absolute path as the export's scan reads one (evidence/home/… is a space named home, not a path)
            self.assertIsNone(export.ABSOLUTE.search(text.replace("\\n", "\n").replace('\\"', '"')), who)

    def test_a_planted_path_refuses_the_publish_and_sends_nothing(self) -> None:
        ctx = self.ctx("sister")
        account.login(ctx, self.sister_link)
        note = self.root / "sister/spaces/home/tracks/piano.md"
        note.write_text(note.read_text(encoding="utf-8").replace("vibe-title: Piano practice",
                                                                  "vibe-title: Piano /home/someone-real/x"), "utf-8")
        [row] = account.publish(ctx)
        self.assertEqual(row["status"], "refused")
        self.assertIn("absolute path", json.dumps(row["findings"]))
        self.assertEqual(self.accounts.puts, [])


class PublishTest(People):
    def test_nothing_changed_nothing_sent_and_a_change_is_one_new_version(self) -> None:
        ctx = self.ctx("sister")
        account.login(ctx, self.sister_link)
        self.assertEqual(account.publish(ctx)[0]["status"], "done")
        self.assertEqual(account.publish(export.context(self.sister_config, "2026-10-09T19:05:00Z", SISTER_HOST))[0]
                         ["status"], "unchanged")
        self.assertEqual(len(self.accounts.puts), 1)
        series = self.root / "sister/spaces/home/producers/piano/kpi_series.jsonl"
        with series.open("a", encoding="utf-8") as handle:
            handle.write('{"schema": "vt-kpi-point/1", "kpi": "minutes_practised", "t": "2026-10-09T18:00:00Z", '
                         '"status": "measured", "value": 31}\n')
        [row] = account.publish(ctx)
        self.assertEqual((row["status"], row["version"]), ("done", 3))
        self.assertEqual(len(self.accounts.puts), 2)

    def test_one_writer_online_a_file_another_machine_wrote_is_refused_until_login_again(self) -> None:
        ctx = self.ctx("owner")
        account.login(ctx, self.owner_link)
        self.assertEqual(account.publish(ctx)[0]["status"], "done")
        self.accounts.write_as_another_machine(self.owner_file)
        [row] = account.publish(ctx)
        self.assertEqual(row["status"], "refused")
        self.assertIn("another machine publishes this share too", row["text"])
        account.login(ctx, self.owner_link)            # the take-over
        self.assertEqual(account.publish(ctx)[0]["status"], "done")
        self.assertEqual(self.accounts.pack(self.owner_file)["account"], OWNER)

    def test_expired_revoked_and_read_only_links_are_refused_with_what_to_do(self) -> None:
        ctx = self.ctx("owner")
        read_only = self.accounts.new_link(self.owner_file, mode="read")
        with self.assertRaises(account.AccountError) as raised:
            account.login(ctx, read_only)
        self.assertIn("read-only", str(raised.exception))
        account.login(ctx, self.owner_link)
        self.accounts.revoke(self.owner_link)
        [row] = account.publish(ctx)
        self.assertEqual(row["status"], "refused")
        self.assertIn("expired or was revoked", row["text"])
        with self.assertRaises(account.AccountError):
            account.login(ctx, self.owner_link)
        with self.assertRaises(account.AccountError):
            account.Link("https://accounts.example.com/files/123")

    def test_a_link_for_another_app_or_another_name_is_refused(self) -> None:
        ctx = self.ctx("owner")
        other_app = self.accounts.new_link(self.accounts.new_file(OWNER, "home.me", app="aruco-studio"))
        other_share = self.accounts.new_link(self.accounts.new_file(OWNER, "home.nope"))
        for link, words in ((other_app, "another app"), (other_share, "no share home/nope")):
            with self.assertRaises(account.AccountError) as raised:
                account.login(ctx, link)
            self.assertIn(words, str(raised.exception))

    def test_a_share_that_stops_admitting_the_account_stops_publishing(self) -> None:
        ctx = self.ctx("sister")
        account.login(ctx, self.sister_link)
        share = self.root / "sister/spaces/home/shares/me.yaml"
        share.write_text(share.read_text(encoding="utf-8").replace("sister@example.com", "someone@example.com"), "utf-8")
        [row] = account.publish(ctx)
        self.assertEqual(row["status"], "refused")
        self.assertIn("no longer shared with sister@example.com", row["text"])


class StoreAndCommandTest(People):
    def test_the_store_is_per_machine_home_private_and_outside_every_space(self) -> None:
        for who, link in (("owner", self.owner_link), ("sister", self.sister_link)):
            ctx = self.ctx(who)
            account.login(ctx, link)
            path = account.store_path(ctx)
            self.assertEqual(path.parent, (self.root / who / "vt-home"))
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(list(account.read_store(path)["links"]), ["home/me"])
            self.assertEqual(account.read_store(path)["links"]["home/me"]["url"], link)
        stores = sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("accounts.json"))
        self.assertEqual(stores, ["owner/vt-home/accounts.json", "sister/vt-home/accounts.json"])

    def test_the_commands_print_what_happened_and_never_the_token(self) -> None:
        args = ["--config", str(self.sister_config), "--host-id", SISTER_HOST, "--now", NOW]
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(account.login_main([self.sister_link, *args]), 0)
            self.assertEqual(account.publish_main(args), 0)
            self.assertEqual(account.publish_main(["--json", *args]), 0)
            self.assertEqual(account.logout_main(args), 0)
            self.assertEqual(account.publish_main(args), 0)
        text = out.getvalue() + err.getvalue()
        self.assertIn("now publishes home/me into sister@example.com's account", text)
        self.assertIn("vt publish home/me: done", text)
        self.assertIn('"status": "unchanged"', text)
        self.assertIn("forgot 1 link(s)", text)
        self.assertIn("no share is linked on this machine", text)
        self.assertNotIn(self.sister_link.rsplit("/", 1)[1], text, "a command printed the link's token")
        self.assertEqual(rules.parse_ts(NOW).year, 2026)


if __name__ == "__main__":
    unittest.main()
