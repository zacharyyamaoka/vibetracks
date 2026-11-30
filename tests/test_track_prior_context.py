"""Opening a track shows the chats that built it: their transcripts and a short summary of the prior context.

Zach, 2026-11-29, on the Hardware Interface track (feedback fb-071ab47f, fb-abcf1a5d, fb-821f62f9):
"I go onto the track but its not clear to me the prior context", "I was hoping to see my old transcripts in the track so
I could read through and get old context", "generally I am just not seeing the content I want to see on the track."

That track was made by a dispatcher chat sitting in another repo, which worked in the box only through its subagents,
and the box had since moved behind a symlink. The spec:

1. Vibe Tracks attributes that chat to the track (all time, through its subagents, under either spelling of the folder),
   and never a chat that did not touch it.
2. vt serve answers the box viewer's transcript archive for the track (``bb-transcripts/1``): each chat with its readable
   export from the vault and a one-line summary of what he asked, so the stock reader opens it.
3. The box page Vibe Tracks builds asks for that archive on a Vibe Tracks track page, and shows it on the track's first
   tab (Overview) with a prior-context line, one click from reading a transcript.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from vibetracks.core import box_peers, box_sites, boxes, ingest, state

from .test_box_peers import HOST, NOW, event, write_lines
from .test_boxes import make_box
from .test_vt_serve import Server

DISPATCHER = "fd6b38dc-611a-4654-8745-36ad7df69e51"
DIRECT = "0a1b2c3d-1111-4222-8333-444455556666"
UNRELATED = "99999999-1111-4222-8333-444455556666"
ASK = "Ok I need to finalize better exactly how this works. How do you go from robot Description to the hardware interface"


def start(sid: str, cwd: Path, *, when, title: str | None = None, kind: str = "interactive", **fields) -> dict:
    return event(sid, "session.start", agent=sid.partition(":")[0], kind=kind, cwd=str(cwd), title=title or sid,
                 when=when, **fields)


def export(notes: Path, session: str, ask: str) -> None:
    folder = notes / "Sources" / "Chats" / "Claude Code"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"2026-11-28 — {session[:8]} (CHAT).md").write_text(
        f"---\ndate: 2026-11-28\nsession: {session}\nsource: Claude Code\n---\n\n"
        "**Zach:** Another Claude session sent a message:\n<cross-session-message>relay</cross-session-message>\n\n---\n\n"
        f"**Zach:** <pasted_content id=\"5f1d\">\n{ask}\n</pasted_content>\n\n---\n\n**Claude:** Here is the plan.\n\n---\n\n**Zach:** thanks\n", encoding="utf-8")


class Fixture(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.notes = self.root / "notes"
        export(self.notes, DISPATCHER, ASK)
        export(self.notes, UNRELATED, "something else entirely")
        roots = self.root / "roots.toml"
        roots.write_text(f'vault = "{self.notes}"\n', encoding="utf-8")
        env = patch.dict(os.environ, {"BLACKBOX_ROOTS": str(roots)})
        env.start()
        self.addCleanup(env.stop)

    def events(self, link: Path, elsewhere: Path) -> list[dict]:
        long_ago = NOW - timedelta(days=30)
        sub = f"claude-code:{DISPATCHER}/a25eb179150920f80"
        return [
            # the dispatcher sits in another repo, a month ago; its subagent worked in the box through the old link
            start(f"claude-code:{DISPATCHER}", elsewhere, when=long_ago, title="Hardware Interface"),
            start(sub, link, kind="subagent", when=long_ago, parent=f"claude-code:{DISPATCHER}"),
            start(f"claude-code:{DIRECT}", link, when=long_ago + timedelta(days=1), title="Worked in the box"),
            start(f"claude-code:{UNRELATED}", elsewhere, when=long_ago, title="Unrelated"),
        ]


class ChatsAreAttributed(Fixture):
    def test_a_dispatcher_chat_and_a_chat_in_the_box_belong_to_the_track_for_all_time(self) -> None:
        real = self.root / "src" / "repos" / "box"
        real.mkdir(parents=True)
        link = self.root / "box"
        link.symlink_to(real)
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        context = state.Context(now=NOW, host=HOST, local_dir=self.root, home="home")
        with patch.object(state, "context_of", lambda _cfg, _now: context), \
                patch.object(ingest, "spool_dirs", lambda: [self.root / "spool"]):
            write_lines(self.root / "pending.jsonl", *self.events(link, elsewhere))
            result = box_peers.observations(SimpleNamespace(config=None, now=NOW), {"box": link})
        chats = result["box"]["chats"]
        self.assertEqual([row["sid"] for row in chats], [f"claude-code:{DISPATCHER}", f"claude-code:{DIRECT}"])
        self.assertEqual(chats[0]["title"], "Hardware Interface")
        self.assertEqual(result["box"]["agents"], [], "the live roster keeps its 7-day window")


class ArchiveIsServed(Fixture):
    def setUp(self) -> None:
        super().setUp()
        self.server = Server(self.root)
        self.addCleanup(self.server.close)
        self.box = make_box(self.root, "hw_agent", "Hardware Interface Agent")
        path = boxes.tree_path(self.server.config.vt_home)
        tree, _ = boxes.apply(boxes.read(path), "add", {"path": str(self.box)})
        boxes.write(path, tree)
        self.ref = box_sites.head(self.box)
        observation = {"status": "current", "agents": [], "chats": [
            {"sid": f"claude-code:{DISPATCHER}", "agent": "claude-code", "title": "Hardware Interface",
             "started": "2026-10-30T21:00:00Z", "last": "2026-11-29T23:48:00Z"},
            {"sid": f"claude-code:{DIRECT}", "agent": "claude-code", "title": None,
             "started": "2026-10-31T21:00:00Z", "last": "2026-10-31T22:00:00Z"}]}
        seen = patch.object(self.server.served.observations, "get",
                            side_effect=lambda track: observation if track == "hw_agent" else {})
        seen.start()
        self.addCleanup(seen.stop)

    def get(self, name: str) -> tuple[int, dict]:
        status, _, raw = self.server.request("GET", f"/box/hw_agent/data/local/transcripts/{name}.json?ref={self.ref}")
        return status, json.loads(raw)

    def test_the_index_lists_each_chat_with_its_export_and_a_summary_of_what_he_asked(self) -> None:
        status, index = self.get("index")
        self.assertEqual(status, 200)
        self.assertEqual((index["schema"], index["ref"]), ("bb-transcripts/1", self.ref))
        rows = {row["session"]: row for row in index["transcripts"]}
        self.assertEqual(list(rows), [DISPATCHER, DIRECT])
        found = rows[DISPATCHER]
        self.assertEqual((found["title"], found["agent"], found["started"]),
                         ("Hardware Interface", "Claude Code", "2026-10-30T21:00:00Z"))
        self.assertEqual(found["parts"], [{"day": None, "part": 0}])
        self.assertTrue(found["summary"].startswith("Ok I need to finalize better"), found["summary"])
        self.assertNotIn("Another Claude session", found["summary"], "a relayed peer message is not his ask")
        self.assertNotIn("pasted", found["summary"], "the client's markup around a paste is not his words")
        self.assertEqual(rows[DIRECT]["parts"], [], "a chat with no export is listed, marked unavailable")

        status, part = self.get(f"{DISPATCHER}-0")
        self.assertEqual(status, 200)
        self.assertEqual(part["session"], DISPATCHER)
        self.assertIn(ASK, part["text"])
        self.assertEqual(self.get(f"{UNRELATED}-0")[0], 404, "only a chat the track lists opens")
        self.assertEqual(self.get(f"{DISPATCHER}-1")[0], 404)


class TheTrackPageShowsIt(unittest.TestCase):
    """The box page Vibe Tracks builds (the newest blackbox here: box_sites.site_builder())."""

    def setUp(self) -> None:
        builder = box_sites.site_builder(refresh=True)
        self.version = builder["version"]
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        box = make_box(Path(tmp.name), "hw_agent", "Hardware Interface Agent", site=False)
        record = box_sites.build(box, Path(tmp.name) / "cache", builder=builder)
        self.assertTrue(record["ok"], record)
        self.site = box_sites.served_dir(box, Path(tmp.name) / "cache")

    def test_overview_carries_the_transcripts_and_a_vibe_tracks_page_asks_for_them(self) -> None:
        viewer = self.site / "dashboard" / "viewer"
        overview = json.loads(next(viewer.rglob("pages/site/overview.json")).read_text(encoding="utf-8"))
        types = [overview["sections"][key]["type"] for key in overview["order"]]
        self.assertIn("bb-transcripts", types[:5], f"blackbox {self.version}: the first tab shows the earlier chats")
        context = next(viewer.rglob("src/core/context.js"))
        probe = (f"import {{ makeContext }} from {json.dumps(context.as_uri())};"
                 "const state = { source: { ref: 'a'.repeat(40) } };"
                 "const on = (url) => typeof makeContext({ state, stateUrl: url }).transcriptIndex;"
                 "console.log(JSON.stringify([on('http://127.0.0.1:4391/box/hw_agent/data/state.json'),"
                 " on('http://127.0.0.1:4391/data/state.json'), on('https://example.github.io/box/x/data/state.json')]));")
        node = shutil.which("node")
        self.assertIsNotNone(node, "node runs the viewer's own context module")
        said = subprocess.run([node, "--input-type=module", "-e", probe], capture_output=True, text=True, timeout=30)
        self.assertEqual(said.returncode, 0, said.stderr)
        self.assertEqual(json.loads(said.stdout), ["function", "undefined", "undefined"],
                         "only a Vibe Tracks track page (loopback /box/<track>/) asks vt serve for the archive")
        component = next(viewer.rglob("src/components/bb-transcripts.js")).read_text(encoding="utf-8")
        self.assertIn("summary:", component, "each chat's one-line summary is a column")
        model = next(viewer.rglob("src/components/bb-transcripts.model.js"))
        probe = (f"import {{ priorContext }} from {json.dumps(model.as_uri())};"
                 "console.log(priorContext([{ session: 's', title: 'Hardware Interface', started: '2026-11-28T13:12:00Z',"
                 " last: '2026-11-29T23:48:00Z', summary: 'How do you go from robot Description', parts: [{ part: 0 }] }]));")
        said = subprocess.run([node, "--input-type=module", "-e", probe], capture_output=True, text=True, timeout=30)
        self.assertEqual(said.stdout.strip(), "Prior context: 1 earlier chat from 2026-11-28 to 2026-11-29, 1 readable "
                         "here. It began with “How do you go from robot Description” (Hardware Interface).", said.stderr)

if __name__ == "__main__":
    unittest.main()
