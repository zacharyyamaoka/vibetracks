"""``vt serve`` (vibetracks/views, PEP 0011 §6): the bundle and its refs out, ``POST act/<verb>`` in.

Served from the committed fixture bundle (fixtures/expected/bundle) and spaces (fixtures/spaces), copied into a
temporary folder so a test can change the bundle's capabilities. Every write lands in a temporary spool.

What must hold:
- the page carries this launch's token; the bundle, track files and f/ refs are served as files, nothing computed;
- an f/ ref never leaves its space (dot segments, encoded dots, a symlink out) and a share bundle has no f/ at all;
- the retired computed routes answer 404 on this path;
- a write needs the token AND this server's Origin AND a loopback Host AND the bundle's capability; then it is one
  vt-record/1 spool file, valid against the strict schema, stamped as the person ``via: page``;
- a vt serve started inside an agent session (the adapter names its session variable) still stamps a click as the
  person; the same click with the variable left set would carry the agent (the clearing is what makes it pass).
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from vibetracks.core import schema
from vibetracks.spec import registry
from vibetracks.views import act
from vibetracks.views.config import load
from vibetracks.views.serve import TOKEN_HEADER, serve

REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "fixtures"
HOST = "b55e9683-7854-4121-a56a-9bae7c3ab1da"
PERSON = "owner@example.com"


class Server:
    """One vt serve over a copy of the fixture bundle, on an OS-chosen loopback port."""

    def __init__(self, root: Path, capabilities: dict | None = None, audience: str = "owner",
                 session_names: list[tuple[str, str]] | None = None, host: str = HOST, spool: Path | None = None,
                 spaces: list[str] | None = None):
        self.bundle = root / "bundle"
        shutil.copytree(FIXTURES / "expected" / "bundle", self.bundle)
        data = json.loads((self.bundle / "bundle.json").read_text(encoding="utf-8"))
        if capabilities is not None:
            data["capabilities"] = capabilities
        data["audience"] = {"kind": audience}
        (self.bundle / "bundle.json").write_text(json.dumps(data), encoding="utf-8")
        self.spool = spool or root / "spool"
        self.config = load(home=root / "vthome", bundle=str(self.bundle), spool=str(self.spool),
                           spaces=spaces or [f"home={FIXTURES / 'spaces' / 'home'}",
                                             f"work={FIXTURES / 'spaces' / 'work'}"],
                           person=PERSON, host=host, host_json=root / "no-host.json")
        self.httpd, self.served = serve(self.config, 0, session_names=session_names)
        self.port = self.served.port
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()

    def request(self, method: str, path: str, body: bytes | None = None, headers: dict | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            all_headers = {"Host": f"127.0.0.1:{self.port}"}
            all_headers.update(headers or {})
            conn.request(method, path, body=body, headers=all_headers)
            response = conn.getresponse()
            return response.status, {k.lower(): v for k, v in response.getheaders()}, response.read()
        finally:
            conn.close()

    def act(self, verb: str, payload: dict, *, token: str | None = "ok", origin: str | None = "ok",
            host: str | None = None, content_type: str = "application/json"):
        headers = {"Content-Type": content_type}
        if token is not None:
            headers[TOKEN_HEADER] = self.served.token if token == "ok" else token
        if origin is not None:
            headers["Origin"] = f"http://127.0.0.1:{self.port}" if origin == "ok" else origin
        if host is not None:
            headers["Host"] = host
        status, _, raw = self.request("POST", f"/act/{verb}", json.dumps(payload).encode("utf-8"), headers)
        return status, json.loads(raw or b"{}")

    def spooled(self) -> list[dict]:
        if not self.spool.is_dir():
            return []
        return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(self.spool.glob("*.jsonl"))]


class ServeCase(unittest.TestCase):
    capabilities: dict | None = None
    audience = "owner"

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.server = Server(self.root, self.capabilities, self.audience)
        self.addCleanup(self.server.close)


class ReadTest(ServeCase):
    def test_the_page_carries_this_launchs_token(self) -> None:
        status, headers, body = self.server.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(f'<meta name="vt-token" content="{self.server.served.token}">'.encode(), body)
        self.assertIn(b"static/bundle.js", body, "the page reads the bundle")
        other = Server(self.root / "second")
        self.addCleanup(other.close)
        self.assertNotEqual(other.served.token, self.server.served.token, "a token per launch")

    def test_bundle_files_are_served_as_written_and_revalidate(self) -> None:
        for name in ("bundle.json", "state.json", "tracks/t-claim.json"):
            status, headers, body = self.server.request("GET", f"/{name}")
            self.assertEqual(status, 200, name)
            self.assertEqual(body, (self.server.bundle / name).read_bytes(), name)
            again, _, empty = self.server.request("GET", f"/{name}", headers={"If-None-Match": headers["etag"]})
            self.assertEqual((again, empty), (304, b""), name)

    def test_f_refs_map_to_the_space_files(self) -> None:
        refs = json.loads((self.server.bundle / "tracks" / "t-claim.json").read_text())["refs"]
        status, headers, body = self.server.request("GET", "/" + refs["readme"])
        self.assertEqual(status, 200)
        self.assertEqual(body, (FIXTURES / "spaces/work/tracks/t-claim/README.md").read_bytes())
        self.assertTrue(headers["content-type"].startswith("text/markdown"))
        status, headers, _ = self.server.request("GET", "/" + refs["tabs"][0]["ref"])
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("content-security-policy"), "sandbox allow-scripts",
                         "a producer's page runs in an opaque origin, even opened on its own")
        status, _, body = self.server.request("GET", "/" + refs["kpi"][0]["series"], headers={"Range": "bytes=0-9"})
        self.assertEqual((status, len(body)), (206, 10))
        status, _, _ = self.server.request("GET", "/f/home/0f1e2d3c-4b5a-4968-8776-5a4b3c2d1e0f/events/"
                                                  "0f1e2d3c-4b5a-4968-8776-5a4b3c2d1e0f/live.json")
        self.assertEqual(status, 200, "a peer's synced copy is read from hosts/<peer>/")

    def test_an_f_ref_never_leaves_its_space(self) -> None:
        outside = self.root / "secret.md"
        outside.write_text("secret", encoding="utf-8")
        space = self.root / "space"
        shutil.copytree(FIXTURES / "spaces" / "work", space)
        (space / "tracks" / "link.md").symlink_to(outside)
        self.server.config.spaces["link"] = type(self.server.config.spaces["work"])("link", space.resolve(), HOST)
        for path in ("/f/work/self/../../../secret.md", "/f/work/self/%2e%2e/%2e%2e/secret.md",
                     "/f/work/self/tracks/%2E%2E/space.yaml", "/f/work/self//tracks/t-busy.md",
                     "/f/work/self/tracks\\t-busy.md", "/f/link/self/tracks/link.md", "/f/nope/self/space.yaml",
                     "/f/work/not-a-host/space.yaml", "/f/work/self/space.yaml%00.md", "/f/work/self/tracks"):
            status, _, body = self.server.request("GET", path)
            self.assertIn(status, (403, 404), path)
            self.assertNotIn(b"secret", body, path)
        status, _, _ = self.server.request("GET", "/f/work/self/space.yaml")
        self.assertEqual(status, 200, "the same space's own files still serve")

    def test_the_computed_routes_are_retired_here(self) -> None:
        for path in ("/projection", "/media/abc?rev=1", "/kpi/doc?track=t-claim", "/kpi/slice?track=t-claim&kpi=sppm",
                     "/kpi/runs?track=t-claim", "/home/doc", "/home/track?id=t-claim", "/needs", "/roadmap/doc",
                     "/trackfile?track=t-claim&kind=readme", "/spec/doc?track=t-claim", "/spec/tracks", "/home/"):
            status, _, _ = self.server.request("GET", path)
            self.assertEqual(status, 404, path)
        for path in ("/tracks/t-claim/title", "/projects/x/name", "/spec-run"):
            status, _, _ = self.server.request("POST", path, b"{}", {"Content-Type": "application/json"})
            self.assertEqual(status, 404, path)

    def test_another_host_name_is_refused(self) -> None:
        status, _, _ = self.server.request("GET", "/bundle.json", headers={"Host": f"evil.example:{self.server.port}"})
        self.assertEqual(status, 403, "a DNS-rebinding name never reads the bundle")
        status, _, _ = self.server.request("GET", "/bundle.json", headers={"Host": f"localhost:{self.server.port}"})
        self.assertEqual(status, 200)


class WriteTest(ServeCase):
    def test_a_write_needs_the_token(self) -> None:
        payload = {"track": "t-needs", "need": "n-blocking", "choice": "recommended"}
        for token in (None, "", "not-the-token"):
            status, body = self.server.act("answer", payload, token=token)
            self.assertEqual(status, 403, token)
            self.assertIn("token", body["error"])
        self.assertEqual(self.server.spooled(), [])

    def test_a_write_needs_this_servers_origin_and_host(self) -> None:
        payload = {"track": "t-needs", "need": "n-blocking", "choice": "recommended"}
        port = self.server.port
        for origin in (None, "null", "https://evil.example", f"http://127.0.0.1:{port + 1}", f"http://evil.example:{port}"):
            status, _ = self.server.act("answer", payload, origin=origin)
            self.assertEqual(status, 403, origin)
        status, _ = self.server.act("answer", payload, host=f"evil.example:{port}")
        self.assertEqual(status, 403)
        status, _ = self.server.act("answer", payload, content_type="text/plain")
        self.assertEqual(status, 415)
        self.assertEqual(self.server.spooled(), [])

    def test_an_answer_is_one_valid_record_stamped_as_the_person(self) -> None:
        status, body = self.server.act("answer", {"track": "t-needs", "need": "n-blocking", "choice": "option",
                                                  "option": "soft"})
        self.assertEqual(status, 202, body)
        [record] = self.server.spooled()
        self.assertEqual(schema.validator("vt-record-1").errors(record), [])
        self.assertEqual(record["type"], "answer")
        self.assertEqual(record["of"], {"kind": "need", "track": "t-needs", "id": "n-blocking"})
        self.assertEqual(record["by"], {"person": PERSON, "via": "page"})
        self.assertEqual(record["host"], HOST)
        self.assertEqual(body["record"], record["id"])
        self.assertTrue((self.server.spool / f"{record['id']}.jsonl").is_file())

    def test_unknown_targets_and_bad_fields_are_refused(self) -> None:
        cases = [("answer", {"track": "t-needs", "need": "nope", "choice": "recommended"}, 404),
                 ("answer", {"track": "nope", "need": "n-blocking", "choice": "recommended"}, 404),
                 ("answer", {"track": "t-needs", "need": "n-blocking", "choice": "loudly"}, 400),
                 ("answer", {"track": "t-needs", "need": "n-blocking", "choice": "recommended", "cmd": "rm"}, 400),
                 ("accept", {"track": "t-needs", "record": "rec-not-a-proposal"}, 404),
                 ("set", {"track": "t-busy", "key": "vibe-kpi", "value": ["producers/x"]}, 400),
                 ("set", {"track": "t-busy", "key": "vibe-title", "value": "two\nlines"}, 400),
                 ("set", {"track": "t-busy", "key": "vibe-title", "value": "   "}, 400)]
        for verb, payload, want in cases:
            status, body = self.server.act(verb, payload)
            self.assertEqual(status, want, (verb, payload, body))
        self.assertEqual(self.server.spooled(), [])

    def test_accepting_a_proposal_and_renaming_spool_their_records(self) -> None:
        status, body = self.server.act("accept", {"track": "t-needs", "record": "rec-fixture-0009"})
        self.assertEqual(status, 202, body)
        note = FIXTURES / "spaces" / "work" / "tracks" / "t-busy.md"
        status, body = self.server.act("set", {"track": "t-busy", "key": "vibe-title", "value": "  Busy, renamed  "})
        self.assertEqual(status, 202, body)
        accept, edit = sorted(self.server.spooled(), key=lambda r: r["type"])
        self.assertEqual(accept["of"], {"kind": "record", "id": "rec-fixture-0009"})
        self.assertEqual(edit["value"], "  Busy, renamed  ", "stored exactly as typed, never trimmed")
        self.assertEqual(edit["base"], hashlib.sha256(note.read_bytes()).hexdigest())
        for record in (accept, edit):
            self.assertEqual(schema.validator("vt-record-1").errors(record), [])

    def test_ack_takes_its_target_as_an_object(self) -> None:
        sid = "claude-code:11111111-0000-4000-8000-000000000005"
        status, body = self.server.act("ack", {"track": "t-openask", "of": {"kind": "ask", "sid": sid,
                                                                            "ask": "toolu_fix0005000003"}})
        self.assertEqual(status, 202, body)
        status, body = self.server.act("ack", {"track": "t-openask", "of": f"ask:{sid}"})
        self.assertEqual(status, 400, "a joined string cannot be split (a subagent's sid holds a /)")

    def test_other_methods_are_refused(self) -> None:
        status, _, _ = self.server.request("PUT", "/act/answer", b"{}", {"Content-Type": "application/json"})
        self.assertEqual(status, 405)


class CapabilityTest(ServeCase):
    capabilities = {"rename": True}

    def test_a_verb_without_its_capability_is_refused_even_with_the_token(self) -> None:
        status, body = self.server.act("answer", {"track": "t-needs", "need": "n-blocking", "choice": "recommended"})
        self.assertEqual(status, 403, body)
        self.assertIn("'answer'", body["error"])
        status, _ = self.server.act("set", {"track": "t-busy", "key": "vibe-goal", "value": "x"})
        self.assertEqual(status, 403, "a goal is edit, not rename")
        status, _ = self.server.act("set", {"track": "t-busy", "key": "vibe-title", "value": "Busy"})
        self.assertEqual(status, 202, "rename alone allows the title")
        for verb in ("rerun", "stop", "accept", "reject"):
            status, _ = self.server.act(verb, {"track": "t-busy"})
            self.assertEqual(status, 403, verb)
        status, _, _ = self.server.request("GET", "/processes")
        self.assertEqual(status, 404, "no processes capability, no process list")


class ShareTest(ServeCase):
    audience = "share"

    def test_a_share_bundle_grants_nothing_and_has_no_f_refs(self) -> None:
        status, body = self.server.act("answer", {"track": "t-needs", "need": "n-blocking", "choice": "recommended"})
        self.assertEqual(status, 403, "a share is view-only whatever its capabilities say")
        status, _, _ = self.server.request("GET", "/f/work/self/tracks/t-claim/README.md")
        self.assertEqual(status, 404)
        status, _, raw = self.server.request("GET", "/health")
        self.assertEqual(json.loads(raw)["capabilities"], {k: False for k in json.loads(raw)["capabilities"]})


class ProcessesTest(ServeCase):
    def test_processes_name_act_stop_and_a_rerun_without_a_spec_is_404(self) -> None:
        with tempfile.TemporaryDirectory() as spec_home, mock.patch.dict(os.environ, {"VIBETRACKS_SPEC_HOME": spec_home}):
            registry.create({"id": registry.new_id(), "kind": "spec-run", "label": "Busy · unit · headless",
                             "track": "t-busy", "state": "passed", "started_at": registry.now_iso(), "ended_at": None,
                             "pid": None, "log_url": "spec/log?track=t-busy&process=x", "results_url": None,
                             "cancel": {"route": "spec-run", "body": {"track": "t-busy", "action": "cancel"}}})
            status, _, raw = self.server.request("GET", "/processes")
            self.assertEqual(status, 200)
            [row] = json.loads(raw)
            self.assertEqual(row["cancel"], {"route": "act/stop", "body": {"track": "t-busy", "process": row["id"]}})
        status, body = self.server.act("rerun", {"track": "t-busy", "suite": "all"})
        self.assertEqual(status, 404, body)
        self.assertIn("vibe-spec", body["error"])
        status, body = self.server.act("stop", {"track": "t-busy"})
        self.assertEqual(status, 409, body)

    def test_a_rerun_starts_only_suites_the_note_declares(self) -> None:
        space = self.root / "spec-space"
        shutil.copytree(FIXTURES / "spaces" / "work", space)
        note = space / "tracks" / "t-busy.md"
        # WHY a repo of its own: a note in a space names the repo its suites run in (vibe-spec.repo, PEP 0011), found
        # through config.toml's [repos], never from where the note lives (core lane D's spec/config.py)
        text = note.read_text(encoding="utf-8").replace(
            "vibe-track: 1\n", "vibe-track: 1\nvibe-spec:\n  repo: local/spec-repo\n  suites:\n"
            "    unit: {runner: unittest, start: tests, title: Unit}\n", 1)
        note.write_text(text, encoding="utf-8")
        repo = self.root / "spec-repo"
        (repo / "tests").mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        vt_home = self.root / "spec-vthome"
        vt_home.mkdir()
        (vt_home / "config.toml").write_text(f'[repos]\n"local/spec-repo" = {json.dumps(str(repo.resolve()))}\n',
                                             encoding="utf-8")
        self.server.config.spaces["work"] = type(self.server.config.spaces["work"])("work", space.resolve(), HOST)
        from vibetracks.spec import api as spec_api
        with mock.patch.object(spec_api, "start_run", return_value={"process": "spec-x"}) as started, \
                mock.patch.dict(os.environ, {"VT_HOME": str(vt_home)}):
            status, body = self.server.act("rerun", {"track": "t-busy", "suite": "unit"})
            self.assertEqual(status, 202, body)
            self.assertEqual(started.call_args.args[1], ["unit"])
            self.assertEqual(started.call_args.args[0].root, repo.resolve(), "the suites run in the repo, not the space")
            status, body = self.server.act("rerun", {"track": "t-busy", "suite": "rm -rf"})
            self.assertEqual(status, 400, body)
            self.assertEqual(started.call_count, 1)


class SpoolSeamTest(unittest.TestCase):
    """The seam with core lane D: a click's spool file is one ``vt ingest`` drains (core/ingest.py), so it lands in
    ``records/<host>/<date>.jsonl``. WHY this test: lane E1 wrote ``<id>.json`` while ingest drains only ``*.jsonl``;
    each lane passed its own tests and every page click sat in the spool for ever (found at the E1 merge)."""

    def test_a_clicked_answer_is_drained_into_the_records_log(self) -> None:
        from vibetracks.core import config as cfg, ingest, init as vt_init  # noqa: PLC0415

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        machine = root / "machine"
        machine.mkdir()
        patch = mock.patch.dict(os.environ, {"HOME": str(machine), "VT_HOME": str(machine / ".vibetracks"),
                                             "USERPROFILE": str(machine)})
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("VT_SPOOL", None)
        os.environ.pop("VIBETRACKS_WORKSPACE", None)
        self.addCleanup(ingest.DayLog._cache.clear)
        vt_init.init(person=PERSON, no_scan=True)
        host = cfg.this_host()
        server = Server(root, host=host, spool=cfg.local_dir() / "spool")     # vt serve's default spool, ingest's too
        self.addCleanup(server.close)
        status, body = server.act("answer", {"track": "t-needs", "need": "n-blocking", "choice": "recommended"})
        self.assertEqual(status, 202, body)
        drained = ingest.run_once(poll=False)
        self.assertEqual((drained.spool_files, drained.records_written), (1, 1), drained.failures)
        self.assertEqual(list(server.spool.glob("*.jsonl")), [], "a drained spool file is deleted")
        logged = [json.loads(line) for path in (machine / "vt" / "home" / "records" / host).glob("*.jsonl")
                  for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual([r["id"] for r in logged], [body["record"]], "the id minted at spool time, kept by ingest")
        self.assertEqual(logged[0]["by"], {"person": PERSON, "via": "page"})


FAKE_ADAPTER = """#!/bin/sh
if [ "$1" = "session-env" ]; then echo '{"schema":"vt-adapter/1","name":"fake","ok":true,"sees_all":true,"open":[],"session_env":"FAKE_AGENT_SESSION"}'; fi
"""


class SessionEnvTest(unittest.TestCase):
    """A vt serve started inside an agent session stamps a click as the person."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        adapter = bin_dir / "vt-adapter-fake"
        adapter.write_text(FAKE_ADAPTER, encoding="utf-8")
        adapter.chmod(0o755)
        self.env = {"PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}", "FAKE_AGENT_SESSION": "sess-123"}

    def test_the_adapter_names_its_variable_and_clearing_it_is_what_stamps_the_person(self) -> None:
        names = act.session_env_names(self.env)
        self.assertEqual(names, [("fake", "FAKE_AGENT_SESSION")])
        config = load(home=self.root / "vthome", person=PERSON, host=HOST, host_json=self.root / "none.json")
        inside = act.stamp(config, names, environ=self.env)
        self.assertEqual(inside, {"person": PERSON, "agent": "fake", "sid": "fake:sess-123", "via": "page"},
                         "left set, the variable would make a click the agent's (the ruler can fail)")
        environ = dict(self.env)
        self.assertEqual(act.clear_session_env(names, environ), ["FAKE_AGENT_SESSION"])
        self.assertEqual(act.stamp(config, names, environ=environ), {"person": PERSON, "via": "page"})

    def test_a_served_click_from_an_agent_session_is_the_persons(self) -> None:
        bundle = self.root / "bundle"
        shutil.copytree(FIXTURES / "expected" / "bundle", bundle)
        spool = self.root / "spool"
        env = {**os.environ, **self.env, "VT_HOME": str(self.root / "vthome"), "PYTHONDONTWRITEBYTECODE": "1",
               "PYTHONPATH": str(REPO)}
        command = [sys.executable, "-m", "vibetracks.views", "serve", "--port", "0", "--bundle", str(bundle),
                   "--space", f"work={FIXTURES / 'spaces' / 'work'}", "--space", f"home={FIXTURES / 'spaces' / 'home'}",
                   "--person", PERSON, "--host-id", HOST, "--spool", str(spool)]
        process = subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                   cwd=str(self.root))
        self.addCleanup(process.wait, 10)
        self.addCleanup(process.terminate)
        line = process.stdout.readline()
        self.assertIn("cleared FAKE_AGENT_SESSION", line)
        port = int(line.split("http://127.0.0.1:")[1].split("/")[0])
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request("GET", "/", headers={"Host": f"127.0.0.1:{port}"})
        page = conn.getresponse().read().decode("utf-8")
        token = page.split('name="vt-token" content="')[1].split('"')[0]
        body = json.dumps({"track": "t-needs", "need": "n-waiting", "choice": "default"}).encode("utf-8")
        conn.request("POST", "/act/answer", body=body, headers={
            "Host": f"127.0.0.1:{port}", "Origin": f"http://127.0.0.1:{port}", TOKEN_HEADER: token,
            "Content-Type": "application/json"})
        answer = conn.getresponse()
        self.assertEqual(answer.status, 202, answer.read())
        conn.close()
        deadline = time.time() + 5
        while not list(spool.glob("*.jsonl")) and time.time() < deadline:
            time.sleep(0.05)
        [record] = [json.loads(p.read_text(encoding="utf-8")) for p in spool.glob("*.jsonl")]
        self.assertEqual(record["by"], {"person": PERSON, "via": "page"})


# ------------------------------------------------------------------------------------------------ S-02: f/local/<key>


def local_key(path: Path) -> str:
    """Contract B2, computed here independently of core: sha256 of the root's realpath as a POSIX string, 16 hex."""

    return hashlib.sha256(Path(os.path.realpath(path)).as_posix().encode("utf-8")).hexdigest()[:16]


class LocalRefTest(unittest.TestCase):
    """GET /f/local/<key>[/<path>] serves only the host-local roots a note declares (contract B5).

    WHY (S-02): state wrote f/local/<absolute path> and vt serve 404'd every one, so the grasping track showed no chart
    and no README on the real spaces. A key per declared root fixes that without ever serving a path from a request."""

    audience = "owner"

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = root = Path(folder.name).resolve()
        outside = root / "outside"
        self.kpi = outside / "kpi"
        self.kpi.mkdir(parents=True)
        (self.kpi / "kpi_catalog.json").write_text('{"schema": "vt-kpi-catalog/1", "kpis": []}\n', encoding="utf-8")
        (self.kpi / "kpi_series.jsonl").write_text("", encoding="utf-8")
        (self.kpi / "tool.sh").write_text("echo hi\n", encoding="utf-8")
        (root / "secret.json").write_text('{"secret": true}\n', encoding="utf-8")
        (self.kpi / "leak.json").symlink_to(root / "secret.json")
        self.readme = outside / "README.md"
        self.readme.write_text("# Local readme\n", encoding="utf-8")
        reports = outside / "reports"
        reports.mkdir()
        for name in ("a.html", "b.html", "notes.txt"):
            (reports / name).write_text(f"<p>{name}</p>\n", encoding="utf-8")
        self.reports = reports
        self.repo = root / "kpi-repo"
        (self.repo / "kpi").mkdir(parents=True)
        (self.repo / "kpi" / "kpi_catalog.json").write_text('{"from": "repo"}\n', encoding="utf-8")
        self.spec_repo = root / "spec-repo"
        (self.spec_repo / "tests").mkdir(parents=True)
        (self.spec_repo / "kpi_catalog.json").write_text('{"spec": "never served"}\n', encoding="utf-8")
        self.undeclared = root / "undeclared"
        self.undeclared.mkdir()
        (self.undeclared / "kpi_catalog.json").write_text("{}\n", encoding="utf-8")
        self.space = root / "space-work"
        shutil.copytree(FIXTURES / "spaces" / "work", self.space)
        self.note = self.space / "tracks" / "t-busy.md"
        self.original = self.note.read_text(encoding="utf-8")
        self.declare()
        vthome = root / "vthome"
        vthome.mkdir()
        (vthome / "config.toml").write_text(
            f'[repos]\n"local/kpi-repo" = {json.dumps(str(self.repo))}\n'
            f'"local/spec-repo" = {json.dumps(str(self.spec_repo))}\n', encoding="utf-8")
        self.server = Server(root, audience=self.audience, spaces=[f"work={self.space}",
                                                                   f"home={FIXTURES / 'spaces' / 'home'}"])
        self.addCleanup(self.server.close)

    def declare(self, kpi: bool = True) -> None:
        lines = ["vibe-track: 1"]
        if kpi:
            lines += ["vibe-kpi:", f"- {{local: {json.dumps(str(self.kpi))}}}",
                      "- {repo: local/kpi-repo, path: kpi}", f"- {{local: {json.dumps(str(self.root / 'missing'))}}}"]
        lines += [f"vibe-readme: {{local: {json.dumps(str(self.readme))}}}",
                  "vibe-reports:", f"- {{local: {json.dumps(str(self.reports / '*.html'))}}}",
                  "vibe-spec:", "  repo: local/spec-repo", "  suites:",
                  "    unit: {runner: unittest, start: tests, title: Unit}"]
        self.note.write_text(self.original.replace("vibe-track: 1\n", "\n".join(lines) + "\n", 1), encoding="utf-8")

    def get(self, path: str) -> tuple[int, dict, bytes]:
        return self.server.request("GET", path)

    def test_a_declared_folder_serves_the_files_inside_it(self) -> None:
        status, headers, body = self.get(f"/f/local/{local_key(self.kpi)}/kpi_catalog.json")
        self.assertEqual(status, 200, body)
        self.assertEqual(body, (self.kpi / "kpi_catalog.json").read_bytes())
        self.assertTrue(headers["content-type"].startswith("application/json"))
        status, _, body = self.get(f"/f/local/{local_key(self.repo / 'kpi')}/kpi_catalog.json")
        self.assertEqual((status, body), (200, b'{"from": "repo"}\n'), "a {repo, path} folder, through [repos]")
        status, _, body = self.get(f"/f/local/{local_key(self.kpi)}/kpi_catalog.json".upper().replace("/F/LOCAL/",
                                                                                                         "/f/local/"))
        self.assertEqual(status, 404, "a key is lowercase hex")

    def test_a_declared_file_is_served_as_itself_and_nothing_under_it(self) -> None:
        status, headers, body = self.get(f"/f/local/{local_key(self.readme)}")
        self.assertEqual((status, body), (200, b"# Local readme\n"))
        self.assertTrue(headers["content-type"].startswith("text/markdown"))
        status, _, _ = self.get(f"/f/local/{local_key(self.readme)}/x.md")
        self.assertEqual(status, 404, "a file root has no path after its key")
        for name in ("a.html", "b.html"):
            status, headers, body = self.get(f"/f/local/{local_key(self.reports / name)}")
            self.assertEqual(status, 200, name)
            self.assertEqual(body, (self.reports / name).read_bytes())
            self.assertEqual(headers.get("content-security-policy"), "sandbox allow-scripts", name)
        for path in (self.reports / "notes.txt", self.reports / "*.html", self.reports):
            status, _, _ = self.get(f"/f/local/{local_key(path)}")
            self.assertEqual(status, 404, f"{path}: only each file a vibe-reports glob matches is a root")

    def test_nothing_a_note_does_not_declare_is_served(self) -> None:
        unknown = "0123456789abcdef"
        status, _, body = self.get(f"/f/local/{unknown}/kpi_catalog.json")
        self.assertEqual(status, 404)
        self.assertIn("not a folder a track declares on this machine", json.loads(body)["error"])
        key = local_key(self.kpi)
        for path in (f"/f/local/{key}", f"/f/local/{key}/", f"/f/local/{key}/leak.json",
                     f"/f/local/{key}/../secret.json", f"/f/local/{key}/%2e%2e/secret.json",
                     f"/f/local/{key}/..%2fsecret.json", f"/f/local/{key}/sub\\..\\..\\secret.json",
                     f"/f/local/{key}/kpi_catalog.json%00", f"/f/local/{key}/tool.sh",
                     f"/f/local/{local_key(self.undeclared)}/kpi_catalog.json",
                     f"/f/local/{local_key(self.spec_repo)}/kpi_catalog.json",
                     f"/f/local/{local_key(self.root / 'missing')}/kpi_catalog.json",
                     "/f/local" + self.kpi.as_posix() + "/kpi_catalog.json",
                     "/f/local", "/f/local/", f"/f/local/{key[:15]}/kpi_catalog.json"):
            status, _, body = self.get(path)
            self.assertIn(status, (403, 404), path)
            self.assertNotIn(b"secret", body, path)
            self.assertNotIn(b"spec", body, path)

    def test_the_roots_are_read_from_the_notes_on_every_request(self) -> None:
        path = f"/f/local/{local_key(self.kpi)}/kpi_catalog.json"
        self.assertEqual(self.get(path)[0], 200)
        self.declare(kpi=False)
        self.assertEqual(self.get(path)[0], 404, "a root the note no longer declares stops being served at once")
        self.declare(kpi=True)
        self.assertEqual(self.get(path)[0], 200)


class ShareLocalRefTest(LocalRefTest):
    audience = "share"

    def test_a_declared_folder_serves_the_files_inside_it(self) -> None:
        for path in (f"/f/local/{local_key(self.kpi)}/kpi_catalog.json", f"/f/local/{local_key(self.readme)}"):
            self.assertEqual(self.get(path)[0], 404, f"{path}: a share bundle reads evidence/, never f/")

    test_a_declared_file_is_served_as_itself_and_nothing_under_it = test_a_declared_folder_serves_the_files_inside_it
    test_the_roots_are_read_from_the_notes_on_every_request = test_a_declared_folder_serves_the_files_inside_it
    test_nothing_a_note_does_not_declare_is_served = test_a_declared_folder_serves_the_files_inside_it


class ReservedSpaceTest(unittest.TestCase):
    def test_local_is_no_space_name(self) -> None:
        from vibetracks.views.config import ConfigError  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            with self.assertRaises(ConfigError):
                load(home=home, spaces=[f"local={home}"], host=HOST, host_json=home / "none.json")
            (home / "config.toml").write_text(f'[spaces.local]\npath = {json.dumps(folder)}\n', encoding="utf-8")
            with self.assertRaises(ConfigError):
                load(home=home, host=HOST, host_json=home / "none.json")


if __name__ == "__main__":
    unittest.main()
