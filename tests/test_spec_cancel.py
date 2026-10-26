"""Stop, the live log and a run's results: the runner half of the home's bottom panel (docs/peps/0007, "Processes").

On the synthetic checkout of tests/test_spec_tree.py, through the modules vt serve calls (its act/rerun and act/stop
call ``start_run`` and ``cancel_run``; vibetracks/views/act.py):

- ``cancel_run`` is Idle when nothing runs, and ends a running run ``cancelled`` within a few seconds with its partial
  log readable and no row for the suite it stopped;
- ``GET /spec/log?process=&offset=`` answers only the bytes the log gained after ``offset``;
- ``GET /spec/results`` and ``GET /processes`` agree with ``GET /spec/run`` on the counts and the final state.

The HTTP fence in front of them (refused bodies, Origin, the token) is vt serve's, tested in tests/test_vt_serve.py.
"""

from __future__ import annotations

import json
import os
import time
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlsplit

import test_spec_tree as fixture
from vibetracks.home import processes
from vibetracks.spec import api as spec_api
from vibetracks.spec.config import select
from vibetracks.spec.marks import proves
from vibetracks.spec.tree import read_jsonl


class SpecCancelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.repo = fixture.SpecRepo()
        cls.env = mock.patch.dict(os.environ, {"VIBETRACKS_WORKSPACE": str(cls.repo.workspace)})
        cls.env.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.env.stop()
        cls.repo.close()

    def raw(self, method: str, path: str, body: bytes | None = None,
            headers: dict[str, str] | None = None) -> tuple[int, dict[str, str], bytes]:
        """``/spec/...`` or ``/processes`` answered by its module's ``handle`` (method, subpath, parsed query,
        headers), header names lower-cased."""
        url = urlsplit(path)
        if url.path.startswith("/spec/"):
            answer = spec_api.handle(method, url.path[len("/spec"):], parse_qs(url.query), headers or {})
        else:
            self.assertEqual(url.path, "/processes", path)
            answer = processes.handle(method, "", parse_qs(url.query), headers or {})
        status, out, chunks = answer
        return status, {k.lower(): v for k, v in out.items()}, b"".join(chunks)

    def get(self, path: str):
        status, _headers, raw = self.raw("GET", path)
        return status, json.loads(raw) if raw else None

    def start(self, suites: list[str]) -> dict:
        """What vt serve's act/rerun does once its fence has passed: the note's suites, ids only, started."""
        config = spec_api.config_of("demo")
        return spec_api.start_run(config, select(config, suites), "lane", "headless")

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

    # ---------------------------------------------------------------- nothing to stop
    def test_cancel_while_idle_is_idle(self) -> None:
        self.idle()
        with self.assertRaisesRegex(spec_api.Idle, "no run"):
            spec_api.cancel_run("demo")
        self.assertFalse(spec_api.run_status("demo", spec_api.config_of("demo"))["busy"])

    # ---------------------------------------------------------------- stop a running run
    @proves("VT-058", purpose="Stop ends a running re-run as cancelled within seconds, keeps its partial log readable "
                              "and writes no result for the suite it stopped")
    def test_cancel_while_running_ends_cancelled_and_keeps_the_log(self) -> None:
        self.idle()
        with mock.patch.dict(os.environ, {"SPEC_DEMO_SLOW": "60"}):
            process_id = self.start(["unit", "later"])["process"]
        # the record is there at once, and says which suite runs once the runner has started it
        self.assertIn(self.record(process_id)["state"], ("queued", "running"))
        self.wait(lambda: (self.record(process_id).get("progress") or {}).get("suite") == "unit"
                  and self.record(process_id).get("child_pid"), 60)
        answer = spec_api.cancel_run("demo", process_id)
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
            process_id = self.start(["unit"])["process"]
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
            ids.append(self.start(["later"])["process"])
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
