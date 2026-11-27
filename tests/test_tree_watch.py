"""GET /tree.json without the per-box work on every read (PEP 0028 §10, views/boxwatch.py).

What must hold:
- the box watch (a child process) reports a box whose facts may have moved: status.json, README, an agent note edited in
  place, a feedback note added, a new commit (HEAD), the box's build in the cache; and reports nothing when nothing moved;
- an unchanged read of /tree.json computes no view and reads no box (one stat of the tree file), and is a 304 with the
  page's ETag;
- a box's change still reaches /tree.json within seconds (live updates), a tree edit on the very next read, and a note
  filed by act/boxfeedback on the very next read;
- a read never waits while the boxes that moved are read again: it answers the kept view, and the next read the new one;
- with no child, every read computes the view exactly, as before.
"""

from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from vibetracks.core import box_sites, boxes
from vibetracks.views import boxwatch

from .test_boxes import git, make_box
from .test_vt_serve import Server


def until(check, timeout: float = 15.0, what: str = "") -> None:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if check():
            return
        time.sleep(0.05)
    raise AssertionError(f"not within {timeout:.0f} s: {what}")


class Root(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)


class BoxWatchTest(Root):
    def test_it_reports_each_kind_of_change_and_nothing_else(self) -> None:
        box = make_box(self.root, "w_agent", "W Agent")
        (box / "agents").mkdir()
        (box / "agents" / "a.md").write_text("---\nstatus: idle\n---\n", encoding="utf-8")
        cache = self.root / "cache" / "w_agent-0"
        watch = boxwatch.BoxWatch(interval=0.05).start()
        self.addCleanup(watch.close)
        watch.watch([(str(box), str(cache))])
        until(lambda: watch.looked == 1, what="the first look")
        self.assertEqual(watch.take(), {str(box)}, "the first look reports every box (its baseline)")
        self.assertEqual(watch.trusted(), {str(box)})
        time.sleep(0.3)
        self.assertEqual(watch.take(), set(), "nothing moved, nothing reported")

        def moved(change, what):
            change()
            until(lambda: str(box) in watch.dirty, what=what)
            self.assertNotIn(str(box), watch.trusted(), "a reported box is not trusted until it is taken")
            watch.take()
            time.sleep(0.15)

        moved(lambda: (box / "status.json").write_text('{"status": "blocked"}\n', encoding="utf-8"), "status.json")
        moved(lambda: (box / "README.md").write_text("# W Agent Renamed\n", encoding="utf-8"), "README")
        moved(lambda: (box / "agents" / "a.md").write_text("---\nstatus: work\n---\n", encoding="utf-8"),
              "an agent note edited in place")
        moved(lambda: ((box / "feedback").mkdir(), (box / "feedback" / "n.md").write_text("x\n", encoding="utf-8")),
              "a feedback note added")
        moved(lambda: git(box, "commit", "-qam", "two"), "a new commit")
        moved(lambda: (cache.mkdir(parents=True), (cache / "build.json").write_text("{}\n", encoding="utf-8")),
              "the box's build in the cache")


class TreeReadTest(Root):
    def setUp(self) -> None:
        super().setUp()
        self.server = Server(self.root, {"edit": True})
        self.addCleanup(self.server.close)
        self.addCleanup(box_sites.wait, 120)
        self.a = make_box(self.root, "a_agent", "A Agent", status="working")
        self.b = make_box(self.root, "b_agent", "B Agent", status="idle")
        self.path = boxes.tree_path(self.server.config.vt_home)
        tree = boxes.read(self.path)
        for folder in (self.a, self.b):
            tree, _ = boxes.apply(tree, "add", {"path": str(folder)})
        boxes.write(self.path, tree)

    def read(self, etag: str | None = None):
        status, headers, body = self.server.request("GET", "/tree.json",
                                                    headers={"If-None-Match": etag} if etag else None)
        return status, headers.get("etag"), (json.loads(body) if body else None)

    def settled(self) -> str:
        """Read until the child has looked at every box and the view stopped moving; the ETag then."""

        self.read()                         # the page's first read: the tree file is new, so it is read now
        tree = self.server.served.tree()
        until(lambda: tree.watch.looked >= tree.watch.gen > 0, what="the child's look")
        etag, quiet = None, 0
        end = time.monotonic() + 20
        while time.monotonic() < end and quiet < 5:
            status, now, _ = self.read(etag)
            quiet = quiet + 1 if status == 304 else 0
            etag = now or etag
            time.sleep(0.25)
        self.assertEqual(quiet, 5, "the view settles")
        return etag

    def word(self, track: str) -> str:
        return next(t for t in self.read()[2]["tracks"] if t["id"] == track)["state"]["word"]

    def test_an_unchanged_read_computes_no_view_and_reads_no_box(self) -> None:
        etag = self.settled()
        with mock.patch.object(boxes, "view", wraps=boxes.view) as view, \
                mock.patch.object(boxes, "_signature", wraps=boxes._signature) as signature:
            for _ in range(20):
                status, now, _ = self.read(etag)
                self.assertEqual((status, now), (304, etag))
        self.assertEqual((view.call_count, signature.call_count), (0, 0), "no view computed, no box looked at")

    def test_a_box_change_reaches_the_next_reads_within_seconds(self) -> None:
        self.settled()
        (self.b / "status.json").write_text('{"status": "blocked", "blocked_on": "a key"}\n', encoding="utf-8")
        until(lambda: self.word("b_agent") == "needs_you", timeout=10, what="b_agent's new state on tree.json")

    def test_a_tree_edit_and_a_filed_note_are_on_the_very_next_read(self) -> None:
        self.settled()
        tree = json.loads(self.path.read_text(encoding="utf-8"))
        tree["tracks"][1]["aliases"] = ["Bee"]
        self.path.write_text(json.dumps(tree, indent=2) + "\n", encoding="utf-8")
        tracks = self.read()[2]["tracks"]
        self.assertEqual([t["aliases"] for t in tracks], [[], ["Bee"]])
        self.assertEqual(tracks[1]["title"], "B Agent")
        before = self.read()[2]["feedback_open"]
        status, _ = self.server.act("boxfeedback", {"track": "a_agent", "observed": "The wrist slips"})
        self.assertEqual(status, 202)
        self.assertEqual(self.read()[2]["feedback_open"], before + 1, "read-your-write: no wait for the child's look")

    def test_a_read_never_waits_while_moved_boxes_are_read_again(self) -> None:
        etag = self.settled()
        real = boxes.facts

        def slow(folder, sites=None, trust=False):
            if not trust:
                time.sleep(2.0)             # a box read again under the tick's GIL (measured: up to seconds)
            return real(folder, sites, trust)

        with mock.patch.object(boxes, "facts", slow):
            (self.a / "status.json").write_text('{"status": "done"}\n', encoding="utf-8")
            tree = self.server.served.tree()
            until(lambda: tree.lock.locked(), timeout=10, what="the thread reading a_agent again")
            started = time.monotonic()
            status, now, _ = self.read(etag)
            self.assertLess(time.monotonic() - started, 1.0, "answered from the kept view, not after the slow read")
            self.assertEqual((status, now), (304, etag), "the kept view, until the new one is in")
        until(lambda: self.word("a_agent") == "done", timeout=10, what="the new view on a later read")


class NoChildTest(Root):
    def test_with_no_child_every_read_computes_the_view(self) -> None:
        home = self.root / "vthome"
        box = make_box(self.root, "n_agent", "N Agent", status="idle")
        tree, _ = boxes.apply(boxes.empty(), "add", {"path": str(box)})
        boxes.write(boxes.tree_path(home), tree)
        view = boxwatch.TreeView(home, watch=False)
        self.addCleanup(view.close)
        self.assertEqual(view.current()[0]["tracks"][0]["state"]["word"], "idle")
        (box / "status.json").write_text('{"status": "done"}\n', encoding="utf-8")
        self.assertEqual(view.current()[0]["tracks"][0]["state"]["word"], "done", "exact on the very next read")


if __name__ == "__main__":
    unittest.main()
