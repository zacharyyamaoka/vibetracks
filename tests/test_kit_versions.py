"""PEP 0023, Stage 0: a page never links one build of a vendored kit to another.

What happened (Zach, 2026-10-31, read from his Preview window's own HTTP cache): data-ui.js loaded at 11:57 on Oct 30, the vendor update
landed at 13:44, and at 14:56 the next day that page's first table view fetched the new views/table.js, which linked against the old core in
its module map: "The requested module '../data-ui.js' does not provide an export named 'fmtClock'". No file was ever wrong."""

from __future__ import annotations

import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from vibetracks.home import vendor

STATIC = Path(vendor.__file__).parent / "static"


class VersionedPaths(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="vt-vendor-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "kit" / "views").mkdir(parents=True)
        (self.root / "kit" / "views" / "table.js").write_text("export const v = 2;\n", encoding="utf-8")
        (self.root / "kit" / "VENDOR.json").write_text(json.dumps({"manifest_sha256": "abc123abc123" + "0" * 52}), encoding="utf-8")

    def get(self, path: str):
        status, headers, chunks = vendor.handle("GET", path, {}, {}, self.root)
        return status, b"".join(chunks)

    def test_the_build_on_disk_answers_under_its_version(self) -> None:
        self.assertEqual(self.get("/kit@abc123abc123/views/table.js"), self.get("/kit/views/table.js"))
        self.assertEqual(self.get("/kit@abc123abc123/views/table.js")[0], 200)

    def test_a_page_on_an_older_build_gets_a_refusal_never_a_chunk_of_the_new_one(self) -> None:
        status, body = self.get("/kit@000000000000/views/table.js")
        self.assertEqual(status, 410)
        self.assertTrue(json.loads(body)["reload"])
        self.assertNotIn(b"export", body)

    def test_a_version_never_opens_a_path_out(self) -> None:
        self.assertEqual(self.get("/kit@abc123abc123/../../etc/passwd")[0], 404)

    def test_each_vendored_kit_has_a_version(self) -> None:
        self.assertRegex(vendor.version_of("data-ui") or "", r"^[0-9a-f]{12}$")
        self.assertRegex(vendor.version_of("like-obsidian") or "", r"^[0-9a-f]{12}$")


class ThePage(unittest.TestCase):
    def test_no_file_of_the_page_names_the_unversioned_kit_itself(self) -> None:
        """The family: one forgotten path is the same bug again."""

        for path in sorted(STATIC.glob("*.js")):
            text = path.read_text(encoding="utf-8")
            if path.name != "core.js":
                self.assertNotRegex(text, r"""['"`]vendor/data-ui/""", path.name)

    def test_a_vendored_chunk_finds_its_core_by_a_relative_path(self) -> None:
        """WHY the version is in the path and not a query: this import resolves against the importing URL, which drops a query."""

        text = (STATIC / "vendor" / "data-ui" / "views" / "table.js").read_text(encoding="utf-8")
        self.assertRegex(text, re.escape('"../data-ui.js"'))

    def test_the_viewer_is_held_to_its_manifest(self) -> None:
        import hashlib

        folder = STATIC / "vendor" / "like-obsidian"
        files = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["files"]
        for name, sha in files.items():
            self.assertEqual(hashlib.sha256((folder / name).read_bytes()).hexdigest(), sha, name)
        self.assertEqual(hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest(), json.loads((folder / "VENDOR.json").read_text(encoding="utf-8"))["manifest_sha256"])


if __name__ == "__main__":
    unittest.main()
