"""``POST /spec-run`` and the ``/spec`` mount (docs/peps/0007), against the real backend on a free loopback port.

The re-run is the one write that starts a process, so these pin its fence (acceptance 7): the body is ids only and a
suite must be in the track note's ``vibe-spec``; anything else (not JSON, another field, an unknown suite or track,
a URL as the target, another site's Origin) is refused before anything runs; one run at a time (409). One accepted run
goes end to end on the synthetic checkout of tests/test_spec_tree.py and lands in ``/spec/doc``.
"""

from __future__ import annotations

import http.client
import importlib.util
import json
import os
import socket
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

# WHY the module and not its names: a TestCase class imported by name would be collected and run again here.
import test_spec_tree as fixture
from vibetracks.spec.artifacts import attach, link
from vibetracks.spec.marks import proves

REPO = Path(__file__).resolve().parents[1]


def _load_backend_server():
    """clank/backend/server.py by file location under a private name (as tests/test_dashboard_media_served.py)."""
    spec = importlib.util.spec_from_file_location("vibetracks_dashboard_backend_server_spec_test",
                                                  REPO / "clank" / "backend" / "server.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


server = _load_backend_server()


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class SpecRouteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.repo = fixture.SpecRepo()
        # the mounts find the workspace the way the backend's main() tells them (clank/backend/server.py)
        cls.env = mock.patch.dict(os.environ, {"VIBETRACKS_WORKSPACE": str(cls.repo.workspace)})
        cls.env.start()
        cls.port = free_port()
        cls.httpd = server.serve(cls.port, cls.repo.home / "dashboard", workspace=cls.repo.workspace)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.env.stop()
        cls.repo.close()

    def request(self, method: str, path: str, body: bytes | None = None,
                headers: dict[str, str] | None = None) -> tuple[int, dict]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            response = conn.getresponse()
            raw = response.read()
            try:
                return response.status, json.loads(raw) if raw else {}
            except ValueError:
                return response.status, {"text": raw.decode("utf-8", "replace")}
        finally:
            conn.close()

    def post(self, payload, headers: dict[str, str] | None = None) -> tuple[int, dict]:
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        return self.request("POST", "/spec-run", body, {"Content-Type": "application/json", **(headers or {})})

    def wait_idle(self, seconds: float = 120) -> dict:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            status, run = self.request("GET", "/spec/run?track=demo")
            self.assertEqual(status, 200)
            if not run["busy"]:
                return run
            time.sleep(0.2)
        self.fail("the run never finished")

    # ---------------------------------------------------------------- refused before anything runs
    def test_not_json_is_refused(self) -> None:
        status, body = self.request("POST", "/spec-run", b"track=demo", {"Content-Type": "application/x-www-form-urlencoded"})
        self.assertEqual(status, 415)
        status, body = self.post(b"{not json")
        self.assertEqual(status, 400)
        self.assertIn("not JSON", body["error"])
        self.assertEqual(self.post([1, 2])[0], 400)

    def test_a_suite_not_in_the_allowlist_is_refused(self) -> None:
        status, body = self.post({"track": "demo", "suite": "rm -rf"})
        self.assertEqual(status, 400)
        self.assertIn("unknown suite", body["error"])
        self.assertEqual(body["suites"], ["unit", "later"])
        status, body = self.post({"track": "demo", "suite": ["unit", "python3 -c 'evil'"]})
        self.assertEqual(status, 400)
        self.assertEqual(self.post({"track": "demo", "suite": {"cmd": "x"}})[0], 400)

    @proves("VT-058", purpose="The re-run route refuses anything but ids (a command, a URL as the target, an unknown "
                              "mode) with 400 before anything runs")
    def test_only_ids_reach_the_runner(self) -> None:
        status, body = self.post({"track": "demo", "suite": "unit", "command": "sh -c x"})
        self.assertEqual(status, 400)
        self.assertIn("ids only", body["error"])
        refusals = [("command", status, body)]
        status, body = self.post({"track": "demo", "suite": "unit", "target": "http://evil.example.com/"})
        self.assertEqual(status, 400)
        refusals.append(("URL target", status, body))
        status, body = self.post({"track": "demo", "suite": "unit", "mode": "sh -c x"})
        self.assertEqual(status, 400)
        self.assertIn("mode", body["error"])
        refusals.append(("mode", status, body))
        # what a reader of this test's peek sees (vibetracks/spec/artifacts.py; nothing outside a spec run)
        attach("refusals", "\n".join(f"{what}: {code} {json.dumps(answer)}" for what, code, answer in refusals))
        link("PEP 0007 · one-click re-run is a fenced write",
             "https://github.com/zacharyyamaoka/vibetracks/blob/main/docs/peps/0007-feature-tree-computed-spec.md")

    def test_unknown_track_or_one_without_vibe_spec_is_404(self) -> None:
        self.assertEqual(self.post({"track": "nope", "suite": "unit"})[0], 404)
        self.assertEqual(self.post({"track": "plain", "suite": "unit"})[0], 404)
        self.assertEqual(self.post({"suite": "unit"})[0], 400)

    def test_another_sites_page_is_refused(self) -> None:
        status, body = self.post({"track": "demo", "suite": "unit"}, {"Origin": "https://evil.example.com"})
        self.assertEqual(status, 403)
        self.assertIn("evil.example.com", body["error"])

    def test_the_mount_stays_read_only(self) -> None:
        self.assertEqual(self.request("POST", "/spec/doc?track=demo", b"{}", {"Content-Type": "application/json"})[0], 501)
        self.assertEqual(self.request("GET", "/spec/tracks")[1], {"tracks": ["demo"]})
        self.assertEqual(self.request("GET", "/spec/doc?track=plain")[0], 404)
        self.assertEqual(self.request("GET", "/spec/log?track=demo&run=nope")[0], 404)

    # ---------------------------------------------------------------- one run, one at a time
    @proves("VT-058", purpose="An accepted re-run answers 202 at once, a second is refused with 409 while it runs, "
                              "and its result lands in the tree stamped with HEAD")
    def test_an_accepted_run_is_one_at_a_time_and_lands_in_the_tree(self) -> None:
        with mock.patch.dict(os.environ, {"SPEC_DEMO_SLOW": "2"}):
            status, body = self.post({"track": "demo", "suite": ["unit"], "target": "lane"},
                                     {"Origin": f"http://127.0.0.1:{self.port}"})
            self.assertEqual(status, 202, body)
            self.assertEqual(body["suites"], ["unit"])
            status, busy = self.post({"track": "demo", "suite": "all"})
            self.assertEqual(status, 409, busy)
            self.assertTrue(busy["run"]["busy"])
            self.assertEqual(busy["run"]["current"]["suites"], ["unit"])
            run = self.wait_idle()
        self.assertEqual(run["last"]["exit_code"], 0, run["last"]["tail"])
        status, doc = self.request("GET", "/spec/doc?track=demo")
        self.assertEqual(status, 200)
        self.assertEqual(doc["schema"], "vt-spec-tree/1")
        head = fixture.git(self.repo.root, "rev-parse", "HEAD")
        suite = next(s for s in doc["suites"] if s["id"] == "unit")
        self.assertEqual(suite["run"]["head_line"], f"HEAD {head};")
        self.assertEqual(doc["counts"]["checks"], 7)
        self.assertEqual(doc["root"]["state"], "fail")
        status, log = self.request("GET", f"/spec/log?track=demo&run={suite['run']['run_id']}")
        self.assertEqual(status, 200)
        self.assertTrue(log["text"].startswith(f"HEAD {head};"))
        attach("the fixture run's log", log["text"])
        link("PEP 0007 · every run is stamped",
             "https://github.com/zacharyyamaoka/vibetracks/blob/main/docs/peps/0007-feature-tree-computed-spec.md")


if __name__ == "__main__":
    unittest.main()
