"""The seam between core lane E1 (``vt serve``'s ``POST act/<verb>``) and core lane F (the writer's ``vt apply``).

WHY this test (found at the lane F merge): each lane passed its own tests, and nothing held the two together. A page
click is a ``vt-record/1`` spool file (views/act.py); ``vt ingest`` drains it into the track's space; the writer's
``vt apply`` (core/apply.py) decides it. Here, on lane F's throwaway writer machine: a clicked ``set`` changes the
note, and a clicked ``accept`` applies an agent's proposal — so the click is stamped as the person (``via: page``) and
carries a ``base`` that apply's fence accepts.
"""

from __future__ import annotations

import http.client
import json
import threading
from pathlib import Path

from test_core_records import PERSON, TwoMachines
from vibetracks.views.config import load
from vibetracks.views.serve import TOKEN_HEADER, serve


class PageClickIsDecidedByTheWriter(TwoMachines):
    def _bundle(self) -> Path:
        out = self.base / "bundle"
        self.ws.ok("state", "--out", str(out))
        return out

    def _serve(self, bundle: Path, session_names: list[tuple[str, str]] | None = None):
        vt_home = self.ws.home / ".vibetracks"
        config = load(home=vt_home, bundle=str(bundle), spool=str(vt_home / "spool"), spaces=[f"work={self.work}"],
                      person=PERSON, host=self.ws.host, host_json=self.ws.home / ".folder-sync" / "host.json")
        httpd, served = serve(config, 0, session_names=session_names or [])
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        return served

    def _act(self, served, verb: str, payload: dict) -> tuple[int, dict]:
        conn = http.client.HTTPConnection("127.0.0.1", served.port, timeout=10)
        try:
            conn.request("POST", f"/act/{verb}", body=json.dumps(payload).encode("utf-8"),
                         headers={"Host": f"127.0.0.1:{served.port}", "Content-Type": "application/json",
                                  TOKEN_HEADER: served.token, "Origin": f"http://127.0.0.1:{served.port}"})
            response = conn.getresponse()
            return response.status, json.loads(response.read() or b"{}")
        finally:
            conn.close()

    def test_a_clicked_set_changes_the_note(self) -> None:
        served = self._serve(self._bundle())
        status, body = self._act(served, "set", {"track": "arm", "key": "vibe-goal", "value": "Pick two objects"})
        self.assertEqual(status, 202, body)
        self.drain(self.ws)
        mine = [d for d in self.apply() if d["record"] == body["record"]]
        self.assertEqual([d["outcome"] for d in mine], ["applied"], mine)
        self.assertEqual(mine[0]["by"], {"person": PERSON, "via": "page"})
        self.assertEqual(self.front()["vibe-goal"], "Pick two objects")

    def test_a_clicked_accept_applies_an_agents_proposal(self) -> None:
        self.assertIn("proposed", self.ws.ok("set", "arm", "vibe-stall-hours", "48", agent="s-1"))
        self.drain(self.ws)
        self.apply()
        self.assertNotEqual(self.front().get("vibe-stall-hours"), 48, "an agent's edit changes nothing by itself")
        bundle = self._bundle()
        proposals = json.loads((bundle / "tracks" / "arm.json").read_text())["destination"]["proposals"]
        self.assertEqual([p["key"] for p in proposals], ["vibe-stall-hours"])
        status, body = self._act(self._serve(bundle), "accept", {"track": "arm", "record": proposals[0]["record"]})
        self.assertEqual(status, 202, body)
        self.drain(self.ws)
        mine = [d for d in self.apply() if d["record"] == proposals[0]["record"]]
        self.assertEqual([d["outcome"] for d in mine], ["applied"], mine)
        self.assertEqual(self.front().get("vibe-stall-hours"), 48)

    def test_a_clicked_reject_archives_an_agents_new_track(self) -> None:
        self.ws.ok("new", "work", "grip", "--title", "Gripper", agent="s-2")
        added = json.loads((self._bundle() / "tracks" / "grip.json").read_text())["added_by"]
        self.assertEqual(added["by"]["sid"], "fake:s-2")
        status, body = self._act(self._serve(self._bundle()), "reject", {"track": "grip", "record": added["record"]})
        self.assertEqual(status, 202, body)
        self.drain(self.ws)
        mine = [d for d in self.apply() if d["record"] == added["record"]]
        self.assertEqual([d["outcome"] for d in mine], ["rejected"], mine)
        self.assertEqual(self.front(self.work / "tracks" / "grip.md")["vibe-status"], "archived")
