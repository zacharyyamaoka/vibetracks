"""Live tests from tests/test_remote_acceptance.py (lane I, PEP 0011 §10.4: the gate runs fixtures only).

They read this machine's real data, so they run only in the non-gate live suite:

    VT_LIVE=1 python3 -m pytest -q tests/live/test_remote_acceptance_real.py

Moved unchanged: HubAcceptance. Step 3.1 takes them on to vibetracks-bam with their track.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from test_remote_acceptance import config, make_share


REPO = Path(__file__).resolve().parents[2]   # tests/live/ -> the repo


LIVE_KINSIM_HOME = Path("~/.local/share/bam_curriculum").expanduser()


@unittest.skipUnless((LIVE_KINSIM_HOME / "status.json").is_file(), "needs the real kinsim loop files as a fixture")
class HubAcceptance(unittest.TestCase):
    """The hub over a two-machine share, with the real kinsim adapter reading files that came from win-a."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="vt-hub-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        _, self.clones = make_share(self.tmp, "win-a", "hub")
        self.local = self.tmp / "win-a-local"
        self.local.mkdir()
        for name in ("status.json", "loop_events.jsonl", "runs.jsonl"):
            shutil.copy2(LIVE_KINSIM_HOME / name, self.local / name)
        self.cfg = config("win-a", self.clones["win-a"], [
            {"key": "kinsim_status", "path": str(self.local / "status.json")},
            {"key": "kinsim_events", "path": str(self.local / "loop_events.jsonl")},
            {"key": "kinsim_runs", "path": str(self.local / "runs.jsonl")},
        ])
        from vibetracks.remote import sync
        self.sync = sync
        self.assertIsNone(sync.sync_once(self.cfg)["error"])

        self.workspace = self.tmp / "workspace"
        (self.workspace / "tracks").mkdir(parents=True)
        for name in ("Agent work.vtdash", "Work tracks.vibetrack"):
            shutil.copy2(REPO / "workspace" / name, self.workspace / name)
        shutil.copy2(REPO / "workspace" / "tracks" / "kinsim.md", self.workspace / "tracks" / "kinsim.md")

        self.server = subprocess.Popen(
            [sys.executable, "-m", "vibetracks.remote.hub", "--share", str(self.clones["hub"]),
             "--workspace", str(self.workspace), "--data-home", str(self.tmp / "data-home"),
             "--port", "0", "--pull-interval", "1"],
            cwd=REPO, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(self._stop)
        line = self.server.stdout.readline().strip()
        self.assertTrue(line.startswith("listening on http://127.0.0.1:"), line)
        self.base = line.split("listening on ", 1)[1].rstrip("/")

    def _stop(self) -> None:
        self.server.terminate()
        try:
            self.server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.server.kill()

    def get(self, path: str, host: str | None = None) -> tuple[int, bytes]:
        request = urllib.request.Request(self.base + path)
        if host:
            request.add_header("Host", host)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()

    def state(self) -> dict:
        status, body = self.get("/api/state")
        self.assertEqual(status, 200, body[:300])
        return json.loads(body)

    def wait_for(self, predicate, seconds: float = 20.0) -> dict:
        deadline = time.monotonic() + seconds
        last = None
        while time.monotonic() < deadline:
            last = self.state()
            if predicate(last):
                return last
            time.sleep(0.5)
        self.fail(f"condition not met within {seconds}s; last state: {json.dumps(last)[:1500]}")

    @staticmethod
    def track(state: dict, track_id: str) -> dict | None:
        return next((track for track in state["tracks"] if track["id"] == track_id), None)

    def test_foreign_host_header_is_refused(self) -> None:
        status, _ = self.get("/api/state", host="evil.example.com")
        self.assertEqual(status, 403)
        status, body = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn(b"<html", body.lower())

    def test_an_edit_on_win_a_reaches_the_hub_attributed_to_win_a(self) -> None:
        first = self.wait_for(lambda s: (self.track(s, "kinsim") or {}).get("hosts") == ["win-a"])
        self.assertIn("win-a", [host["host"] for host in first["hosts"]])
        before = self.track(first, "kinsim")["freshness"]["newest"]

        with open(self.local / "loop_events.jsonl", "a") as events:
            events.write(json.dumps({"event": "remote acceptance tick", "at": time.time()}) + "\n")
        self.assertIsNone(self.sync.sync_once(self.cfg)["error"])

        after = self.wait_for(lambda s: self.track(s, "kinsim")["freshness"]["newest"] != before
                              and s["revision"] != first["revision"])
        self.assertEqual(self.track(after, "kinsim")["hosts"], ["win-a"])


if __name__ == "__main__":
    unittest.main()
