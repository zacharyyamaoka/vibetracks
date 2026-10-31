"""A space's view files (PEP 0021): the plain .base behind the Feedback tab. vt seeds it once and never rewrites it, the bundle carries
its text, the page's write goes through act/base and only to a known file, and the shipped default is a sheet data-ui reads."""

from __future__ import annotations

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
VIEWS = ["Table", "Not sure", "Negative", "Positive", "Open", "Repeats", "Conflicts", "Unlinked", "By spec item", "Withdrawn", "Board"]


class ViewFilesTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_the_default_sheet(self) -> None:
        doc = yaml.safe_load(viewfiles.default_text("feedback"))
        self.assertEqual([v["name"] for v in doc["views"]], VIEWS)
        self.assertEqual(doc["filters"], 'type == "feedback"')
        self.assertTrue(doc["sharedColumns"])
        self.assertEqual(doc["views"][0]["order"][:4], ["title", "polarity", "observed", "desired"])
        self.assertEqual(doc["views"][0]["sort"], [{"property": "added", "direction": "DESC"}])
        self.assertEqual(doc["views"][8]["groupBy"]["property"], "became")
        self.assertEqual(doc["properties"]["observed"]["type"], "markdown")

    def test_seed_writes_once_and_a_person_s_file_stays(self) -> None:
        self.assertEqual(viewfiles.seed(self.root), 1)
        path = viewfiles.path_of(self.root, "feedback")
        self.assertEqual(path, self.root / "views" / "feedback.base")
        path.write_text("views:\n  - { type: table, name: Mine }\n", encoding="utf-8")
        self.assertEqual(viewfiles.seed(self.root), 0)
        self.assertIn("Mine", path.read_text(encoding="utf-8"))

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
