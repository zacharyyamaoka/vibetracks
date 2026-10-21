"""The Sharing part's data (``vibetracks/views/shares.py``, ``GET /shares.json`` on vt serve; docs/VIEWS.md, "Sharing").

What must hold (PEP 0011 §4, view-only in v1):
- each share file of the pinned writer is listed with the tracks it covers: listed one by one, plus every descendant
  for ``subtree: true`` with an emails audience, never an archived descendant unless it is named;
- ``subtree`` on a public or domain audience never widens the share (the schema refuses the file; it is a problem);
- a share outside the home space never covers another space's track; a named track missing from the bundle is a
  problem, never a silent drop;
- a copy of a share under a non-writer host is ignored;
- vt serve answers /shares.json for the owner bundle and 404 for a share bundle;
- the Storybook copy (storybook/fixtures/bundle) equals a fresh computation, so a story shows what vt serve answers.
"""

from __future__ import annotations

import http.client
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from vibetracks.views import shares
from vibetracks.views.config import ServeConfig, Space, load
from vibetracks.views.serve import serve

REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "fixtures"
HOST = "b55e9683-7854-4121-a56a-9bae7c3ab1da"
PEER = "0f1e2d3c-4b5a-4968-8776-5a4b3c2d1e0f"
STATE = json.loads((FIXTURES / "expected" / "bundle" / "state.json").read_text(encoding="utf-8"))


def config(spaces: Path, writers: dict[str, str] | None = None) -> ServeConfig:
    writers = writers or {}
    return ServeConfig(bundle=FIXTURES / "expected" / "bundle", spool=spaces / "no-spool", vt_home=spaces / "no-home",
                       spaces={name: Space(name, spaces / name, writers.get(name, HOST)) for name in ("home", "work")},
                       person="owner@example.com", host=HOST, home_space="home")


class Scratch(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.spaces = Path(folder.name) / "spaces"
        shutil.copytree(FIXTURES / "spaces", self.spaces)

    def share(self, space: str, name: str, text: str) -> None:
        (self.spaces / space / "shares" / f"{name}.yaml").write_text(text, encoding="utf-8")

    def by_id(self, answer: dict) -> dict:
        return {s["id"]: s for s in answer["shares"]}


class CoverTest(Scratch):
    def test_the_fixture_shares_and_what_they_cover(self) -> None:
        answer = shares.index(config(self.spaces), STATE)
        got = self.by_id(answer)
        self.assertEqual(answer["problems"], [])
        self.assertEqual(sorted(got), ["me", "public"])
        everything = {t["id"] for t in STATE["tracks"]}
        self.assertEqual(set(got["me"]["covers"]), everything, "the owner's subtree share covers every track")
        self.assertEqual(got["public"]["covers"], ["t-claim"], "a public share covers only what it lists")
        self.assertEqual(got["public"]["include"]["sessions"], "none")
        self.assertEqual(got["public"]["include"]["memory"], False, "a level the file leaves out reads its default")
        self.assertEqual(got["me"]["ref"], "f/home/self/shares/me.yaml")
        self.assertIsNone(got["me"]["export"], "no export written yet")
        self.assertEqual(got["public"]["command"], "vt serve --as public")

    def test_subtree_on_a_public_share_never_widens_it(self) -> None:
        self.share("work", "company", "schema: vt-share/1\nid: company\naudience: {public: true}\n"
                                      "tracks: [fixture-robotics]\nsubtree: true\n")
        answer = shares.index(config(self.spaces), STATE)
        self.assertNotIn("company", self.by_id(answer), "the schema refuses it: listed as a problem, never as a share")
        self.assertTrue(any("company.yaml" in p for p in answer["problems"]), answer["problems"])

    def test_an_archived_descendant_is_left_out_unless_named(self) -> None:
        state = json.loads(json.dumps(STATE))
        for t in state["tracks"]:
            if t["id"] == "t-busy":
                t["status"] = "archived"
                t["state"] = {"word": "archived", "label": "Archived", "rule": "verdict", "why": "archived"}
        self.share("home", "team", "schema: vt-share/1\nid: team\naudience: {emails: [a@example.com]}\n"
                                   "tracks: [fixture-robotics]\nsubtree: true\n")
        self.share("home", "named", "schema: vt-share/1\nid: named\naudience: {emails: [a@example.com]}\n"
                                    "tracks: [fixture-robotics, t-busy]\nsubtree: true\n")
        got = self.by_id(shares.index(config(self.spaces), state))
        self.assertNotIn("t-busy", got["team"]["covers"])
        self.assertNotIn("t-subagent", got["team"]["covers"], "nor what hangs under it")
        self.assertIn("t-busy", got["named"]["covers"])
        self.assertIn("t-waiting", got["named"]["covers"], "a named archived track brings its own subtree")

    def test_a_share_outside_the_home_space_names_its_own_tracks_only(self) -> None:
        self.share("work", "mixed", "schema: vt-share/1\nid: mixed\naudience: {domains: [example.com]}\n"
                                    "tracks: [t-claim, side-project, no-such-track]\n")
        answer = shares.index(config(self.spaces), STATE)
        self.assertEqual(self.by_id(answer)["mixed"]["covers"], ["t-claim"])
        self.assertEqual(len([p for p in answer["problems"] if "mixed.yaml" in p]), 2, answer["problems"])

    def test_a_non_writer_copy_is_ignored(self) -> None:
        peer = self.spaces / "work" / "hosts" / PEER / "shares"
        peer.mkdir(parents=True)
        (peer / "sneaky.yaml").write_text("schema: vt-share/1\nid: sneaky\naudience: {public: true}\ntracks: [t-claim]\n",
                                          encoding="utf-8")
        self.assertNotIn("sneaky", self.by_id(shares.index(config(self.spaces), STATE)))
        moved = shares.index(config(self.spaces, {"work": PEER}), STATE)
        self.assertEqual([s["id"] for s in moved["shares"] if s["space"] == "work"], ["sneaky"],
                         "with the peer pinned as the writer, its copy is the one read")
        self.assertEqual(self.by_id(moved)["sneaky"]["ref"], f"f/work/{PEER}/shares/sneaky.yaml")

    def test_an_export_is_named_once_the_writer_wrote_it(self) -> None:
        out = self.spaces / "work" / "exports" / "public"
        out.mkdir(parents=True)
        (out / "bundle.json").write_text("{}", encoding="utf-8")
        got = self.by_id(shares.index(config(self.spaces), STATE))
        self.assertEqual(got["public"]["export"], "f/work/self/exports/public/bundle.json")


class RouteTest(unittest.TestCase):
    def start(self, audience: str) -> int:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        bundle = root / "bundle"
        shutil.copytree(FIXTURES / "expected" / "bundle", bundle)
        data = json.loads((bundle / "bundle.json").read_text(encoding="utf-8"))
        data["audience"] = {"kind": audience}
        (bundle / "bundle.json").write_text(json.dumps(data), encoding="utf-8")
        cfg = load(home=root / "vthome", bundle=str(bundle), spool=str(root / "spool"),
                   spaces=[f"home={FIXTURES / 'spaces' / 'home'}", f"work={FIXTURES / 'spaces' / 'work'}"],
                   person="owner@example.com", host=HOST, host_json=root / "no-host.json", home_space="home")
        httpd, served = serve(cfg, 0)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        return served.port

    def get(self, port: int, path: str) -> tuple[int, dict]:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            conn.request("GET", path, headers={"Host": f"127.0.0.1:{port}"})
            response = conn.getresponse()
            return response.status, json.loads(response.read() or b"{}")
        finally:
            conn.close()

    def test_the_owner_bundle_lists_its_shares(self) -> None:
        status, body = self.get(self.start("owner"), "/shares.json")
        self.assertEqual(status, 200)
        self.assertEqual([s["id"] for s in body["shares"]], ["me", "public"])
        self.assertEqual(len(body["shares"][0]["covers"]), len(STATE["tracks"]), "the home space's share names any space's")
        self.assertEqual(body["problems"], [])

    def test_a_share_bundle_lists_none(self) -> None:
        status, body = self.get(self.start("share"), "/shares.json")
        self.assertEqual(status, 404)
        self.assertNotIn("shares", body)


class StoryCopyTest(unittest.TestCase):
    def test_the_storybook_bundle_is_what_vt_state_and_vt_serve_write(self) -> None:
        script = REPO / "storybook" / "scripts" / "make_bundle.py"
        done = subprocess.run([sys.executable, str(script), "--check"], capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, f"regenerate with python3 {script.relative_to(REPO)}\n{done.stderr}")


if __name__ == "__main__":
    unittest.main()
