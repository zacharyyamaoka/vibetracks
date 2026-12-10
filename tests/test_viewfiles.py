"""A space's view files (PEP 0021): the plain .base behind the Feedback tab. vt seeds it once and never rewrites it, the bundle carries
its text, the page's write goes through act/base and only to a known file, and the shipped default is a sheet data-ui reads."""

from __future__ import annotations

import hashlib
import subprocess
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import yaml

from vibetracks.core import schema, viewfiles
from vibetracks.views import act

from .test_vt_serve import Server

REPO = Path(act.__file__).resolve().parents[2]
BUNDLE = REPO / "storybook" / "fixtures" / "bundle-iterations"
FIXTURE = REPO / "fixtures" / "iterations" / "spaces" / "demo"
VIEWS = ["Table", "Per day by track"]


class ViewFilesTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_the_default_sheet(self) -> None:
        doc = yaml.safe_load(viewfiles.default_text("feedback"))
        self.assertEqual([v["name"] for v in doc["views"]], VIEWS)
        self.assertTrue(doc["sharedColumns"])
        self.assertEqual(doc["views"][0]["order"][:4], ["title", "polarity", "observed", "desired"])
        self.assertEqual(doc["views"][0]["sort"], [{"property": "added", "direction": "DESC"}])
        self.assertTrue(doc["views"][0]["addRow"], "New")
        self.assertEqual(doc["views"][0]["rowHeight"], "short")
        chart = doc["views"][1]
        self.assertEqual(chart["type"], "chart")
        self.assertEqual(chart["chart"]["mark"], "bar")
        self.assertEqual(chart["chart"]["encoding"]["x"], {"field": "added", "by": "day", "title": "Day"})
        self.assertEqual(chart["chart"]["encoding"]["color"]["field"], "byTrack")
        self.assertEqual(chart["chart"]["encoding"]["color"]["always"], ["mixed", "none"])
        self.assertEqual(doc["properties"]["observed"]["type"], "markdown")

    def test_seed_writes_once_and_a_person_s_file_stays(self) -> None:
        self.assertEqual(viewfiles.seed(self.root), 2, "feedback.base and releases.base (PEP 0034)")
        path = viewfiles.path_of(self.root, "feedback")
        self.assertEqual(path, self.root / "views" / "feedback.base")
        path.write_text("views:\n  - { type: table, name: Mine }\n", encoding="utf-8")
        self.assertEqual(viewfiles.seed(self.root), 0)
        self.assertIn("Mine", path.read_text(encoding="utf-8"))

    def test_a_default_nobody_touched_follows_the_new_one_and_an_edited_one_stays(self) -> None:
        path = viewfiles.path_of(self.root, "feedback")
        path.parent.mkdir()
        # PEP 0034: the releases file is in place already, so each count below is feedback.base's alone
        viewfiles.path_of(self.root, "releases").write_text(viewfiles.default_text("releases"), encoding="utf-8")
        # the file every space holds today, as vt shipped it: the last commit of the old default, and every one before it
        shipped = subprocess.run(["git", "-C", str(REPO), "log", "--format=%h", "--", "vibetracks/home/static/feedback.base"], capture_output=True, text=True, check=True).stdout.split()
        old = [subprocess.run(["git", "-C", str(REPO), "show", f"{commit}:vibetracks/home/static/feedback.base"], capture_output=True, check=True).stdout for commit in shipped]
        unchanged = [text for text in old if hashlib.sha256(text).hexdigest() in viewfiles.SHIPPED["feedback"]]
        self.assertGreaterEqual(len(unchanged), 4, "every default shipped before is named")
        for text in unchanged:
            path.write_bytes(text)
            self.assertEqual(viewfiles.seed(self.root), 1)
            self.assertEqual(path.read_text(encoding="utf-8"), viewfiles.default_text("feedback"))
            self.assertEqual(viewfiles.seed(self.root), 0, "once")
        edited = unchanged[0].replace(b"name: Table", b"name: Mine")
        path.write_bytes(edited)
        self.assertEqual(viewfiles.seed(self.root), 0)
        self.assertEqual(path.read_bytes(), edited, "one changed byte makes the file the person's")

    def test_the_current_default_is_not_named_as_replaced(self) -> None:
        self.assertNotIn(hashlib.sha256(viewfiles.default_text("feedback").encode("utf-8")).hexdigest(), viewfiles.SHIPPED["feedback"])

    def test_report_is_empty_with_no_file_so_a_bundle_stays_what_it_was(self) -> None:
        self.assertEqual(viewfiles.report({"demo": self.root}), {})
        viewfiles.seed(self.root)
        self.assertEqual(viewfiles.report({"demo": self.root})["demo"]["feedback"]["text"], viewfiles.default_text("feedback"))

    def test_a_write_keeps_comments_and_refuses_what_is_no_view_file(self) -> None:
        text = "# mine\nviews:\n  - { type: table, name: A }\n"
        viewfiles.write(self.root, "feedback", text)
        self.assertEqual(viewfiles.path_of(self.root, "feedback").read_text(encoding="utf-8"), text)
        for bad in ("", "views: 3", "a: [", 7, "x: " + "y" * (viewfiles.MAX_BYTES + 1)):
            with self.subTest(bad=str(bad)[:12]), self.assertRaises(viewfiles.Refused):
                viewfiles.write(self.root, "feedback", bad)
        with self.assertRaises(viewfiles.Refused):
            viewfiles.write(self.root, "../../etc/passwd", text)
        self.assertEqual([p.name for p in (self.root / "views").iterdir()], ["feedback.base"])


class RouteTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.space = root / "demo"
        shutil.copytree(FIXTURE, self.space)
        self.server = Server(root / "run", {"edit": True}, spaces=[f"demo={self.space}"])
        self.addCleanup(self.server.close)
        shutil.rmtree(self.server.bundle)
        shutil.copytree(BUNDLE, self.server.bundle)

    def test_the_page_s_write_lands_in_the_space_and_a_bad_one_is_said(self) -> None:
        text = viewfiles.default_text("feedback").replace("observed: 320", "observed: 400")
        status, body = self.server.act("base", {"track": "t-chart", "name": "feedback", "text": text})
        self.assertEqual(status, 202, body)
        self.assertEqual(Path(body["path"]), self.space / "views" / "feedback.base")
        self.assertEqual(Path(body["path"]).read_text(encoding="utf-8"), text)
        self.assertEqual(self.server.act("base", {"track": "t-chart", "name": "feedback", "text": "views: 1"})[0], 400)
        self.assertEqual(self.server.act("base", {"track": "t-chart", "name": "secrets", "text": text})[0], 400)
        self.assertEqual(self.server.act("base", {"track": "t-chart", "name": "feedback", "text": text, "path": "/tmp/x"})[0], 400)

    def test_a_read_only_bundle_refuses_it(self) -> None:
        server = Server(self.space.parent / "ro", {"edit": False}, spaces=[f"demo={self.space}"])
        self.addCleanup(server.close)
        shutil.rmtree(server.bundle)
        shutil.copytree(BUNDLE, server.bundle)
        doc = json.loads((server.bundle / "bundle.json").read_text(encoding="utf-8"))
        doc["capabilities"]["edit"] = False
        (server.bundle / "bundle.json").write_text(json.dumps(doc), encoding="utf-8")
        self.assertEqual(server.act("base", {"track": "t-chart", "name": "feedback", "text": "views: []"})[0], 403)

    def test_the_bundle_s_schema_takes_the_block(self) -> None:
        state = json.loads((BUNDLE / "state.json").read_text(encoding="utf-8"))
        state["views"] = {"demo": {"feedback": {"path": "/x/views/feedback.base", "text": "views: []"}}}
        self.assertEqual(schema.validator("vt-state-1").errors(state), [])


if __name__ == "__main__":
    unittest.main()
