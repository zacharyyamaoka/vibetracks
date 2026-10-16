"""Debug runs, red first and the per-feature brief (docs/peps/0007, "Views and debug runs").

- What a test leaves behind (vibetracks/spec/artifacts.py): ``attach`` / ``link`` in a Python test, a harness's trace,
  video and per-check screenshot, collected into the item row as Allure's ``attachments`` / ``links`` and vt-kpi/1's
  ``media``, served by ``GET /spec/artifact`` (never a path outside the run's artifacts, a trace as a download).
- ``--mode debug`` reaches the tests (``VT_SPEC_DEBUG=1``); any other mode is refused.
- Red first (vibetracks/spec/history.py): a bug test no run has seen fail says "never seen red"; a fix that also edits
  its own bug test says "test changed with the fix".
- ``spec brief``: one feature's words, tests with purposes and last results, open reports and the PEPs naming it.

All on the synthetic checkout of tests/test_spec_tree.py (this repo is public: no real figures).
"""

from __future__ import annotations

import json
import os
import struct
import unittest
import zlib
from pathlib import Path
from unittest import mock

from vibetracks.spec import api, artifacts, history
from vibetracks.spec.brief import brief
from vibetracks.spec.run import run_spec
from vibetracks.spec.tree import build_tree, format_gaps, gaps

from test_spec_tree import SpecRepo, git, node


def png(width: int = 2, height: int = 2) -> bytes:
    """A real (tiny, grey) PNG, so a browser and ``mimetypes`` both take it for one."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + b"\x80" * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


CHECKS = '''import os
import unittest
from pathlib import Path

from vibetracks.spec.artifacts import attach, link
from vibetracks.spec.marks import proves

import value

SAY = dict(reported="2026-10-16", source="chat")


class Debug(unittest.TestCase):
    @proves("DM-1", purpose="A test keeps its log, a picture and a link")
    def test_keeps_things(self):
        attach("server log", "line one\\nline two\\n")
        attach("plot", path=Path(__file__).with_name("plot.png"))
        attach("mode", os.environ.get("VT_SPEC_DEBUG", "0"))
        link("Where to read more", "https://example.com/docs/x")
        link("not a web address", "file:///etc/passwd")

    @proves("DM-2", purpose="The renamed title stays", bug="Renaming loses the title", **SAY)
    def test_red_first(self):
        self.assertEqual(value.TITLE, "kept")

    @proves("DM-4", purpose="The order survives a reload", bug="The order resets", **SAY)
    def test_never_red(self):
        self.assertTrue(True)
'''


class DebugRepo(SpecRepo):
    """The tree fixture with tests that keep artifacts, a bug test that starts red, one that never fails, and a PEP."""

    def __init__(self) -> None:
        super().__init__()
        self.checks.write_text(CHECKS, encoding="utf-8")
        (self.root / "checks" / "value.py").write_text('TITLE = "lost"\n', encoding="utf-8")
        (self.root / "checks" / "plot.png").write_bytes(png())
        (self.root / "docs" / "peps").mkdir(parents=True)
        (self.root / "docs" / "peps" / "0001-renames.md").write_text("# Renames\n\nDM-2, and its sibling DM-20.\n",
                                                                  encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "debug fixture")

    def fix(self, edit_test: bool) -> None:
        # WHY a comment: another size, so Python never reuses the broken module's bytecode cached the same second
        (self.root / "checks" / "value.py").write_text('TITLE = "kept"  # the fix\n', encoding="utf-8")
        if edit_test:   # a fix that also touches its own bug test: maybe weakened
            self.checks.write_text(CHECKS.replace('assertEqual(value.TITLE, "kept")', 'assertTrue(value.TITLE)'),
                                   encoding="utf-8")
        git(self.root, "commit", "-q", "-am", "fix")

    def items(self, done: dict) -> dict[str, dict]:
        row = done["rows"][0]
        lines = (Path(done["out"]) / row["items"]["path"]).read_text().splitlines()
        return {item["title"]: item for item in map(json.loads, lines)}


class ArtifactRunTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.repo = DebugRepo()
        cls.done = run_spec(cls.repo.config(), ["unit"], "lane", say=lambda _t: None, mode="debug")
        cls.by = cls.repo.items(cls.done)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.repo.close()

    def test_attachments_and_links_land_in_the_item_in_allures_names(self) -> None:
        item = self.by["test_keeps_things"]
        names = {a["name"]: a for a in item["attachments"]}
        self.assertEqual(set(names), {"server log", "plot", "mode"})
        self.assertEqual(names["server log"]["type"], "text/plain")
        self.assertEqual(names["plot"]["type"], "image/png")
        run_id = self.done["rows"][0]["run_id"]
        self.assertTrue(all(a["source"].startswith(f"{run_id}/") for a in item["attachments"]))
        self.assertEqual(item["links"], [{"name": "Where to read more", "url": "https://example.com/docs/x", "type": "link"}],
                         "only web links are kept")
        self.assertEqual(item["media"], [{"kind": "image", "path": f"artifacts/{names['plot']['source']}", "caption": "plot"}])
        self.assertTrue((Path(self.done["out"]) / item["media"][0]["path"]).is_file(), "media paths are relative to the producer")
        self.assertEqual(self.by["test_never_red"]["attachments"], [])

    def test_debug_mode_reaches_the_tests_and_the_row(self) -> None:
        item = self.by["test_keeps_things"]
        mode = next(a for a in item["attachments"] if a["name"] == "mode")
        self.assertEqual((Path(self.done["out"]) / "artifacts" / mode["source"]).read_text(), "1")
        self.assertEqual(self.done["rows"][0]["facets"]["mode"], "debug")
        with self.assertRaisesRegex(ValueError, "mode must be one of"):
            run_spec(self.repo.config(), ["unit"], "lane", say=lambda _t: None, mode="loud")

    def test_the_tree_carries_them_to_the_peek(self) -> None:
        tree = build_tree(self.repo.config())
        check = next(c for c in node(tree, "feature:DM-1")["children"] if c["title"] == "test_keeps_things")
        self.assertEqual(len(check["attachments"]), 3)
        self.assertEqual(check["links"][0]["url"], "https://example.com/docs/x")
        self.assertEqual(check["mode"], "debug")

    # ---------------------------------------------------------------- GET /spec/artifact
    def get(self, path: str, headers: dict | None = None):
        status, head, body = api.handle("GET", "/artifact", {"track": ["demo"], "path": [path]}, headers or {},
                                        space=self.repo.workspace)
        return status, head, b"".join(body)

    def source(self, name: str) -> str:
        return next(a["source"] for a in self.by["test_keeps_things"]["attachments"] if a["name"] == name)

    def test_the_route_serves_images_inline_and_text_as_text(self) -> None:
        status, head, body = self.get(self.source("plot"))
        self.assertEqual((status, head["Content-Type"]), (200, "image/png"))
        self.assertNotIn("Content-Disposition", head)
        self.assertEqual(body, png())
        status, head, body = self.get(self.source("server log"))
        self.assertEqual((status, head["Content-Type"], body), (200, "text/plain; charset=utf-8", b"line one\nline two\n"))
        status, head, body = self.get(self.source("plot"), {"Range": "bytes=0-3"})
        self.assertEqual((status, head["Content-Range"], body), (206, f"bytes 0-3/{len(png())}", png()[:4]))

    def test_a_trace_or_html_is_never_rendered(self) -> None:
        run_dir = Path(self.done["out"]) / "artifacts" / self.done["rows"][0]["run_id"]
        (run_dir / "x").mkdir(exist_ok=True)
        (run_dir / "x" / "trace.zip").write_bytes(b"PK\x03\x04")
        (run_dir / "x" / "page.html").write_text("<script>alert(1)</script>")
        status, head, _ = self.get(f"{run_dir.name}/x/trace.zip")
        self.assertEqual(status, 200)
        self.assertEqual(head["Content-Disposition"], 'attachment; filename="trace.zip"')
        status, head, _ = self.get(f"{run_dir.name}/x/page.html")
        self.assertEqual((status, head["Content-Type"], head["X-Content-Type-Options"]),
                         (200, "text/plain; charset=utf-8", "nosniff"))

    def test_the_route_never_leaves_the_runs_artifacts(self) -> None:
        run_dir = Path(self.done["out"]) / "artifacts" / self.done["rows"][0]["run_id"]
        (run_dir / "escape").symlink_to(self.repo.note)
        for bad in ("../runs_table.jsonl", f"{run_dir.name}/../../runs_table.jsonl", str(self.repo.note),
                    f"{run_dir.name}/escape", ""):
            with self.subTest(bad=bad):
                self.assertEqual(self.get(bad)[0], 403)
        self.assertEqual(self.get(f"{run_dir.name}/nope.png")[0], 404)


class HarnessHooksTest(unittest.TestCase):
    """A browser harness's hooks, with a stand-in for Playwright's browser (the real one runs in tests/browser)."""

    class Video:
        def __init__(self, path: Path) -> None:
            self._path = path

        def path(self) -> str:
            return str(self._path)

    class Page:
        def __init__(self, folder: Path) -> None:
            self.video = HarnessHooksTest.Video(folder / "page.webm")
            self.video._path.write_bytes(b"\x1aE\xdf\xa3")   # a webm's first bytes

        def is_closed(self) -> bool:
            return False

        def screenshot(self, path: str) -> None:
            Path(path).write_bytes(png())

    class Tracing:
        def __init__(self) -> None:
            self.started = False

        def start(self, **_options) -> None:
            self.started = True

        def stop(self, path: str) -> None:
            Path(path).write_bytes(b"PK\x03\x04")

    class Context:
        def __init__(self, options: dict) -> None:
            self.options = options
            self.tracing = HarnessHooksTest.Tracing()

        def new_page(self):
            return HarnessHooksTest.Page(Path(self.options["record_video_dir"]))

        def close(self) -> None:
            pass

    class Browser:
        def new_context(self, **options):
            return HarnessHooksTest.Context(options)

    def setUp(self) -> None:
        import tempfile

        self.run_dir = Path(tempfile.mkdtemp(prefix="vt-art-")) / "spec-x-browser"
        self.addCleanup(lambda: __import__("shutil").rmtree(self.run_dir.parent, ignore_errors=True))

    def test_off_outside_a_debug_run(self) -> None:
        browser = self.Browser()
        with mock.patch.dict(os.environ, {artifacts.ROOT_ENV: str(self.run_dir)}, clear=False):
            os.environ.pop(artifacts.DEBUG_ENV, None)
            hooks = artifacts.Harness("home_b2")
            self.assertIs(hooks.wrap(browser), browser)
            hooks.check("anything")
        self.assertFalse(self.run_dir.exists())

    def test_a_debug_run_keeps_a_trace_a_video_and_a_screenshot_per_check(self) -> None:
        with mock.patch.dict(os.environ, {artifacts.ROOT_ENV: str(self.run_dir), artifacts.DEBUG_ENV: "1"}):
            hooks = artifacts.Harness("home_b2")
            browser = hooks.wrap(self.Browser())
            context = browser.new_context(viewport={"width": 390, "height": 844})
            self.assertEqual(context.options["record_video_size"], {"width": 390, "height": 844})
            self.assertTrue(context.tracing.started)
            context.new_page()
            hooks.check("[dark 1440] row height")
            hooks.check("[dark 1440] row height")       # the same name twice: '#2', as the item id says
            context.close()
        for label in ("[dark 1440] row height", "[dark 1440] row height #2"):
            kept = artifacts.collect(self.run_dir, f"home_b2/{artifacts.folder_for(label)}")
            by = {a["name"]: a for a in kept["attachments"]}
            self.assertEqual(set(by), {"Screenshot at the check", "Playwright trace", "Video of the context"}, label)
            self.assertEqual(by["Playwright trace"]["type"], "application/zip")
            self.assertEqual({m["kind"] for m in kept["media"]}, {"image", "video"})
            self.assertTrue(by["Playwright trace"]["source"].startswith("spec-x-browser/home_b2/_contexts/1/"))

    def test_collect_never_follows_a_manifest_out_of_the_run(self) -> None:
        folder = self.run_dir / "t"
        folder.mkdir(parents=True)
        (folder / artifacts.MANIFEST).write_text(json.dumps({"attachments": [{"name": "x", "source": "../../../../etc/hostname"}],
                                                             "links": [{"name": "y", "url": "javascript:alert(1)"}]}))
        self.assertEqual(artifacts.collect(self.run_dir, "t"), {"attachments": [], "links": [], "media": []})
        self.assertEqual(artifacts.collect(self.run_dir, "../.."), {"attachments": [], "links": [], "media": []})

    def test_outside_a_run_attach_and_link_do_nothing(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(artifacts.ROOT_ENV, None)
            artifacts.begin("tests.test_x.T.test_y")
            try:
                self.assertIsNone(artifacts.attach("log", "text"))
                artifacts.link("x", "https://example.com")
            finally:
                artifacts.end()

    def test_a_folder_name_is_safe_short_and_distinct(self) -> None:
        a, b = artifacts.folder_for("#/review renders its area"), artifacts.folder_for("#/review renders its area #2")
        self.assertNotEqual(a, b)
        self.assertRegex(a, r"^[A-Za-z0-9._-]+$")
        self.assertLessEqual(len(artifacts.folder_for("x" * 500)), 81)


class RedFirstTest(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = DebugRepo()
        self.addCleanup(self.repo.close)

    def run_once(self) -> dict:
        return self.repo.run(("unit",))

    def test_a_bug_test_no_run_saw_fail_says_never_seen_red(self) -> None:
        self.run_once()
        tree = build_tree(self.repo.config())
        never = next(c for c in node(tree, "feature:DM-4")["children"] if c["title"] == "test_never_red")
        self.assertTrue(never["red_first"]["never_red"])
        self.assertEqual(never["state"], "pass", "a note, never a state")
        red = next(c for c in node(tree, "feature:DM-2")["children"] if c["title"] == "test_red_first")
        self.assertFalse(red["red_first"]["never_red"])
        self.assertIsNone(red["red_first"]["first_green"])
        found = gaps(tree)
        self.assertEqual([r["check"] for r in found["bug_tests_never_red"]], [never["id"]])
        self.assertIn("Bug tests never seen red (1)", format_gaps(tree))
        self.assertEqual(tree["counts"]["bug_tests_never_red"], 1)

    def test_a_fix_that_leaves_its_test_alone_is_red_then_green(self) -> None:
        sha_red = git(self.repo.root, "rev-parse", "HEAD")[:12]
        self.run_once()
        self.repo.fix(edit_test=False)
        sha_green = git(self.repo.root, "rev-parse", "HEAD")[:12]
        self.run_once()
        tree = build_tree(self.repo.config())
        red = next(c for c in node(tree, "feature:DM-2")["children"] if c["title"] == "test_red_first")
        self.assertEqual((red["red_first"]["first_red"]["sha"], red["red_first"]["first_green"]["sha"]), (sha_red, sha_green))
        self.assertFalse(red["red_first"]["changed_with_fix"])
        self.assertEqual(gaps(tree)["bug_tests_changed_with_fix"], [])

    def test_a_fix_that_edits_its_own_bug_test_is_flagged(self) -> None:
        self.run_once()
        self.repo.fix(edit_test=True)
        self.run_once()
        tree = build_tree(self.repo.config())
        red = next(c for c in node(tree, "feature:DM-2")["children"] if c["title"] == "test_red_first")
        self.assertTrue(red["red_first"]["changed_with_fix"])
        self.assertEqual(red["state"], "pass")
        self.assertIn("Bug tests changed with the fix (1)", format_gaps(tree))
        self.assertIn("test changed with the fix — check it wasn't weakened", brief(self.repo.config(), "DM-2", tree))

    def test_a_red_seen_before_the_history_existed_still_counts(self) -> None:
        self.run_once()
        out = self.repo.config().out
        (out / history.FILE).unlink()
        self.repo.fix(edit_test=True)
        self.run_once()
        held = history.load(out)
        self.assertTrue(held.get("seeded_from_runs"))
        tree = build_tree(self.repo.config())
        red = next(c for c in node(tree, "feature:DM-2")["children"] if c["title"] == "test_red_first")
        self.assertFalse(red["red_first"]["never_red"], "the red is read back from the runs table")
        self.assertIsNone(red["red_first"]["changed_with_fix"], "no hash for a seeded red: undecided, never a guess")


class BriefTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.repo = DebugRepo()
        cls.repo.run(("unit",))
        cls.text = brief(cls.repo.config(), "DM-2")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.repo.close()

    def test_the_brief_has_the_words_the_tests_the_reports_and_the_peps(self) -> None:
        text = self.text
        self.assertTrue(text.startswith("DM-2 · Rename in place\nvibe-status review · Home · Fail, 0/1 tests passed"), text)
        self.assertIn("Double-click a title to rename it.", text)
        self.assertIn("fail        The renamed title stays", text)
        self.assertIn('🐞 reported 2026-10-16: "Renaming loses the title" (chat)', text)
        self.assertIn("red first on", text)
        self.assertIn("Bugs reported, no failing test yet (0):", text)
        self.assertIn("docs/peps/0001-renames.md (1×)", text, "DM-20 is another feature, not a second mention")

    def test_an_unknown_feature_is_said(self) -> None:
        with self.assertRaisesRegex(LookupError, "no feature DM-99"):
            brief(self.repo.config(), "DM-99")


if __name__ == "__main__":
    unittest.main()
