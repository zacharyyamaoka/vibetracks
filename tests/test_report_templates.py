"""The report kit (report_templates/): every example builds into one self-contained page whose first <head> element is
a valid report-meta/1 header, nothing in it loads from the network, and a payload missing a field fails naming it.

WHY a skip for the examples' media: the three examples are real reports rebuilt from the main checkout's
reports/media (excluded from git), so a clone without them skips those builds; the fixture payload below carries its
own one-pixel image and runs everywhere.
"""

from __future__ import annotations

import base64
import copy
import json
import re
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "report_templates"))
import build as kit  # noqa: E402
import inject  # noqa: E402
import review_layer  # noqa: E402

EXAMPLES = sorted((REPO / "report_templates" / "examples").glob("*.json"))
PIXEL = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=")


class _Page(HTMLParser):
    """The elements of <head> in order, the report-meta script's text, and every src/href."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.head: list[tuple[str, dict]] = []
        self.in_head = self.in_meta = False
        self.meta_text = ""
        self.urls: list[tuple[str, str]] = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "head":
            self.in_head = True
        elif self.in_head:
            self.head.append((tag, attrs))
        if tag == "script" and attrs.get("id") == "report-meta":
            self.in_meta = True
        for key in ("src", "href"):
            if attrs.get(key):
                self.urls.append((key, attrs[key]))

    def handle_endtag(self, tag):
        if tag == "head":
            self.in_head = False
        if tag == "script":
            self.in_meta = False

    def handle_data(self, data):
        if self.in_meta:
            self.meta_text += data


def _fixture(tmp: Path) -> dict:
    (tmp / "still.png").write_bytes(PIXEL)
    return {
        "meta": {"type": "handoff", "title": "Fixture", "verdict": "It works.", "created": "2026-10-27T12:00:00Z", "repo": "vibetracks",
                 "where": "not merged", "branch": "claude/x", "author": {"agent": "claude-code", "model": "claude-opus-5-5"},
                 "run": [{"label": "Demo", "kind": "server", "cmd": "python3 -m http.server 4399", "url": "http://127.0.0.1:4399/"}],
                 "asks": [{"q": "Merge?", "recommendation": "Yes", "default": "It waits."}],
                 "links": {"decisions": ["vibetracks:0014"], "reports": [], "commits": ["abc1234 a commit"]}},
        "sections": [
            {"part": "hero", "image": "still.png", "caption": "hero"},
            {"part": "proof", "blocks": [{"kind": "output", "text": "1 passed", "status": "pass"}]},
            {"part": "surface", "done": ["built"], "left": [], "not_done": []},
        ],
    }


class ReportTemplatesTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _check_page(self, out: Path, payload: dict) -> None:
        text = out.read_text(encoding="utf-8-sig")
        page = _Page()
        page.feed(text)
        page.close()
        self.assertTrue(page.head, "the page has a <head>")
        self.assertEqual((page.head[0][0], page.head[0][1].get("charset")), ("meta", "utf-8"), "<meta charset> leads <head>")
        tag, attrs = page.head[1]
        self.assertEqual((tag, attrs.get("type"), attrs.get("id")), ("script", "application/json", "report-meta"),
                         "report-meta follows <meta charset>")
        meta = json.loads(page.meta_text)
        self.assertEqual(meta["schema"], "report-meta/1")
        for key in kit.REQUIRED_META:
            self.assertTrue(meta.get(key), f"report-meta.{key}")
        self.assertEqual({k: v for k, v in meta.items() if k != "schema"}, payload["meta"], "the header is the payload's meta")
        run_urls = {r.get("url") for r in meta.get("run", [])}
        external = [(k, u) for k, u in page.urls if u.startswith("http") and u not in run_urls]
        self.assertEqual(external, [], "nothing but run[].url links out")
        self.assertNotRegex(text, r"<link[^>]+stylesheet|<script[^>]+src=", "styles and scripts are inlined")

    def test_examples_build(self):
        self.assertEqual({p.stem for p in EXAMPLES}, {"handoff", "memo", "ledger"})
        for path in EXAMPLES:
            with self.subTest(example=path.stem):
                payload = json.loads(path.read_text(encoding="utf-8"))
                media = re.findall(r'"(/home/[^"]+\.(?:jpg|png|mp4|gif))"', path.read_text(encoding="utf-8"))
                if any(not Path(m).exists() for m in media):
                    self.skipTest(f"{path.stem}: its media are not on this machine")
                out = kit.build(path, self.tmp / f"{path.stem}.html")
                self._check_page(out, payload)
                if payload["meta"]["type"] == "handoff":
                    self.assertTrue((self.tmp / "handoff-hero.gif").exists(), "the GIF fallback is a sibling file")
                    self.assertIn('data:video/mp4;base64,', out.read_text(encoding="utf-8-sig"))

    def test_fixture_builds_with_its_parts_in_skeleton_order(self):
        payload = _fixture(self.tmp)
        payload["sections"].reverse()  # the skeleton orders the parts, not the payload
        out = kit.write(payload, self.tmp / "fixture.html", self.tmp)
        self._check_page(out, payload)
        text = out.read_text(encoding="utf-8-sig")
        raw = out.read_bytes()
        self.assertTrue(raw.startswith(b"<!doctype html>"), "no BOM")
        self.assertLess(raw.index(b'<meta charset="utf-8">'), 1024, "the charset is inside the browser's prescan")
        self.assertLess(text.index('class="verdict"'), text.index('class="hero"'))
        self.assertLess(text.index('class="hero"'), text.index('class="runbar"'))
        self.assertLess(text.index('id="proof"'), text.index('class="surface"'))
        self.assertIn('class="probe" data-url="http://127.0.0.1:4399/"', text)
        self.assertIn('data-copy="python3 -m http.server 4399"', text)

    def test_missing_field_is_a_clear_error(self):
        cases = [
            (lambda p: p["meta"].pop("verdict"), "meta.verdict is missing"),
            (lambda p: p["meta"]["author"].pop("model"), "meta.author.model is missing"),
            (lambda p: p["meta"]["run"][0].pop("url"), "meta.run[0].url is missing"),
            (lambda p: p["meta"]["asks"][0].pop("default"), "meta.asks[0].default is missing"),
            (lambda p: p["sections"].pop(1), "part 'proof' is missing"),
            (lambda p: p["sections"][1]["blocks"][0].pop("text"), "sections[1] (proof).blocks[0].text is missing"),
            (lambda p: p["sections"][0].update(image="gone.png"), "media not found"),
            (lambda p: p["meta"].update(type="compare"), "Proposal-report session"),
            (lambda p: p["sections"][1]["blocks"].append({"kind": "html", "html": '<img src="https://example.com/x.png">'}), "external URL"),
        ]
        for mutate, message in cases:
            with self.subTest(message=message):
                payload = copy.deepcopy(_fixture(self.tmp))
                mutate(payload)
                with self.assertRaises(kit.PayloadError) as caught:
                    kit.render(payload, self.tmp / "x.html", self.tmp)
                self.assertIn(message, str(caught.exception))

    def test_command_line_reports_the_missing_field(self):
        payload = _fixture(self.tmp)
        del payload["meta"]["title"]
        path = self.tmp / "bad.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        import subprocess
        run = subprocess.run([sys.executable, str(REPO / "report_templates" / "build.py"), str(path), str(self.tmp / "bad.html")],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 1)
        self.assertIn("meta.title is missing", run.stderr)
        self.assertFalse((self.tmp / "bad.html").exists())


class ReviewLayerTest(unittest.TestCase):
    """The review layer (zoom, comments, Copy feedback for AI) rides on every kit page and inject.py adds it to any
    other report exactly once, changing nothing else. Its behaviour in a browser is tests/browser/review_layer.mjs."""

    PLAIN = "<!doctype html>\n<html><head><meta charset=\"utf-8\"><title>Old</title></head>\n<body>\n<p>Old report.</p>\n</body>\n</html>\n"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_every_kit_page_carries_one_layer_before_body_end(self):
        out = kit.write(_fixture(self.tmp), self.tmp / "fixture.html", self.tmp)
        text = out.read_text(encoding="utf-8")
        self.assertEqual(text.count(review_layer.BEGIN), 1)
        self.assertLess(text.index("</main>"), text.index(review_layer.BEGIN))
        self.assertLess(text.index(review_layer.END), text.rindex("</body>"))
        self.assertEqual(review_layer.inject(text), text, "re-injecting a kit page changes nothing")

    def test_inject_is_idempotent_and_touches_nothing_else(self):
        once = review_layer.inject(self.PLAIN)
        self.assertEqual(once.count(review_layer.BEGIN), 1)
        self.assertEqual(review_layer.inject(once), once, "a second run leaves one layer, byte for byte")
        self.assertEqual(review_layer.strip(once), self.PLAIN, "outside the block the report is unchanged")
        self.assertLess(once.index(review_layer.END), once.rindex("</body>"))

    def test_inject_goes_before_the_last_body_end(self):
        page = "<html><body><script>var t = '</body>'</script><p>x</p></body></html>"
        out = review_layer.inject(page)
        self.assertGreater(out.index(review_layer.BEGIN), page.index("<p>x</p>"), "a </body> inside a script is not the end")
        self.assertEqual(review_layer.inject("<p>fragment</p>"), "<p>fragment</p>" + review_layer.snippet(), "no </body>: appended")

    def test_inject_replaces_an_older_layer_and_drops_strays(self):
        stale = "<!-- report-review-layer:begin v0 -->\nold\n<!-- report-review-layer:end -->\n"
        page = self.PLAIN.replace("</body>", stale + stale + "</body>")
        out = review_layer.inject(page)
        self.assertEqual(out.count("report-review-layer:begin"), 1)
        self.assertNotIn("\nold\n", out)
        self.assertEqual(review_layer.strip(out), self.PLAIN)

    def test_command_line_twice_keeps_bom_and_one_layer(self):
        source = self.tmp / "old.html"
        source.write_bytes(b"\xef\xbb\xbf" + self.PLAIN.encode("utf-8"))
        import subprocess
        for args in (["-o", str(self.tmp / "out.html")], []):
            target = self.tmp / "out.html"
            run = subprocess.run([sys.executable, str(REPO / "report_templates" / "inject.py"), str(target if not args else source), *args],
                                 capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
        raw = (self.tmp / "out.html").read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf<!doctype html>"), "the BOM stays first")
        self.assertEqual(raw.decode("utf-8").count(review_layer.BEGIN), 1)
        self.assertEqual(source.read_bytes()[3:].decode("utf-8"), self.PLAIN, "-o never touches the original")

    def test_vendored_parts_are_pinned_licensed_and_inline_safe(self):
        vendor = REPO / "report_templates" / "vendor"
        for name in ("viewerjs-1.15.2.min.js", "viewerjs-1.15.2.min.css", "dom-anchor-text-quote-4.0.2.min.js"):
            self.assertTrue((vendor / name).is_file(), name)
        for package in ("viewerjs-1.15.2", "dom-anchor-text-quote-4.0.2", "dom-anchor-text-position-4.0.0", "diff-match-patch-1.0.5",
                        "dom-seek-4.0.3", "dom-node-iterator-3.5.3", "index-of-0.2.0"):
            self.assertTrue((vendor / "licenses" / f"{package}.LICENSE").is_file(), f"{package} licence")
        self.assertIn("Viewer.js v1.15.2", (vendor / "viewerjs-1.15.2.min.js").read_text(encoding="utf-8")[:200])
        block = review_layer.snippet()
        script = block[block.index('<script id="report-review-layer">'):]
        self.assertEqual(len(re.findall(r"</script", script, re.I)), 1, "only the closing tag closes the layer's script")
        self.assertNotIn("<!--", script[:script.rindex("</script>")], "no HTML comment opener inside the script")
        self.assertNotRegex(block, r'\b(?:src|href)="https?:', "the layer loads nothing from the network")
        with self.assertRaises(ValueError):
            review_layer._script_safe("x = '</script>'", "probe")


if __name__ == "__main__":
    unittest.main()
