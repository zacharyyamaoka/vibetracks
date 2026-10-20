"""Stop, the live log and a run's results: the backend half of the home's bottom panel (docs/peps/0007, "Processes").

Against the real backend on a free loopback port and the synthetic checkout of tests/test_spec_tree.py:

- ``POST /spec-run {track, action: "cancel"}`` is a no-op 409 when nothing runs, ends a running run ``cancelled``
  within a few seconds with its partial log readable and no row for the suite it stopped, and is refused (403) from
  another site's page, like a start;
- ``GET /spec/log?process=&offset=`` answers only the bytes the log gained after ``offset``;
- ``GET /spec/results`` and ``GET /processes`` agree with ``GET /spec/run`` on the counts and the final state.
"""

from __future__ import annotations

import http.client
import json
import os
import threading
import time
import unittest
from unittest import mock

import test_spec_route as route
import test_spec_tree as fixture
from vibetracks.spec.marks import proves
from vibetracks.spec.tree import read_jsonl


class SpecCancelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.repo = fixture.SpecRepo()
        cls.env = mock.patch.dict(os.environ, {"VIBETRACKS_WORKSPACE": str(cls.repo.workspace)})
        cls.env.start()
        cls.port = route.free_port()
        cls.httpd = route.server.serve(cls.port, cls.repo.home / "dashboard", workspace=cls.repo.workspace)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.env.stop()
        cls.repo.close()

    def raw(self, method: str, path: str, body: bytes | None = None,
            headers: dict[str, str] | None = None) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            response = conn.getresponse()
            return response.status, {k.lower(): v for k, v in response.getheaders()}, response.read()
        finally:
            conn.close()

    def get(self, path: str):
        status, _headers, raw = self.raw("GET", path)
        return status, json.loads(raw) if raw else None

    def post(self, payload, origin: str | None = None) -> tuple[int, dict]:
        headers = {"Content-Type": "application/json", **({"Origin": origin} if origin else {})}
        status, _headers, raw = self.raw("POST", "/spec-run", json.dumps(payload).encode(), headers)
        return status, json.loads(raw)

    def wait(self, predicate, seconds: float = 60, step: float = 0.1):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            value = predicate()
            if value:
                return value
            time.sleep(step)
        self.fail(f"not within {seconds} s")

    def record(self, process_id: str) -> dict:
        status, listed = self.get("/processes?track=demo")
        self.assertEqual(status, 200)
        return next(p for p in listed if p["id"] == process_id)

    def idle(self) -> dict:
        return self.wait(lambda: (lambda run: run if not run["busy"] else None)(self.get("/spec/run?track=demo")[1]), 120)

    # ---------------------------------------------------------------- the fence
    def test_cancel_while_idle_is_a_clear_409(self) -> None:
        self.idle()
        status, body = self.post({"track": "demo", "action": "cancel"})
        self.assertEqual(status, 409, body)
        self.assertIn("no run", body["error"])
        self.assertFalse(body["run"]["busy"])

    def test_cancel_from_another_site_is_refused(self) -> None:
        status, body = self.post({"track": "demo", "action": "cancel"}, origin="https://evil.example.com")
        self.assertEqual(status, 403)
        self.assertIn("evil.example.com", body["error"])

    def test_cancel_takes_ids_only(self) -> None:
        self.assertEqual(self.post({"track": "demo", "action": "cancel", "command": "kill -9 1"})[0], 400)
        self.assertEqual(self.post({"track": "demo", "action": "stop"})[0], 400)
        self.assertEqual(self.post({"track": "demo", "action": "cancel", "process": 7})[0], 400)
        self.assertEqual(self.post({"track": "nope", "action": "cancel"})[0], 404)

    # ---------------------------------------------------------------- stop a running run
    @proves("VT-058", purpose="Stop ends a running re-run as cancelled within seconds, keeps its partial log readable "
                              "and writes no result for the suite it stopped")
    def test_cancel_while_running_ends_cancelled_and_keeps_the_log(self) -> None:
        self.idle()
        with mock.patch.dict(os.environ, {"SPEC_DEMO_SLOW": "60"}):
            status, body = self.post({"track": "demo", "suite": ["unit", "later"]}, origin=f"http://127.0.0.1:{self.port}")
        self.assertEqual(status, 202, body)
        process_id = body["run"]["process"]
        # the record is there at once, and says which suite runs once the runner has started it
        self.assertIn(self.record(process_id)["state"], ("queued", "running"))
        self.wait(lambda: (self.record(process_id).get("progress") or {}).get("suite") == "unit"
                  and self.record(process_id).get("child_pid"), 60)
        status, answer = self.post({"track": "demo", "action": "cancel", "process": process_id},
                                   origin=f"http://127.0.0.1:{self.port}")
        self.assertEqual(status, 202, answer)
        self.assertTrue(answer["cancelling"])
        asked = time.monotonic()
        run = self.idle()
        self.assertLess(time.monotonic() - asked, 5, "the run must end within 5 s of Stop")
        record = self.record(process_id)
        self.assertEqual(record["state"], "cancelled")
        self.assertIsNone(record["cancel"], "a finished process offers no Stop")
        self.assertEqual(run["last"]["state"], "cancelled")
        self.assertEqual(run["last"]["run_ids"], [])
        status, headers, log = self.raw("GET", "/" + record["log_url"])
        self.assertEqual(status, 200)
        text = log.decode()
        self.assertIn("unit: running", text)
        self.assertIn("CANCELLED", text)
        self.assertIn("no result row", text)
        self.assertNotIn("later: running", text, "a stopped run starts no further suite")
        table = read_jsonl(self.repo.config().out / "runs_table.jsonl")
        self.assertFalse([r for r in table if r.get("invocation") == record.get("invocation")],
                         "the stopped suite wrote no row")
        # the child (the suite's own process group) is gone too
        child = record.get("child_pid")
        self.assertTrue(child is None or not os.path.exists(f"/proc/{child}"))

    # ---------------------------------------------------------------- a finished run: results, log, processes
    @proves("VT-058", purpose="A re-run's results, its process record and /spec/run agree on the pass and fail "
                              "counts, failing tests first, and the live log answers only new bytes after an offset")
    def test_a_finished_run_reads_the_same_everywhere(self) -> None:
        self.idle()
        with mock.patch.dict(os.environ, {"SPEC_DEMO_SLOW": "1.5"}):
            status, body = self.post({"track": "demo", "suite": ["unit"]})
        self.assertEqual(status, 202, body)
        process_id = body["run"]["process"]
        log_url = "/" + self.record(process_id)["log_url"]
        # while it runs: the log so far, then only what it gained
        first = self.wait(lambda: (lambda a: a if a[0] == 200 and a[2] else None)(self.raw("GET", log_url)), 30)
        early = int(first[1]["x-log-size"])
        run = self.idle()
        status, headers, rest = self.raw("GET", f"{log_url}&offset={early}")
        self.assertEqual(status, 200)
        self.assertEqual(int(headers["x-log-start"]), early)
        whole = self.raw("GET", log_url)[2]
        self.assertEqual(first[2] + rest, whole, "the bytes after the offset are exactly what the log gained")
        self.assertGreater(len(rest), 0)
        self.assertEqual(int(headers["x-log-size"]), len(whole))
        # at the end: nothing new; past the end (a replaced file): from the start; not a number: 400
        status, headers, nothing = self.raw("GET", f"{log_url}&offset={len(whole)}")
        self.assertEqual((status, nothing, int(headers["x-log-start"])), (200, b"", len(whole)))
        status, headers, again = self.raw("GET", f"{log_url}&offset={len(whole) + 99}")
        self.assertEqual((int(headers["x-log-start"]), again), (0, whole))
        self.assertEqual(self.raw("GET", f"{log_url}&offset=-1")[0], 400)
        self.assertEqual(self.raw("GET", f"{log_url}&offset=abc")[0], 400)
        # the results, the record and /spec/run agree
        record = self.record(process_id)
        self.assertEqual(record["state"], "failed", "the fixture has failing tests")
        self.assertEqual(record["exit_code"], 0)
        status, results = self.get("/" + record["results_url"])
        self.assertEqual(status, 200)
        self.assertEqual(results["schema"], "vt-process-results/1")
        self.assertEqual([s["suite"] for s in results["suites"]], ["unit"])
        self.assertEqual(results["totals"]["failed"], run["last"]["counts"]["failed"])
        self.assertEqual(results["totals"]["passed"], run["last"]["counts"]["passed"])
        self.assertEqual((results["totals"]["passed"], results["totals"]["failed"]), (4, 2))
        statuses = [t["status"] for t in results["suites"][0]["tests"]]
        self.assertEqual(statuses[:2], ["fail", "fail"], "failing tests first")
        self.assertIsNone(results["running"])
        self.assertTrue(results["head_line"].startswith("HEAD "))
        # each test's id is the tree's check id, so the panel opens the same peek the Spec tab does
        status, doc = self.get("/spec/doc?track=demo")
        ids = {n["id"] for n in fixture.walk(doc["root"]) if n["kind"] == "check"}
        self.assertTrue({t["id"] for t in results["suites"][0]["tests"]} <= ids | {None})
        # another track's process, or none, is 404
        self.assertEqual(self.get(f"/spec/results?track=demo&process=spec-19990101T000000-abcdef")[0], 404)
        self.assertEqual(self.get("/spec/results?track=demo&process=../../etc")[0], 404)

    def test_processes_are_newest_first_and_read_only(self) -> None:
        self.idle()
        ids = []
        for _ in range(2):
            status, body = self.post({"track": "demo", "suite": ["later"]})
            self.assertEqual(status, 202, body)
            ids.append(body["run"]["process"])
            self.idle()
        status, listed = self.get("/processes")
        self.assertEqual(status, 200)
        order = [p["id"] for p in listed if p["id"] in ids]
        self.assertEqual(order, list(reversed(ids)))
        for p in listed[:2]:
            self.assertEqual(list(p)[:10], ["id", "kind", "label", "track", "state", "started_at", "ended_at",
                                            "log_url", "results_url", "cancel"])
            self.assertEqual(p["state"], "passed")
            self.assertEqual(p["label"], "Demo track · later · headless")
        status, _h, _b = self.raw("POST", "/processes", b"{}", {"Content-Type": "application/json"})
        self.assertEqual(status, 501)


if __name__ == "__main__":
    unittest.main()
