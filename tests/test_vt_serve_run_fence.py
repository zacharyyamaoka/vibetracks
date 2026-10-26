"""``POST /act/rerun`` and ``POST /act/stop`` on ``vt serve``: the fence in front of the one write that starts a process.

Ported from the plugin backend's ``POST /spec-run`` fence (its route tests and the HTTP cases of its cancel tests), now
against vt serve over real loopback HTTP with this launch's token and its own Origin unless a case says otherwise:

- rerun: a body that is not JSON, an extra field, a URL as the target, a bad mode, an unknown track and another site's
  Origin are refused before anything runs; one run at a time (a second rerun is 409 while the first runs);
- stop: an extra field, a non-string process, an unknown track and another site's Origin are refused.

"Nothing starts" is measured on the process registry (vibetracks/spec/registry.py): it gains no record. The one run
that does start is the synthetic checkout of tests/test_spec_tree.py, slowed by ``SPEC_DEMO_SLOW`` and stopped
before the test ends. Synthetic data only.
"""

from __future__ import annotations

import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

# WHY the module and not its names: a TestCase class imported by name would be collected and run again here.
import test_spec_tree as fixture  # noqa: E402 - a sibling test module (as tests/test_state_polish.py does)
from vibetracks.spec import api as spec_api  # noqa: E402
from vibetracks.spec import registry  # noqa: E402
from vibetracks.views.config import load  # noqa: E402
from vibetracks.views.serve import TOKEN_HEADER, serve  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "fixtures"
HOST = "b55e9683-7854-4121-a56a-9bae7c3ab1da"
PERSON = "owner@example.com"
TRACK = "t-busy"
SPEC = ("vibe-track: 1\nvibe-spec:\n  repo: local/spec-repo\n  suites:\n"
        "    unit: {runner: unittest, start: checks, title: Unit checks}\n"
        "    later: {runner: unittest, start: later, title: Later checks}\n")


class RunFenceTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        # the checkout the suites run in (its own VIBETRACKS_SPEC_HOME, so the registry is this test's)
        self.repo = fixture.SpecRepo()
        self.addCleanup(self.repo.close)
        # a space whose t-busy note declares a vibe-spec on that checkout, found through config.toml's [repos]
        space = root / "spec-space"
        shutil.copytree(FIXTURES / "spaces" / "work", space)
        note = space / "tracks" / f"{TRACK}.md"
        note.write_text(note.read_text(encoding="utf-8").replace("vibe-track: 1\n", SPEC, 1), encoding="utf-8")
        vt_home = root / "spec-vthome"
        vt_home.mkdir()
        (vt_home / "config.toml").write_text(f'[repos]\n"local/spec-repo" = {json.dumps(str(self.repo.root))}\n',
                                             encoding="utf-8")
        env = mock.patch.dict(os.environ, {"VT_HOME": str(vt_home)})
        env.start()
        self.addCleanup(env.stop)
        bundle = root / "bundle"
        shutil.copytree(FIXTURES / "expected" / "bundle", bundle)
        config = load(home=root / "vthome", bundle=str(bundle), spool=str(root / "spool"),
                      spaces=[f"work={space}", f"home={FIXTURES / 'spaces' / 'home'}"],
                      person=PERSON, host=HOST, host_json=root / "no-host.json")
        self.httpd, self.served = serve(config, 0, tick=False)
        self.port = self.served.port
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    # ---------------------------------------------------------------------------------------------------- helpers

    def post(self, verb: str, body: bytes, *, origin: str | None = "ok",
             content_type: str = "application/json") -> tuple[int, dict]:
        headers = {"Host": f"127.0.0.1:{self.port}", "Content-Type": content_type,
                   TOKEN_HEADER: self.served.token}
        if origin is not None:
            headers["Origin"] = f"http://127.0.0.1:{self.port}" if origin == "ok" else origin
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            conn.request("POST", f"/act/{verb}", body=body, headers=headers)
            response = conn.getresponse()
            return response.status, json.loads(response.read() or b"{}")
        finally:
            conn.close()

    def act(self, verb: str, payload, **kwargs) -> tuple[int, dict]:
        return self.post(verb, json.dumps(payload).encode("utf-8"), **kwargs)

    def assert_nothing_starts(self, verb: str, payload, want: int, **kwargs) -> dict:
        before = len(registry.records())
        status, body = self.act(verb, payload, **kwargs)
        self.assertEqual(status, want, (payload, body))
        self.assertEqual(len(registry.records()), before, f"{payload}: the registry gained a record")
        return body

    def wait_idle(self, seconds: float = 60) -> None:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if not spec_api.run_status(TRACK)["busy"]:
                return
            time.sleep(0.1)
        self.fail(f"the run did not end within {seconds} s")

    # ---------------------------------------------------------------------------------------------------- rerun

    def test_a_rerun_body_that_is_not_json_is_refused(self) -> None:
        before = len(registry.records())
        status, _ = self.post("rerun", b"track=t-busy", content_type="application/x-www-form-urlencoded")
        self.assertEqual(status, 415)
        status, body = self.post("rerun", b"{not json")
        self.assertEqual(status, 400)
        self.assertIn("not JSON", body["error"])
        self.assertEqual(self.post("rerun", b"[1, 2]")[0], 400)
        self.assertEqual(len(registry.records()), before)

    def test_a_rerun_takes_ids_only(self) -> None:
        body = self.assert_nothing_starts("rerun", {"track": TRACK, "suite": "unit", "command": "sh -c x"}, 400)
        self.assertIn("command", body["error"])
        self.assert_nothing_starts("rerun", {"track": TRACK, "suite": "unit", "target": "http://evil.example.com/"},
                                   400)
        body = self.assert_nothing_starts("rerun", {"track": TRACK, "suite": "unit", "mode": "sh -c x"}, 400)
        self.assertIn("mode", body["error"])

    def test_a_rerun_of_an_unknown_track_is_404(self) -> None:
        self.assert_nothing_starts("rerun", {"track": "nope", "suite": "unit"}, 404)

    def test_a_rerun_from_another_sites_page_is_refused(self) -> None:
        body = self.assert_nothing_starts("rerun", {"track": TRACK, "suite": "unit"}, 403,
                                          origin="https://evil.example.com")
        self.assertIn("evil.example.com", body["error"])

    def test_a_rerun_is_one_at_a_time(self) -> None:
        self.wait_idle()
        first = len(registry.records())
        with mock.patch.dict(os.environ, {"SPEC_DEMO_SLOW": "60"}):
            status, body = self.act("rerun", {"track": TRACK, "suite": ["unit"]})
        self.assertEqual(status, 202, body)
        process_id = body["run"]["process"]
        self.addCleanup(self.wait_idle)
        # the ruler can fail: an accepted run is one new record, so a refusal's unchanged count means something
        self.assertEqual(len(registry.records()), first + 1)
        try:
            before = len(registry.records())
            status, busy = self.act("rerun", {"track": TRACK, "suite": "all"})
            self.assertEqual(status, 409, busy)
            self.assertEqual(len(registry.records()), before, "a refused second run writes no record")
        finally:
            status, stopped = self.act("stop", {"track": TRACK, "process": process_id})
            self.assertEqual(status, 202, stopped)
            self.assertTrue(stopped["cancelling"])
        self.wait_idle()
        self.assertEqual(registry.read(process_id)["state"], "cancelled")

    # ---------------------------------------------------------------------------------------------------- stop

    def test_a_stop_takes_ids_only(self) -> None:
        self.assert_nothing_starts("stop", {"track": TRACK, "process": "spec-x", "command": "kill -9 1"}, 400)
        self.assert_nothing_starts("stop", {"track": TRACK, "process": 7}, 400)

    def test_a_stop_of_an_unknown_track_is_404(self) -> None:
        self.assert_nothing_starts("stop", {"track": "nope"}, 404)

    def test_a_stop_from_another_sites_page_is_refused(self) -> None:
        body = self.assert_nothing_starts("stop", {"track": TRACK}, 403, origin="https://evil.example.com")
        self.assertIn("evil.example.com", body["error"])


if __name__ == "__main__":
    unittest.main()
